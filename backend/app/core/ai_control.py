"""Shared AI control plane: rate limiting, response cache, single-flight, and usage metrics.

Design notes:
  - All AI responses cached here are private per-user data. Cache keys include the
    user identity and a hash of the exact input snapshot. Nothing is shared across users.
  - On PostgreSQL, the shared runtime tables (`ai_runtime_cache` and
    `ai_runtime_rate_limits`) are owned by Alembic migration `20241225_0011`.
    The application never creates or alters schema objects at runtime, so the
    runtime database role needs only normal DML privileges. SQLite (unit tests)
    uses a thread-safe in-process store.
  - If the shared store fails (including a missing migration), the cache is
    bypassed and AI rate limiting fails closed with HTTP 503 on PostgreSQL so
    workers cannot enforce separate quotas. Ordinary rate limits fall back to
    the per-process limiter. Security limits are never silently dropped.
"""

from __future__ import annotations

from collections import OrderedDict
from datetime import timedelta
import hashlib
import json
import logging
import math
import threading
import time
from typing import Any, Callable
from uuid import UUID

from sqlalchemy import text

from app.core.config import get_settings

logger = logging.getLogger("careeros.ai_control")

_rate_cleanup_lock = threading.Lock()
_last_rate_cleanup_monotonic = 0.0


# ---------------------------------------------------------------------------
# Usage metrics
# ---------------------------------------------------------------------------

_usage_lock = threading.Lock()
_usage_metrics: dict[str, int] = {
    "provider_calls": 0,
    "provider_successes": 0,
    "provider_failures": 0,
    "provider_rate_limited": 0,
    "provider_timeouts": 0,
    "provider_invalid_output": 0,
    "cache_hits": 0,
    "cache_misses": 0,
    "prompt_tokens": 0,
    "completion_tokens": 0,
    "total_tokens": 0,
    "provider_latency_ms_total": 0,
}


def extract_token_usage(usage: Any) -> dict[str, int] | None:
    """Return safely normalized provider token counts, or None when absent."""
    if not isinstance(usage, dict):
        return None

    def _safe(value: Any) -> int:
        try:
            if value is None or isinstance(value, bool):
                return 0
            return max(0, int(value))
        except (TypeError, ValueError):
            return 0

    return {
        "prompt_tokens": _safe(usage.get("prompt_tokens")),
        "completion_tokens": _safe(usage.get("completion_tokens")),
        "total_tokens": _safe(usage.get("total_tokens")),
    }


def record_ai_provider_event(
    outcome: str,
    *,
    latency_ms: int = 0,
    token_usage: dict[str, int] | None = None,
) -> None:
    """Record one provider attempt outcome and token usage when available."""
    with _usage_lock:
        _usage_metrics["provider_calls"] += 1
        if outcome == "success":
            _usage_metrics["provider_successes"] += 1
        else:
            _usage_metrics["provider_failures"] += 1
            if outcome == "rate_limited":
                _usage_metrics["provider_rate_limited"] += 1
            elif outcome == "timeout":
                _usage_metrics["provider_timeouts"] += 1
            elif outcome == "invalid_output":
                _usage_metrics["provider_invalid_output"] += 1
        if latency_ms > 0:
            _usage_metrics["provider_latency_ms_total"] += int(latency_ms)
        if token_usage:
            _usage_metrics["prompt_tokens"] += int(token_usage.get("prompt_tokens", 0) or 0)
            _usage_metrics["completion_tokens"] += int(token_usage.get("completion_tokens", 0) or 0)
            _usage_metrics["total_tokens"] += int(token_usage.get("total_tokens", 0) or 0)


def record_cache_hit() -> None:
    with _usage_lock:
        _usage_metrics["cache_hits"] += 1


def record_cache_miss() -> None:
    with _usage_lock:
        _usage_metrics["cache_misses"] += 1


def get_ai_usage_snapshot() -> dict[str, int]:
    with _usage_lock:
        return dict(_usage_metrics)


