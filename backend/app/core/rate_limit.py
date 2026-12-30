"""Thread-safe sliding-window rate limiting for API and AI protection.

Design notes:
  - AI limits (Subphase 3G-D) are unchanged: per-user, shared PostgreSQL store on
    PostgreSQL, fail closed with HTTP 503 when shared storage is unavailable.
  - General API limits are added in Subphase 3G-H: per-user limits for
    authenticated requests, per-IP limits for unauthenticated requests, and
    stricter per-endpoint limits for expensive operations. They share the same
    PostgreSQL store and atomic advisory-lock check as AI limits. When the shared
    store is unavailable, general limits fall back to the bounded in-process
    limiter (never unlimited) so ordinary endpoints keep working; the fallback is
    logged. AI limits still fail closed.
  - Client IP identity only trusts X-Forwarded-For / X-Real-IP when the direct
    peer is a configured trusted proxy. Otherwise headers are ignored so a client
    cannot spoof its IP to bypass limits.
"""

from collections import OrderedDict, deque
from functools import lru_cache
import hashlib
import ipaddress
import logging
import re
import time
from threading import Lock
from typing import Any, Callable
from uuid import UUID

from fastapi import HTTPException, Request, status
from fastapi.responses import JSONResponse

from app.core.ai_control import (
    distributed_rate_limit_check,
    reset_ai_controls,
    resolve_engine,
)
from app.core.config import get_settings
from app.core.observability import sanitize_request_path
from app.core.security import decode_access_token

logger = logging.getLogger("careeros.rate_limit")

_SAFE_SUBJECT_MAX = 180


def _sanitize_subject_key(subject_key: Any) -> str:
    """Bound and normalize rate-limit subject keys so malformed input is safe."""
    raw = str(subject_key).strip()
    if not raw:
        return "unknown"
    if len(raw) <= _SAFE_SUBJECT_MAX:
        return raw
    return "sha256:" + hashlib.sha256(raw.encode("utf-8", "replace")).hexdigest()


class SlidingWindowRateLimiter:
    """Bounded per-process sliding-window limiter keyed by (scope, subject_key)."""

    def __init__(self) -> None:
        self._buckets: OrderedDict[str, deque[float]] = OrderedDict()
        self._windows: dict[str, int] = {}
        self._lock = Lock()
        self._last_cleanup = 0.0

    def _max_keys(self) -> int:
        try:
            return max(1, int(get_settings().rate_limit_local_max_keys))
        except (TypeError, ValueError):
            return 10_000

    def _cleanup_interval(self) -> float:
        try:
            return max(0.0, float(get_settings().rate_limit_cleanup_interval_seconds))
        except (TypeError, ValueError):
            return 60.0

    def _prune_key_locked(self, key: str, now: float) -> None:
        q = self._buckets.get(key)
        if q is None:
            return
        window = self._windows.get(key) or 1
        cutoff = now - window
        while q and q[0] <= cutoff:
            q.popleft()
        if not q:
            self._buckets.pop(key, None)
            self._windows.pop(key, None)

    def _sweep_locked(self, now: float) -> int:
        removed = 0
        for key in list(self._buckets.keys()):
            self._prune_key_locked(key, now)
            if key not in self._buckets:
                removed += 1
        self._last_cleanup = now
        return removed

    def check(self, key: str, *, limit: int, window_seconds: int) -> tuple[bool, int]:
        """Record an attempt and return (allowed, retry_after_seconds)."""
        now = time.monotonic()
        window = max(1, int(window_seconds))
        lim = max(1, int(limit))
        with self._lock:
            if now - self._last_cleanup >= self._cleanup_interval():
                self._sweep_locked(now)
            if key not in self._buckets and len(self._buckets) >= self._max_keys():
                self._sweep_locked(now)
                while len(self._buckets) >= self._max_keys():
                    oldest_key, _ = self._buckets.popitem(last=False)
                    self._windows.pop(oldest_key, None)
            q = self._buckets.get(key)
            if q is None:
                q = deque()
                self._buckets[key] = q
            self._windows[key] = window
            self._buckets.move_to_end(key)
            cutoff = now - window
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= lim:
                retry_after = max(1, int(window - (now - q[0])))
                return False, retry_after
            q.append(now)
            return True, 0

    def prune_expired(self, now: float | None = None) -> int:
        """Remove buckets with no request inside their window; return removed count."""
        moment = time.monotonic() if now is None else now
        with self._lock:
            return self._sweep_locked(moment)

    @property
    def active_key_count(self) -> int:
        with self._lock:
            return len(self._buckets)

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()
            self._windows.clear()
            self._last_cleanup = time.monotonic()


