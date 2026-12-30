"""Subphase 3G-K regression tests: public share tokens and credentials never reach logs."""

import io
import json
import logging
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.observability import (
    SecretRedactingFilter,
    SecretRedactingFormatter,
    redact_sensitive_text,
    sanitize_request_path,
)
from app.models.portfolio import PortfolioShareLink

TEST_TOKEN = "RawShareTokenSecret_9f3a7c1e5b2d4f6a8c0e"


def _register_login_headers(client: TestClient, email: str) -> dict[str, str]:
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Log Security Student"},
    )
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _make_public_share(client: TestClient, headers: dict[str, str]) -> tuple[str, str]:
    upd = client.put("/api/v1/portfolio", json={"is_public": True}, headers=headers)
    assert upd.status_code == 200
    link = client.post(
        "/api/v1/portfolio/share-links",
        json={"label": "Log Security Check", "expires_in_days": 7},
        headers=headers,
    )
    assert link.status_code == 201
    return link.json()["share_token"], link.json()["id"]


def test_redaction_masks_credentials_and_share_paths() -> None:
    bearer = redact_sensitive_text("Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig")
    assert "eyJhbGciOiJIUzI1NiJ9" not in bearer
    assert "[REDACTED]" in bearer

    github = redact_sensitive_text(
        "gho_secretToken999 ghp_abc123 github_pat_11ABCDEF_secret ghu_x ghs_y ghr_z"
    )
    for raw in ("gho_secretToken999", "ghp_abc123", "github_pat_11ABCDEF_secret", "ghu_x", "ghs_y", "ghr_z"):
        assert raw not in github

    llm = redact_sensitive_text("key=sk-proj-abc123456789")
    assert "sk-proj-abc123456789" not in llm

    query = redact_sensitive_text(
        "GET /api/v1/x?access_token=aa11&api_key=bb22&password=cc33&token=oldvalue&page=2"
    )
    for raw in ("aa11", "bb22", "cc33", "oldvalue"):
        assert raw not in query
    assert "page=2" in query

    path = sanitize_request_path(f"/api/v1/public/portfolios/{TEST_TOKEN}")
    assert path == "/api/v1/public/portfolios/[REDACTED]"
    assert TEST_TOKEN not in redact_sensitive_text(
        f"GET https://example.test/api/v1/public/portfolios/{TEST_TOKEN} 200"
    )

    # Normal non-sensitive paths remain intact and useful.
    assert sanitize_request_path("/api/v1/projects/abc-123/status") == "/api/v1/projects/abc-123/status"
    assert sanitize_request_path("/api/v1/roadmaps") == "/api/v1/roadmaps"