def reset_ai_usage_metrics() -> None:
    with _usage_lock:
        for key in _usage_metrics:
            _usage_metrics[key] = 0


# ---------------------------------------------------------------------------
# Engine resolution and shared PostgreSQL schema bootstrap
# ---------------------------------------------------------------------------


def resolve_engine(db: Any | None = None) -> Any:
    """Resolve the active SQLAlchemy Engine for the current request/test context."""
    if db is not None:
        try:
            bind = db.get_bind()
            return getattr(bind, "engine", bind)
        except Exception:
            pass
    from app.core import database as database_module

    return database_module.engine


def _is_postgres(engine: Any) -> bool:
    return getattr(getattr(engine, "dialect", None), "name", "") == "postgresql"


# ---------------------------------------------------------------------------
# Distributed sliding-window rate limiting (PostgreSQL)
# ---------------------------------------------------------------------------


def _rate_cleanup_retention_seconds(window_seconds: int) -> int:
    """Compute a retention window that never deletes rows still inside a window."""
    settings = get_settings()
    candidates = [max(1, int(window_seconds))]
    for value in (
        settings.rate_limit_window_seconds,
        settings.rate_limit_ai_window_seconds,
        settings.rate_limit_retention_seconds,
    ):
        try:
            candidates.append(max(1, int(value)))
        except (TypeError, ValueError):
            continue
    return max(candidates)


def _rate_cleanup_due(now: float, interval: float) -> bool:
    """Return True at most once per cleanup interval for this worker process."""
    global last_rate_cleanup_monotonic
    if interval <= 0:
        return True
    with _rate_cleanup_lock:
        if now - last_rate_cleanup_monotonic < interval:
            return False
        last_rate_cleanup_monotonic = now
        return True


def distributed_rate_limit_check(
    engine: Any,
    *,
    scope: str,
    subject_key: str,
    limit: int,
    window_seconds: int,
) -> tuple[bool, int]:
    """Atomically record and check a sliding-window request across workers."""
    settings = get_settings()
    try:
        cleanup_interval = max(0.0, float(settings.rate_limit_cleanup_interval_seconds))
    except (TypeError, ValueError):
        cleanup_interval = 60.0
    lock_key = f"rate:{scope}:{subject_key}"
    with engine.begin() as conn:
        conn.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:lock_key, 0))"),
            {"lock_key": lock_key},
        )
        # Bounded storage: periodically remove rows for dormant keys that are past
        # any configured window, not only rows for the current subject.
        if _rate_cleanup_due(time.monotonic(), cleanup_interval):
            retention = _rate_cleanup_retention_seconds(window_seconds)
            conn.execute(
                text(
                    "DELETE FROM ai_runtime_rate_limits "
                    "WHERE created_at <= now() - "
                    "(CAST(:retention AS integer) * interval '1 second')"
                ),
                {"retention": retention},
            )
        conn.execute(
            text(
                "DELETE FROM ai_runtime_rate_limits "
                "WHERE scope = :scope AND subject_key = :subject_key "
                "AND created_at <= now() - (CAST(:window AS integer) * interval '1 second')"
            ),
            {"scope": scope, "subject_key": subject_key, "window": int(window_seconds)},
        )
        row = (
            conn.execute(
                text(
                    "SELECT count(*) AS cnt, min(created_at) AS oldest, now() AS db_now "
                    "FROM ai_runtime_rate_limits "
                    "WHERE scope = :scope AND subject_key = :subject_key"
                ),
                {"scope": scope, "subject_key": subject_key},
            )
            .mappings()
            .one()
        )
        count = int(row["cnt"] or 0)
        if count >= limit:
            oldest = row["oldest"]
            db_now = row["db_now"]
            retry_after = int(window_seconds)
            if oldest is not None and db_now is not None:
                remaining = (oldest + timedelta(seconds=window_seconds) - db_now).total_seconds()
                retry_after = max(1, int(math.ceil(remaining)))
            return False, retry_after
        conn.execute(
            text(
                "INSERT INTO ai_runtime_rate_limits (scope, subject_key, created_at) "
                "VALUES (:scope, :subject_key, now())"
            ),
            {"scope": scope, "subject_key": subject_key},
        )
        return True, 0