rate_limiter = SlidingWindowRateLimiter()


# ---------------------------------------------------------------------------
# Client identity and trusted proxy handling
# ---------------------------------------------------------------------------

_IPV4_PORT_RE = re.compile(r"^(\d{1,3}(?:\.\d{1,3}){3}):\d+$")
_BRACKET_IPV6_PORT_RE = re.compile(r"^\[([0-9A-Fa-f:.]+)\]:\d+$")


def normalize_ip(value: str | None) -> str | None:
    """Return a canonical IP string, or None when the value is not a valid IP."""
    if not value:
        return None
    candidate = value.strip().strip('"')
    if not candidate:
        return None
    bracket = _BRACKET_IPV6_PORT_RE.match(candidate)
    if bracket:
        candidate = bracket.group(1)
    else:
        ipv4_port = _IPV4_PORT_RE.match(candidate)
        if ipv4_port:
            candidate = ipv4_port.group(1)
    try:
        return ipaddress.ip_address(candidate).compressed
    except ValueError:
        return None


@lru_cache(maxsize=32)
def _parse_trusted_proxies(raw: str) -> tuple[ipaddress._BaseNetwork, ...]:
    networks: list[ipaddress._BaseNetwork] = []
    for item in (raw or "").split(","):
        token = item.strip()
        if not token:
            continue
        try:
            networks.append(ipaddress.ip_network(token, strict=False))
        except ValueError:
            logger.warning("Ignoring invalid trusted proxy entry")
    return tuple(networks)


def _is_trusted_proxy(ip: str, networks: tuple[ipaddress._BaseNetwork, ...]) -> bool:
    if not networks:
        return False
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(addr in network for network in networks)


def _forwarded_client_ip(
    header_value: str | None,
    networks: tuple[ipaddress._BaseNetwork, ...],
) -> str | None:
    """Return the rightmost untrusted valid IP from an X-Forwarded-For chain."""
    if not header_value:
        return None
    for token in reversed(header_value.split(",")):
        ip = normalize_ip(token)
        if ip is None:
            continue
        if not _is_trusted_proxy(ip, networks):
            return ip
    return None


def _resolve_client_ip(
    peer_host: str | None,
    get_header: Callable[[str], str | None],
) -> str:
    settings = get_settings()
    peer = normalize_ip(peer_host)
    fallback = peer or "unknown"
    if peer is None:
        return fallback
    networks = _parse_trusted_proxies(settings.trusted_proxy_ips)
    if not _is_trusted_proxy(peer, networks):
        # Direct peer is not a configured proxy: ignore all forwarding headers.
        return fallback
    forwarded = _forwarded_client_ip(get_header("x-forwarded-for"), networks)
    if forwarded:
        return forwarded
    real_ip = normalize_ip(get_header("x-real-ip"))
    if real_ip and not _is_trusted_proxy(real_ip, networks):
        return real_ip
    return fallback


def resolve_client_ip(request: Request) -> str:
    """Resolve the trustworthy client IP for a FastAPI request."""
    return _resolve_client_ip(
        request.client.host if request.client else None,
        lambda name: request.headers.get(name),
    )


def _scope_header_getter(scope: dict[str, Any]) -> Callable[[str], str | None]:
    values: dict[str, list[str]] = {}
    for raw_name, raw_value in scope.get("headers", []) or []:
        name = (
            raw_name.decode("latin-1") if isinstance(raw_name, bytes) else str(raw_name)
        ).lower()
        value = (
            raw_value.decode("latin-1") if isinstance(raw_value, bytes) else str(raw_value)
        )
        values.setdefault(name, []).append(value)

    def get_header(name: str) -> str | None:
        found = values.get(name.lower())
        if not found:
            return None
        return ",".join(found)

    return get_header


# ---------------------------------------------------------------------------
# Enforcement helpers
# ---------------------------------------------------------------------------

