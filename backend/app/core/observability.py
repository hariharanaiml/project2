"""Structured PII-safe logging, request correlation IDs, size guards, and security headers."""

import logging
import re
import time
from uuid import uuid4

from fastapi import Request, status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

from app.core.config import get_settings

REDACTED = "[REDACTED]"

# Public portfolio share links carry an unguessable secret token in the path.
# Replace only the token segment so the route remains identifiable in logs.
_PUBLIC_PORTFOLIO_PATH_RE = re.compile(
    r"(/public/portfolios/)([^/?#\s\"'<>]+)", re.IGNORECASE
)

# Query/header secret parameter names. Values stop at common delimiters so a
# redaction never consumes unrelated diagnostic fields.
_SECRET_PARAM_NAMES = (
    r"access[_-]?token|refresh[_-]?token|id[_-]?token|token|api[_-]?key|apikey"
    r"|client[_-]?secret|secret|password|passwd|pwd|code"
)
_SECRET_PATTERN = re.compile(
    r"(?:"
    r"(?:bearer|basic)\s+[A-Za-z0-9\-\._~\+\/]+=*"
    r"|gh[pousr]_[A-Za-z0-9_]+"
    r"|github_pat_[A-Za-z0-9_]+"
    r"|sk-[A-Za-z0-9\-_]+"
    r"|(?:" + _SECRET_PARAM_NAMES + r")=[^&\s\"'<>#]+"
    r")",
    re.IGNORECASE,
)


def _redact_public_portfolio_paths(text: str) -> str:
    return _PUBLIC_PORTFOLIO_PATH_RE.sub(rf"\1{REDACTED}", text)


def sanitize_request_path(path: str) -> str:
    """Return a log-safe path with sensitive path parameters removed.

    Normal routes and identifiers remain intact for diagnostics. Only secret
    path segments (currently public portfolio share tokens) are replaced.
    """
    if not path:
        return path
    return redact_sensitive_text(_redact_public_portfolio_paths(path))


def redact_sensitive_text(text: str) -> str:
    """Mask accidental credentials, tokens, and share paths in log text."""
    if not text:
        return text
    text = _redact_public_portfolio_paths(text)
    return _SECRET_PATTERN.sub(REDACTED, text)


def redact_log_record(record: logging.LogRecord) -> None:
    """Redact message text, arguments, exception text, and stack info in place."""
    if isinstance(record.msg, str):
        record.msg = redact_sensitive_text(record.msg)
    if record.args:
        if isinstance(record.args, dict):
            record.args = {
                key: redact_sensitive_text(value) if isinstance(value, str) else value
                for key, value in record.args.items()
            }
        else:
            record.args = tuple(
                redact_sensitive_text(a) if isinstance(a, str) else a for a in record.args
            )
    if record.exc_info:
        record.exc_text = redact_sensitive_text(
            logging.Formatter().formatException(record.exc_info)
        )
        record.exc_info = None
    if record.stack_info:
        record.stack_info = redact_sensitive_text(record.stack_info)


class SecretRedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        redact_log_record(record)
        return True


class SecretRedactingFormatter(logging.Formatter):
    """Redact the final formatted output, covering custom formatters, exceptions, and stack text."""

    def __init__(
        self,
        fmt: str | None = None,
        datefmt: str | None = None,
        wrapped: logging.Formatter | None = None,
    ) -> None:
        super().__init__(fmt=fmt, datefmt=datefmt)
        self._wrapped = wrapped

    def format(self, record: logging.LogRecord) -> str:
        formatted = (
            self._wrapped.format(record)
            if self._wrapped is not None
            else super().format(record)
        )
        return redact_sensitive_text(formatted)