# ---------------------------------------------------------------------------
# Response cache (local LRU + shared PostgreSQL)
# ---------------------------------------------------------------------------


class _LocalAICache:
    def __init__(self) -> None:
        self._entries: OrderedDict[str, tuple[float, str, str, dict[str, Any]]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: str, user_id: str, namespace: str) -> dict[str, Any] | None:
        now = time.monotonic()
        with self._lock:
            item = self._entries.get(key)
            if item is None:
                return None
            expires_at, stored_user, stored_ns, payload = item
            if expires_at <= now:
                self._entries.pop(key, None)
                return None
            if stored_user != user_id or stored_ns != namespace:
                return None
            self._entries.move_to_end(key)
            return json.loads(json.dumps(payload))

    def set(self, key: str, user_id: str, namespace: str, payload: dict[str, Any], ttl_seconds: int) -> None:
        if ttl_seconds <= 0:
            return
        max_entries = max(1, int(get_settings().ai_cache_max_entries))
        with self._lock:
            self._entries[key] = (time.monotonic() + ttl_seconds, user_id, namespace, dict(payload))
            self._entries.move_to_end(key)
            while len(self._entries) > max_entries:
                self._entries.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


_local_cache = _LocalAICache()


def _pg_cache_get(engine: Any, cache_key: str, user_id: str, namespace: str) -> dict[str, Any] | None:
    with engine.begin() as conn:
        raw = conn.execute(
            text(
                "SELECT payload FROM ai_runtime_cache "
                "WHERE cache_key = :key AND user_id = :user_id AND namespace = :namespace "
                "AND expires_at > now()"
            ),
            {"key": cache_key, "user_id": user_id, "namespace": namespace},
        ).scalar_one_or_none()
        if raw is None:
            conn.execute(
                text(
                    "DELETE FROM ai_runtime_cache "
                    "WHERE cache_key = :key AND expires_at <= now()"
                ),
                {"key": cache_key},
            )
            return None
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError):
            conn.execute(
                text("DELETE FROM ai_runtime_cache WHERE cache_key = :key"),
                {"key": cache_key},
            )
            return None
        return parsed if isinstance(parsed, dict) else None


def _pg_cache_set(
    engine: Any,
    *,
    cache_key: str,
    user_id: str,
    namespace: str,
    payload: dict[str, Any],
    ttl_seconds: int,
) -> None:
    if ttl_seconds <= 0:
        return
    encoded = json.dumps(payload, ensure_ascii=True, separators=(",", ":"), default=str)
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM ai_runtime_cache WHERE expires_at <= now()"))
        conn.execute(
            text(
                "INSERT INTO ai_runtime_cache "
                "(cache_key, user_id, namespace, payload, expires_at, created_at) "
                "VALUES (:key, :user_id, :namespace, :payload, "
                "now() + (CAST(:ttl AS integer) * interval '1 second'), now()) "
                "ON CONFLICT (cache_key) DO UPDATE SET "
                "user_id = EXCLUDED.user_id, namespace = EXCLUDED.namespace, "
                "payload = EXCLUDED.payload, expires_at = EXCLUDED.expires_at, "
                "created_at = now()"
            ),
            {
                "key": cache_key,
                "user_id": user_id,
                "namespace": namespace,
                "payload": encoded,
                "ttl": int(ttl_seconds),
            },
        )


def _pg_cache_delete(engine: Any, cache_key: str) -> None:
    with engine.begin() as conn:
        conn.execute(
            text("DELETE FROM ai_runtime_cache WHERE cache_key = :key"),
            {"key": cache_key},
        )