def _safe_int(value: Any, default: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return max(1, default)
    return max(1, parsed)


def enforce_rate_limit(
    scope: str,
    *,
    subject_key: str,
    limit: int,
    window_seconds: int | None = None,
    db=None,
    fail_closed: bool = False,
) -> None:
    """Enforce rate limit synchronously inside services, middleware, or dependencies.

    When ``fail_closed`` is true, a shared PostgreSQL storage failure raises a
    safe HTTP 503 instead of using the worker-local limiter. Protected AI
    endpoints use this mode so separate workers cannot enforce separate quotas.
    """
    settings = get_settings()
    if not settings.rate_limit_enabled:
        return
    safe_scope = str(scope).strip() or "default"
    safe_subject = _sanitize_subject_key(subject_key)
    effective_limit = _safe_int(limit, settings.rate_limit_default_requests)
    win = _safe_int(
        window_seconds if window_seconds is not None else settings.rate_limit_window_seconds,
        settings.rate_limit_window_seconds,
    )

    allowed: bool | None = None
    retry_after = 0
    try:
        engine = resolve_engine(db)
        if getattr(getattr(engine, "dialect", None), "name", "") == "postgresql":
            allowed, retry_after = distributed_rate_limit_check(
                engine,
                scope=safe_scope,
                subject_key=safe_subject,
                limit=effective_limit,
                window_seconds=win,
            )
    except Exception as exc:
        if fail_closed:
            logger.error(
                "AI rate limit shared store unavailable scope=%s err=%s; "
                "verify Alembic migrations are applied; failing closed",
                safe_scope,
                type(exc).__name__,
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="AI service is temporarily unavailable. Please try again later.",
            ) from None
        # Fail safe: fall back to the bounded local limiter, never to unlimited access.
        logger.warning(
            "Rate limit shared store unavailable scope=%s err=%s; "
            "verify Alembic migrations are applied; using local fallback",
            safe_scope,
            type(exc).__name__,
        )
        allowed = None

    if allowed is None:
        allowed, retry_after = rate_limiter.check(
            f"{safe_scope}:{safe_subject}",
            limit=effective_limit,
            window_seconds=win,
        )
    if not allowed:
        retry_after = max(1, int(retry_after))
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit exceeded for {safe_scope}. Retry in {retry_after}s.",
            headers={"Retry-After": str(retry_after)},
        )


def enforce_ai_rate_limit(
    scope: str,
    *,
    user_id: UUID | str,
    db=None,
    require_provider: bool = False,
    limit: int | None = None,
    window_seconds: int | None = None,
) -> None:
    """Apply the configured per-user AI quota for one expensive operation scope."""
    settings = get_settings()
    if require_provider and not settings.llm_api_key:
        # No provider configured means deterministic-only execution, not an LLM cost.
        return
    enforce_rate_limit(
        scope,
        subject_key=str(user_id),
        limit=settings.rate_limit_ai_requests if limit is None else limit,
        window_seconds=(
            settings.rate_limit_ai_window_seconds if window_seconds is None else window_seconds
        ),
        db=db,
        fail_closed=True,
    )


def rate_limit_dependency(
    scope: str,
    *,
    limit_getter: Callable[[], int],
) -> Callable[[Request], None]:
    """Build a FastAPI dependency applying trusted IP-scoped sliding-window limits."""

    def _dep(request: Request) -> None:
        enforce_rate_limit(
            scope,
            subject_key=resolve_client_ip(request),
            limit=limit_getter(),
        )

    return _dep


# ---------------------------------------------------------------------------
# General API rate-limit middleware
# ---------------------------------------------------------------------------

_HEALTH_PATHS = frozenset({"/health", "/api/v1/health", "/api/v1/health/ready"})
_DEDICATED_AUTH_PATHS = frozenset({"/api/v1/auth/register", "/api/v1/auth/login"})