def _install_redaction(logger: logging.Logger) -> None:
    if not any(isinstance(f, SecretRedactingFilter) for f in logger.filters):
        logger.addFilter(SecretRedactingFilter())
    for handler in logger.handlers:
        if not any(isinstance(f, SecretRedactingFilter) for f in handler.filters):
            handler.addFilter(SecretRedactingFilter())
        existing = handler.formatter
        if existing is not None and not isinstance(existing, SecretRedactingFormatter):
            # Delegate to the original formatter so Uvicorn's DefaultFormatter /
            # AccessFormatter continue injecting custom fields such as levelprefix,
            # client_addr, request_line, and status_code.
            handler.setFormatter(SecretRedactingFormatter(wrapped=existing))


def configure_structured_logging() -> None:
    settings = get_settings()
    level = getattr(logging, settings.log_level.upper(), logging.INFO)
    root_logger = logging.getLogger("careeros")
    root_logger.setLevel(level)
    if not root_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            SecretRedactingFormatter(
                "%(asctime)s level=%(levelname)s logger=%(name)s msg=%(message)s"
            )
        )
        handler.addFilter(SecretRedactingFilter())
        root_logger.addHandler(handler)

    # Protect application loggers and Uvicorn access/error logs (which bypass
    # the application logging hierarchy) from leaking raw tokens.
    targets = [root_logger]
    for name, candidate in list(logging.Logger.manager.loggerDict.items()):
        if isinstance(candidate, logging.Logger) and (
            name.startswith("careeros") or name.startswith("uvicorn")
        ):
            targets.append(candidate)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        targets.append(logging.getLogger(name))
    for target in targets:
        _install_redaction(target)


api_logger = logging.getLogger("careeros.http")
error_logger = logging.getLogger("careeros.errors")