def ai_cache_get(
    db: Any | None,
    *,
    namespace: str,
    user_id: str,
    cache_key: str,
) -> dict[str, Any] | None:
    settings = get_settings()
    if not settings.ai_cache_enabled:
        return None
    try:
        engine = resolve_engine(db)
        if _is_postgres(engine):
            data = _pg_cache_get(engine, cache_key, user_id, namespace)
        else:
            data = _local_cache.get(cache_key, user_id, namespace)
    except Exception as exc:
        logger.warning(
            "AI cache read unavailable err=%s; verify Alembic migrations are applied",
            type(exc).__name__,
        )
        return None
    if data is None:
        record_cache_miss()
        return None
    record_cache_hit()
    return data


def ai_cache_set(
    db: Any | None,
    *,
    namespace: str,
    user_id: str,
    cache_key: str,
    payload: dict[str, Any],
    ttl_seconds: int,
) -> None:
    settings = get_settings()
    if not settings.ai_cache_enabled:
        return
    try:
        engine = resolve_engine(db)
        if _is_postgres(engine):
            _pg_cache_set(
                engine,
                cache_key=cache_key,
                user_id=user_id,
                namespace=namespace,
                payload=payload,
                ttl_seconds=ttl_seconds,
            )
        else:
            _local_cache.set(cache_key, user_id, namespace, payload, ttl_seconds)
    except Exception as exc:
        logger.warning(
            "AI cache write unavailable err=%s; verify Alembic migrations are applied",
            type(exc).__name__,
        )


# ---------------------------------------------------------------------------
# Single-flight duplicate request protection
# ---------------------------------------------------------------------------


class FlightLease:
    def __init__(
        self,
        *,
        owner: bool,
        completed: bool,
        release_fn: Callable[[], None],
    ) -> None:
        self.owner = owner
        self.completed = completed
        self._release_fn = release_fn
        self._released = False

    def release(self) -> None:
        if self._released:
            return
        self._released = True
        try:
            self._release_fn()
        except Exception:
            logger.warning("AI single-flight release failed")


class _LocalFlightEntry:
    __slots__ = ("lock", "event", "refs")

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.event = threading.Event()
        self.refs = 0


_local_flights: dict[str, _LocalFlightEntry] = {}
_local_flights_guard = threading.Lock()


def _release_local_flight(key: str, entry: _LocalFlightEntry) -> None:
    with _local_flights_guard:
        entry.refs -= 1
        if entry.refs <= 0 and not entry.lock.locked():
            if _local_flights.get(key) is entry:
                _local_flights.pop(key, None)


def _local_acquire_flight(key: str, wait_seconds: float) -> FlightLease:
    with _local_flights_guard:
        entry = _local_flights.get(key)
        if entry is None:
            entry = _LocalFlightEntry()
            _local_flights[key] = entry
        entry.refs += 1

    if entry.lock.acquire(blocking=False):
        entry.event.clear()

        def _release_owner() -> None:
            try:
                entry.event.set()
            finally:
                entry.lock.release()
                _release_local_flight(key, entry)

        return FlightLease(owner=True, completed=True, release_fn=_release_owner)

    completed = entry.event.wait(timeout=max(0.0, wait_seconds))

    def _release_waiter() -> None:
        _release_local_flight(key, entry)

    return FlightLease(owner=False, completed=completed, release_fn=_release_waiter)


def _pg_try_lock(engine: Any, lock_key: str) -> Any | None:
    conn = engine.connect()
    try:
        acquired = conn.execute(
            text("SELECT pg_try_advisory_lock(hashtextextended(:lock_key, 0))"),
            {"lock_key": lock_key},
        ).scalar()
        conn.commit()
        if bool(acquired):
            return conn
        conn.close()
        return None
    except Exception:
        conn.close()
        raise


def _pg_release_conn_lock(conn: Any, lock_key: str) -> None:
    try:
        conn.execute(
            text("SELECT pg_advisory_unlock(hashtextextended(:lock_key, 0))"),
            {"lock_key": lock_key},
        )
        conn.commit()
    except Exception:
        conn.rollback()
    finally:
        conn.close()