# Expensive and abuse-prone operations get an additional, stricter budget.
# Both layers are intentional and documented: the general per-user/IP budget
# protects the whole API, and this operation budget protects costly handlers.
_EXPENSIVE_ROUTES: tuple[tuple[str, re.Pattern[str], str], ...] = (
    ("POST", re.compile(r"^/api/v1/assessments/[^/]+/attempts$"), "assessment_start"),
    ("POST", re.compile(r"^/api/v1/assessments/attempts/[^/]+/submit$"), "assessment_submit"),
    ("POST", re.compile(r"^/api/v1/roadmaps/generate$"), "roadmap_generate"),
    ("POST", re.compile(r"^/api/v1/roadmaps/[^/]+/adapt$"), "roadmap_adapt"),
    ("POST", re.compile(r"^/api/v1/projects$"), "project_create"),
    ("POST", re.compile(r"^/api/v1/projects/[^/]+/evidence$"), "project_evidence"),
    ("POST", re.compile(r"^/api/v1/projects/[^/]+/mentor$"), "project_mentor"),
    ("POST", re.compile(r"^/api/v1/github/analyze$"), "github_analyze"),
    ("POST", re.compile(r"^/api/v1/github/oauth/callback$"), "github_oauth_callback"),
    ("POST", re.compile(r"^/api/v1/interviews/sessions$"), "interview_start"),
    ("POST", re.compile(r"^/api/v1/interviews/sessions/[^/]+/submit$"), "interview_submit"),
    ("POST", re.compile(r"^/api/v1/portfolio/sync$"), "portfolio_sync"),
    ("POST", re.compile(r"^/api/v1/portfolio/share-links$"), "portfolio_share_link"),
    ("POST", re.compile(r"^/api/v1/simulator/(?:readiness|compare)$"), "simulator_run"),
    ("PATCH", re.compile(r"^/api/v1/roadmap-items/[^/]+/status$"), "roadmap_item_update"),
    ("POST", re.compile(r"^/api/v1/roadmap-items/[^/]+/complete$"), "roadmap_item_update"),
)


def _match_expensive_route(method: str, path: str) -> str | None:
    for route_method, pattern, route_name in _EXPENSIVE_ROUTES:
        if method == route_method and pattern.match(path):
            return route_name
    return None


def _authenticated_user_id(get_header: Callable[[str], str | None]) -> str | None:
    auth = get_header("authorization")
    if not auth:
        return None
    parts = auth.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    if not token:
        return None
    try:
        payload = decode_access_token(token)
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    subject = payload.get("sub")
    if not subject:
        return None
    try:
        return str(UUID(str(subject)))
    except (TypeError, ValueError):
        return None


class GeneralRateLimitMiddleware:
    """ASGI middleware for per-user, per-IP, and expensive-operation limits.

    It does not read or buffer the request body, so an abusive request is
    rejected with HTTP 429 before body parsing. AI endpoints keep their
    dedicated quota (3G-D); this middleware adds the general request budget as
    an intentionally layered defense.
    """

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        method = str(scope.get("method", "GET")).upper()
        path = str(scope.get("path", "") or "/")
        normalized = path.rstrip("/") or "/"
        if (
            not path.startswith("/api/")
            or normalized in _HEALTH_PATHS
            or normalized in _DEDICATED_AUTH_PATHS
        ):
            await self.app(scope, receive, send)
            return

        settings = get_settings()
        if not settings.rate_limit_enabled:
            await self.app(scope, receive, send)
            return

        get_header = _scope_header_getter(scope)
        user_id = _authenticated_user_id(get_header)
        client = scope.get("client")
        peer_host = client[0] if isinstance(client, (list, tuple)) and client else None
        client_ip = _resolve_client_ip(peer_host, get_header)

        try:
            if user_id is not None:
                subject = f"user:{user_id}"
                enforce_rate_limit(
                    "api_user",
                    subject_key=subject,
                    limit=settings.rate_limit_default_requests,
                    window_seconds=settings.rate_limit_window_seconds,
                )
            else:
                subject = f"ip:{client_ip}"
                enforce_rate_limit(
                    "api_ip",
                    subject_key=subject,
                    limit=settings.rate_limit_unauthenticated_requests,
                    window_seconds=settings.rate_limit_window_seconds,
                )

            expensive_route = _match_expensive_route(method, normalized)
            if expensive_route is not None:
                enforce_rate_limit(
                    f"api_expensive_{expensive_route}",
                    subject_key=subject,
                    limit=settings.rate_limit_expensive_requests,
                    window_seconds=settings.rate_limit_window_seconds,
                )
        except HTTPException as exc:
            response = JSONResponse(
                status_code=exc.status_code,
                content={"detail": exc.detail},
                headers=dict(exc.headers or {}),
            )
            await response(scope, receive, send)
            return
        except Exception as exc:
            # Never block all users because of an unexpected limiter bug.
            logger.error(
                "General rate limit evaluation failed path=%s err=%s; allowing request",
                sanitize_request_path(path),
                type(exc).__name__,
            )

        await self.app(scope, receive, send)


def reset_rate_limits() -> None:
    """Clear all rate limit buckets and AI control state (for automated test isolation)."""
    rate_limiter.reset()
    reset_ai_controls()