def test_public_portfolio_request_never_logs_raw_token(
    client: TestClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    headers = _register_login_headers(client, "logsec_public@careeros.ai")
    token, _ = _make_public_share(client, headers)
    caplog.clear()
    caplog.set_level(logging.INFO, logger="careeros.http")

    res = client.get(
        f"/api/v1/public/portfolios/{token}",
        headers={"X-Request-ID": "trace-share-0001"},
    )
    assert res.status_code == 200
    assert token not in json.dumps(res.json())

    captured = caplog.text
    assert token not in captured
    assert "/api/v1/public/portfolios/[REDACTED]" in captured
    assert "request_id=trace-share-0001" in captured
    assert "status=200" in captured
    assert res.headers["X-Request-ID"] == "trace-share-0001"
    assert res.headers["X-Content-Type-Options"] == "nosniff"


def test_normal_request_path_remains_logged(
    client: TestClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="careeros.http")
    res = client.get("/health", headers={"X-Request-ID": "trace-normal-0001"})
    assert res.status_code == 200
    assert "path=/health" in caplog.text
    assert "request_id=trace-normal-0001" in caplog.text


def test_exception_logging_redacts_secrets_and_keeps_error_type() -> None:
    logger = logging.getLogger("careeros.test_exception_redaction")
    logger.setLevel(logging.ERROR)
    logger.propagate = False
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.addFilter(SecretRedactingFilter())
    handler.setFormatter(SecretRedactingFormatter("%(levelname)s %(message)s"))
    logger.addHandler(handler)
    try:
        try:
            raise RuntimeError(
                f"failed for token={TEST_TOKEN} Authorization: Bearer gho_secret999 sk-abc123"
            )
        except RuntimeError:
            logger.exception(
                f"path=/api/v1/public/portfolios/{TEST_TOKEN} token=querysecret123"
            )
    finally:
        logger.removeHandler(handler)
    output = stream.getvalue()
    for raw in (TEST_TOKEN, "gho_secret999", "sk-abc123", "querysecret123"):
        assert raw not in output
    assert "RuntimeError" in output
    assert "[REDACTED]" in output


def test_invalid_expired_and_revoked_tokens_keep_behavior_without_log_leak(
    client: TestClient,
    seeded_db: Session,
    caplog: pytest.LogCaptureFixture,
) -> None:
    headers = _register_login_headers(client, "logsec_states@careeros.ai")
    caplog.set_level(logging.INFO, logger="careeros.http")

    invalid_token = "InvalidButSensitiveToken_1234567890"
    res = client.get(
        f"/api/v1/public/portfolios/{invalid_token}",
        headers={"X-Request-ID": "trace-invalid"},
    )
    assert res.status_code == 404
    assert invalid_token not in caplog.text
    assert "/api/v1/public/portfolios/[REDACTED]" in caplog.text

    token, link_id = _make_public_share(client, headers)
    caplog.clear()
    assert client.get(
        f"/api/v1/public/portfolios/{token}",
        headers={"X-Request-ID": "trace-valid"},
    ).status_code == 200

    link = seeded_db.scalar(select(PortfolioShareLink).where(PortfolioShareLink.id == UUID(link_id)))
    assert link is not None
    link.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
    seeded_db.commit()
    assert client.get(
        f"/api/v1/public/portfolios/{token}",
        headers={"X-Request-ID": "trace-expired"},
    ).status_code == 404

    link.expires_at = datetime.now(timezone.utc) + timedelta(days=7)
    seeded_db.commit()
    assert client.delete(
        f"/api/v1/portfolio/share-links/{link_id}", headers=headers
    ).status_code == 200
    assert client.get(
        f"/api/v1/public/portfolios/{token}",
        headers={"X-Request-ID": "trace-revoked"},
    ).status_code == 404

    assert token not in caplog.text
    assert "trace-valid" in caplog.text
    assert "trace-expired" in caplog.text
    assert "trace-revoked" in caplog.text
    assert "/api/v1/public/portfolios/[REDACTED]" in caplog.text


def test_unhandled_exception_logs_sanitized_fields(
    caplog: pytest.LogCaptureFixture,
) -> None:
    import asyncio

    from starlette.requests import Request as StarletteRequest

    from app.main import unhandled_exception_handler

    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": f"/api/v1/public/portfolios/{TEST_TOKEN}",
        "raw_path": f"/api/v1/public/portfolios/{TEST_TOKEN}".encode(),
        "query_string": b"",
        "headers": [(b"x-request-id", b"trace-boom")],
        "client": ("127.0.0.1", 1234),
        "server": ("testserver", 80),
        "root_path": "",
        "state": {"request_id": "trace-boom"},
    }
    request = StarletteRequest(scope)
    caplog.set_level(logging.ERROR, logger="careeros.errors")
    response = asyncio.run(
        unhandled_exception_handler(request, RuntimeError(f"secret token={TEST_TOKEN}"))
    )
    assert response.status_code == 500
    assert response.body == b'{"detail":"Internal server error"}'
    captured = caplog.text
    assert TEST_TOKEN not in captured
    assert "RuntimeError" in captured
    assert "request_id=trace-boom" in captured
    assert "path=/api/v1/public/portfolios/[REDACTED]" in captured
    assert "status=500" in captured


def test_uvicorn_access_formatter_preserves_levelprefix_and_redacts() -> None:
    from uvicorn.logging import AccessFormatter

    from app.core.observability import _install_redaction

    logger = logging.getLogger("careeros.test_uvicorn_access")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(
        AccessFormatter(
            fmt='%(levelprefix)s %(client_addr)s - "%(request_line)s" %(status_code)s',
            use_colors=False,
        )
    )
    logger.addHandler(handler)
    try:
        _install_redaction(logger)
        # Re-installing must remain idempotent and not double-wrap.
        wrapped = handler.formatter
        _install_redaction(logger)
        assert handler.formatter is wrapped

        logger.info(
            '%s - "%s %s HTTP/%s" %d',
            "127.0.0.1:50000",
            "GET",
            f"/api/v1/public/portfolios/{TEST_TOKEN}?token=querysecret999",
            "1.1",
            200,
        )
    finally:
        logger.removeHandler(handler)

    output = stream.getvalue()
    assert "INFO:" in output
    assert "127.0.0.1:50000" in output
    assert "200" in output
    assert TEST_TOKEN not in output
    assert "querysecret999" not in output
    assert "/api/v1/public/portfolios/[REDACTED]" in output


def test_uvicorn_default_formatter_preserves_levelprefix_and_redacts() -> None:
    from uvicorn.logging import DefaultFormatter

    from app.core.observability import _install_redaction

    logger = logging.getLogger("careeros.test_uvicorn_error")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(
        DefaultFormatter(
            fmt="%(levelprefix)s %(message)s",
            use_colors=False,
        )
    )
    logger.addHandler(handler)
    try:
        _install_redaction(logger)
        logger.error("Upstream call failed with Bearer gho_secretToken999")
    finally:
        logger.removeHandler(handler)

    output = stream.getvalue()
    assert "ERROR:" in output
    assert "gho_secretToken999" not in output
    assert "[REDACTED]" in output