def _pg_acquire_flight(engine: Any, key: str, wait_seconds: float) -> FlightLease:
    lock_key = f"flight:{key}"
    conn = _pg_try_lock(engine, lock_key)
    if conn is not None:
        def _release_owner() -> None:
            _pg_release_conn_lock(conn, lock_key)

        return FlightLease(owner=True, completed=True, release_fn=_release_owner)

    deadline = time.monotonic() + max(0.0, wait_seconds)
    completed = False
    while time.monotonic() < deadline:
        time.sleep(0.05)
        probe = _pg_try_lock(engine, lock_key)
        if probe is not None:
            _pg_release_conn_lock(probe, lock_key)
            completed = True
            break
    return FlightLease(owner=False, completed=completed, release_fn=lambda: None)


def acquire_ai_flight(
    db: Any | None,
    *,
    key: str,
    wait_seconds: float,
) -> FlightLease:
    try:
        engine = resolve_engine(db)
        if _is_postgres(engine):
            return _pg_acquire_flight(engine, key, wait_seconds)
    except Exception as exc:
        logger.warning(
            "AI shared single-flight unavailable; using local fallback err=%s; "
            "verify Alembic migrations are applied",
            type(exc).__name__,
        )
    return _local_acquire_flight(key, wait_seconds)


# ---------------------------------------------------------------------------
# Cached AI JSON helper
# ---------------------------------------------------------------------------


def build_ai_cache_key(
    *,
    namespace: str,
    user_id: str,
    cache_payload: dict[str, Any],
) -> str:
    settings = get_settings()
    canonical = json.dumps(
        {
            "namespace": namespace,
            "user_id": str(user_id),
            "model": settings.llm_model,
            "payload": cache_payload,
        },
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def cached_ai_json(
    *,
    db: Any,
    user_id: UUID | str,
    namespace: str,
    cache_payload: dict[str, Any],
    compute: Callable[[], dict[str, Any] | None],
    ttl_seconds: int | None = None,
) -> tuple[dict[str, Any] | None, str]:
    """Return cached private AI output or run a single-flight computation.

    `compute` must return a validated JSON dict only for successful provider output.
    Failed/fallback computations return None and are never cached.
    """
    settings = get_settings()
    uid = str(user_id)
    cache_key = build_ai_cache_key(
        namespace=namespace,
        user_id=uid,
        cache_payload=cache_payload,
    )
    ttl = settings.ai_cache_ttl_seconds if ttl_seconds is None else ttl_seconds

    if settings.ai_cache_enabled:
        cached = ai_cache_get(
            db,
            namespace=namespace,
            user_id=uid,
            cache_key=cache_key,
        )
        if cached is not None:
            return cached, "cache_hit"

    lease = acquire_ai_flight(
        db,
        key=cache_key,
        wait_seconds=settings.ai_singleflight_wait_seconds,
    )
    try:
        if lease.owner:
            if settings.ai_cache_enabled:
                cached = ai_cache_get(
                    db,
                    namespace=namespace,
                    user_id=uid,
                    cache_key=cache_key,
                )
                if cached is not None:
                    return cached, "cache_hit"
            result = compute()
            if result is not None and settings.ai_cache_enabled:
                ai_cache_set(
                    db,
                    namespace=namespace,
                    user_id=uid,
                    cache_key=cache_key,
                    payload=result,
                    ttl_seconds=ttl,
                )
            return result, "computed" if result is not None else "miss"

        cached = (
            ai_cache_get(db, namespace=namespace, user_id=uid, cache_key=cache_key)
            if settings.ai_cache_enabled
            else None
        )
        if cached is not None:
            return cached, "cache_hit"
        return None, "waiter_fallback"
    finally:
        lease.release()


def reset_ai_controls() -> None:
    """Reset all in-process AI control state for test isolation."""
    _local_cache.clear()
    with _local_flights_guard:
        entries = list(_local_flights.values())
        _local_flights.clear()
    for entry in entries:
        entry.event.set()
    reset_ai_usage_metrics()
    global last_rate_cleanup_monotonic
    with _rate_cleanup_lock:
        last_rate_cleanup_monotonic = 0.0