class SecurityAndCorrelationMiddleware(BaseHTTPMiddleware):
    """Attach X-Request-ID, enforce body limits, emit security headers, and log timing safely."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        settings = get_settings()
        request_id = request.headers.get("X-Request-ID") or str(uuid4())
        request.state.request_id = request_id

        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > settings.max_request_body_bytes:
                    return JSONResponse(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        content={"detail": "Request payload exceeds maximum allowed size."},
                        headers={"X-Request-ID": request_id},
                    )
            except ValueError:
                pass

        start = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = int((time.perf_counter() - start) * 1000)

        response.headers["X-Request-ID"] = request_id
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        if request.url.path.startswith("/api/v1/auth") or request.url.path.startswith("/api/v1/github"):
            response.headers.setdefault("Cache-Control", "no-store")

        api_logger.info(
            "request_id=%s method=%s path=%s status=%d duration_ms=%d",
            request_id,
            request.method,
            sanitize_request_path(request.url.path),
            response.status_code,
            elapsed_ms,
        )
        return response


# ---------------------------------------------------------------------------
# Request body size and JSON depth guard (Subphase 3G-H)
# ---------------------------------------------------------------------------

_CONTENT_LENGTH_RE = re.compile(r"^[0-9]+$")
_JSON_CONTENT_TYPES = ("application/json", "application/problem+json")


class _RequestRejected(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class _JsonDepthScanner:
    """Incrementally detect excessive nesting in a JSON byte stream."""

    def __init__(self, max_depth: int) -> None:
        self.max_depth = max(1, int(max_depth))
        self.depth = 0
        self.in_string = False
        self.escape = False

    def feed(self, chunk: bytes) -> None:
        for byte in chunk:
            if self.in_string:
                if self.escape:
                    self.escape = False
                elif byte == 0x5C:  # backslash
                    self.escape = True
                elif byte == 0x22:  # quote
                    self.in_string = False
                continue
            if byte == 0x22:
                self.in_string = True
            elif byte in (0x7B, 0x5B):  # { or [
                self.depth += 1
                if self.depth > self.max_depth:
                    raise _RequestRejected(
                        status.HTTP_400_BAD_REQUEST,
                        "JSON payload is too deeply nested.",
                    )
            elif byte in (0x7D, 0x5D) and self.depth > 0:  # } or ]
                self.depth -= 1


class RequestBodyLimitMiddleware:
    """Pure ASGI guard for oversized, misleading, chunked, and deep JSON bodies.

    It validates Content-Length first, then counts the actual streamed body so a
    missing, understated, or ignored Content-Length cannot bypass the limit.
    Rejection happens before the application parses an unbounded body.
    """

    def __init__(self, app) -> None:
        self.app = app

    async def _send_error(
        self,
        scope: dict,
        send,
        status_code: int,
        detail: str,
        request_id: str,
    ) -> None:
        headers = {
            "X-Request-ID": request_id,
            "X-Content-Type-Options": "nosniff",
        }
        if status_code == status.HTTP_413_REQUEST_ENTITY_TOO_LARGE:
            headers["Connection"] = "close"
        response = JSONResponse(
            status_code=status_code,
            content={"detail": detail},
            headers=headers,
        )
        await response(scope, None, send)

    async def __call__(self, scope: dict, receive, send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        settings = get_settings()
        max_bytes = max(1, int(settings.max_request_body_bytes))
        max_depth = max(1, int(settings.max_request_json_depth))
        headers = scope.get("headers", []) or []
        request_id = ""
        content_length_values: list[str] = []
        content_type = ""
        for raw_name, raw_value in headers:
            name = (
                raw_name.decode("latin-1") if isinstance(raw_name, bytes) else str(raw_name)
            ).lower()
            value = (
                raw_value.decode("latin-1") if isinstance(raw_value, bytes) else str(raw_value)
            )
            if name == "x-request-id" and not request_id:
                request_id = value
            elif name == "content-length":
                content_length_values.append(value)
            elif name == "content-type" and not content_type:
                content_type = value
        if not request_id:
            request_id = str(uuid4())

        if content_length_values:
            parsed_lengths: set[int] = set()
            for raw in content_length_values:
                for part in raw.split(","):
                    token = part.strip()
                    if not _CONTENT_LENGTH_RE.match(token):
                        await self._send_error(
                            scope,
                            send,
                            status.HTTP_400_BAD_REQUEST,
                            "Invalid Content-Length header.",
                            request_id,
                        )
                        return
                    parsed_lengths.add(int(token))
            if len(parsed_lengths) != 1:
                await self._send_error(
                    scope,
                    send,
                    status.HTTP_400_BAD_REQUEST,
                    "Conflicting Content-Length headers.",
                    request_id,
                )
                return
            if next(iter(parsed_lengths)) > max_bytes:
                await self._send_error(
                    scope,
                    send,
                    status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    "Request payload exceeds maximum allowed size.",
                    request_id,
                )
                return

        media_type = content_type.split(";", 1)[0].strip().lower()
        scanner: _JsonDepthScanner | None = None
        if media_type in _JSON_CONTENT_TYPES or media_type.endswith("+json"):
            scanner = _JsonDepthScanner(max_depth)

        # Read the body up to the configured limit before the application sees it.
        # This catches chunked bodies, understated Content-Length, and deep JSON
        # before any Pydantic parsing runs, and keeps memory bounded by max_bytes.
        total_bytes = 0
        chunks: list[bytes] = []
        disconnected = False
        try:
            while True:
                message = await receive()
                message_type = message.get("type")
                if message_type == "http.disconnect":
                    disconnected = True
                    break
                if message_type != "http.request":
                    break
                chunk = message.get("body", b"") or b""
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    raise _RequestRejected(
                        status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        "Request payload exceeds maximum allowed size.",
                    )
                if chunk:
                    if scanner is not None:
                        scanner.feed(chunk)
                    chunks.append(chunk)
                if not message.get("more_body", False):
                    break
        except _RequestRejected as exc:
            await self._send_error(scope, send, exc.status_code, exc.detail, request_id)
            return

        full_body = b"".join(chunks)
        body_sent = False

        async def replay_receive() -> dict:
            nonlocal body_sent
            if not body_sent:
                body_sent = True
                if disconnected:
                    return {"type": "http.disconnect"}
                return {
                    "type": "http.request",
                    "body": full_body,
                    "more_body": False,
                }
            return await receive()

        await self.app(scope, replay_receive, send)
