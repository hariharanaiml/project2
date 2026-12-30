"""Subphase 3G-H tests: general API rate limiting, proxy identity, body guards, cleanup."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import threading
import time
from uuid import uuid4

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session
from starlette.requests import Request

from app.core.config import get_settings
from app.core.rate_limit import (
    enforce_ai_rate_limit,
    enforce_rate_limit,
    normalize_ip,
    rate_limiter,
    reset_rate_limits,
    resolve_client_ip,
)
from app.core.observability import RequestBodyLimitMiddleware


def _set_env(monkeypatch: pytest.MonkeyPatch, **values: str) -> None:
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()


def _register_and_login(client: TestClient, email: str) -> dict[str, str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Rate Test Student"},
    )
    assert reg.status_code == 201, reg.text
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_authenticated_per_user_limit_returns_429_and_retry_after(
    client: TestClient,
    seeded_db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_env(
        monkeypatch,
        RATE_LIMIT_DEFAULT_REQUESTS="2",
        RATE_LIMIT_AUTH_REQUESTS="100",
    )
    reset_rate_limits()
    try:
        headers = _register_and_login(client, "3gh_user_limit@careeros.ai")
        first = client.get("/api/v1/careers", headers=headers)
        second = client.get("/api/v1/careers", headers=headers)
        third = client.get("/api/v1/careers", headers=headers)
        assert first.status_code == 200
        assert second.status_code == 200
        assert third.status_code == 429
        assert int(third.headers["Retry-After"]) >= 1
        detail = third.json()["detail"]
        assert "Rate limit exceeded" in detail
        for leaked in ("traceback", "password", "postgres", "sql"):
            assert leaked not in detail.lower()
    finally:
        reset_rate_limits()
        get_settings.cache_clear()


def test_two_users_receive_independent_limits(
    client: TestClient,
    seeded_db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_env(
        monkeypatch,
        RATE_LIMIT_DEFAULT_REQUESTS="1",
        RATE_LIMIT_AUTH_REQUESTS="100",
    )
    reset_rate_limits()
    try:
        headers_a = _register_and_login(client, "3gh_independent_a@careeros.ai")
        headers_b = _register_and_login(client, "3gh_independent_b@careeros.ai")
        assert client.get("/api/v1/careers", headers=headers_a).status_code == 200
        assert client.get("/api/v1/careers", headers=headers_a).status_code == 429
        # User B has a separate per-user bucket.
        assert client.get("/api/v1/careers", headers=headers_b).status_code == 200
    finally:
        reset_rate_limits()
        get_settings.cache_clear()


def test_unauthenticated_ip_limit_and_spoofed_forwarded_headers_are_ignored(
    client: TestClient,
    seeded_db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_env(
        monkeypatch,
        RATE_LIMIT_UNAUTHENTICATED_REQUESTS="1",
        RATE_LIMIT_AUTH_REQUESTS="100",
        TRUSTED_PROXY_IPS="",
    )
    reset_rate_limits()
    try:
        first = client.get("/api/v1/skills", headers={"X-Forwarded-For": "203.0.113.10"})
        # Different spoofed header must not create a fresh bucket without a trusted proxy.
        second = client.get("/api/v1/skills", headers={"X-Forwarded-For": "203.0.113.99"})
        assert first.status_code == 401  # unauthenticated but under limit
        assert second.status_code == 429
        assert int(second.headers["Retry-After"]) >= 1
    finally:
        reset_rate_limits()
        get_settings.cache_clear()


def _starlette_request(peer: str | None, headers: dict[str, str]) -> Request:
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "query_string": b"",
        "headers": [
            (key.lower().encode("latin-1"), value.encode("latin-1"))
            for key, value in headers.items()
        ],
        "client": (peer, 12345) if peer is not None else None,
    }
    return Request(scope)


def test_trusted_proxy_handling_uses_rightmost_untrusted_ip(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_env(monkeypatch, TRUSTED_PROXY_IPS="127.0.0.1/32,10.0.0.0/8")
    try:
        # Trusted peer: use rightmost non-proxy address; left spoofed entries are ignored.
        req = _starlette_request(
            "127.0.0.1",
            {"X-Forwarded-For": "203.0.113.7, 198.51.100.2, 10.1.1.1"},
        )
        assert resolve_client_ip(req) == "198.51.100.2"

        # Trusted peer with a simple chain.
        req = _starlette_request("10.2.3.4", {"X-Forwarded-For": "203.0.113.7"})
        assert resolve_client_ip(req) == "203.0.113.7"

        # Untrusted direct peer: forwarding headers are ignored.
        req = _starlette_request("192.0.2.50", {"X-Forwarded-For": "203.0.113.7"})
        assert resolve_client_ip(req) == "192.0.2.50"

        # Malformed header entries are skipped safely.
        req = _starlette_request(
            "127.0.0.1",
            {"X-Forwarded-For": "not-an-ip, 198.51.100.9"},
        )
        assert resolve_client_ip(req) == "198.51.100.9"

        # Missing client identity is handled without raising.
        req = _starlette_request(None, {"X-Forwarded-For": "203.0.113.7"})
        assert resolve_client_ip(req) == "unknown"

        # Normalization handles IPv6 forms and invalid values.
        assert normalize_ip("2001:0db8:0000::1") == "2001:db8::1"
        assert normalize_ip("[2001:db8::1]:443") == "2001:db8::1"
        assert normalize_ip("bad-value") is None
    finally:
        get_settings.cache_clear()


def test_concurrent_general_requests_are_atomic() -> None:
    reset_rate_limits()
    barrier = threading.Barrier(4)

    def worker() -> str | int:
        barrier.wait(timeout=5)
        try:
            enforce_rate_limit(
                "test_concurrent_general",
                subject_key="atomic-user",
                limit=2,
                window_seconds=60,
            )
            return "ok"
        except HTTPException as exc:
            return exc.status_code

    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            outcomes = [
                future.result(timeout=10)
                for future in [pool.submit(worker) for _ in range(4)]
            ]
        assert outcomes.count("ok") == 2
        assert outcomes.count(429) == 2
    finally:
        reset_rate_limits()


def test_storage_outage_keeps_general_fail_safe_and_ai_fail_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _FakePostgresEngine:
        class dialect:
            name = "postgresql"

    monkeypatch.setattr(
        "app.core.rate_limit.resolve_engine",
        lambda db=None: _FakePostgresEngine(),
    )
    secret_error = "password=supersecret host=db.internal SQL failure"
    monkeypatch.setattr(
        "app.core.rate_limit.distributed_rate_limit_check",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError(secret_error)),
    )
    reset_rate_limits()
    try:
        # General limiter falls back to the bounded local limiter (never unlimited).
        enforce_rate_limit("outage_general", subject_key="u1", limit=1, window_seconds=60)
        with pytest.raises(HTTPException) as exc_info:
            enforce_rate_limit("outage_general", subject_key="u1", limit=1, window_seconds=60)
        assert exc_info.value.status_code == 429
        assert int(exc_info.value.headers["Retry-After"]) >= 1

        # AI limiter still fails closed with a safe 503 message.
        with pytest.raises(HTTPException) as ai_exc:
            enforce_ai_rate_limit("outage_ai", user_id="u1", limit=1, window_seconds=60)
        assert ai_exc.value.status_code == 503
        assert ai_exc.value.detail == "AI service is temporarily unavailable. Please try again later."
        assert "supersecret" not in ai_exc.value.detail.lower()
    finally:
        reset_rate_limits()


def test_local_limiter_cleans_expired_keys_and_is_bounded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_env(
        monkeypatch,
        RATE_LIMIT_LOCAL_MAX_KEYS="5",
        RATE_LIMIT_CLEANUP_INTERVAL_SECONDS="3600",
    )
    reset_rate_limits()
    try:
        rate_limiter.check("cleanup_scope:user1", limit=1, window_seconds=1)
        assert rate_limiter.active_key_count == 1
        time.sleep(1.05)
        removed = rate_limiter.prune_expired()
        assert removed >= 1
        assert rate_limiter.active_key_count == 0

        for index in range(8):
            rate_limiter.check(f"bounded_scope:user-{index}", limit=1, window_seconds=60)
        assert rate_limiter.active_key_count <= 5
    finally:
        reset_rate_limits()
        get_settings.cache_clear()


def test_expensive_endpoint_limit_layers_over_general_limit(
    client: TestClient,
    seeded_db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_env(
        monkeypatch,
        RATE_LIMIT_AUTH_REQUESTS="100",
        RATE_LIMIT_DEFAULT_REQUESTS="50",
        RATE_LIMIT_EXPENSIVE_REQUESTS="1",
    )
    reset_rate_limits()
    try:
        headers = _register_and_login(client, "3gh_expensive@careeros.ai")
        first = client.post("/api/v1/portfolio/sync", headers=headers)
        second = client.post("/api/v1/portfolio/sync", headers=headers)
        ordinary = client.get("/api/v1/careers", headers=headers)
        assert first.status_code == 200, first.text
        assert second.status_code == 429
        assert int(second.headers["Retry-After"]) >= 1
        # General per-user budget is separate from the expensive-operation budget.
        assert ordinary.status_code == 200
    finally:
        reset_rate_limits()
        get_settings.cache_clear()


def test_legitimate_workflows_work_with_body_and_rate_guards(
    client: TestClient,
    seeded_db: Session,
) -> None:
    reset_rate_limits()
    get_settings.cache_clear()
    try:
        headers = _register_and_login(client, "3gh_workflow@careeros.ai")
        careers = client.get("/api/v1/careers", headers=headers)
        assert careers.status_code == 200
        skills = client.get("/api/v1/skills", headers=headers)
        assert skills.status_code == 200
        onboard = client.post(
            "/api/v1/students/me/complete-onboarding",
            json={
                "full_name": "Workflow Student",
                "education_level": "Undergraduate",
                "degree": "B.S. Computer Science",
                "specialization": "Backend",
                "institution": "State University",
                "graduation_year": 2026,
                "current_year_of_study": 3,
                "interests": ["Backend"],
                "self_reported_skills": ["Python"],
                "preferred_career": "Backend Developer",
                "weekly_learning_hours": 10,
                "target_timeline": "3 months",
            },
            headers=headers,
        )
        assert onboard.status_code == 200, onboard.text
        passport = client.get("/api/v1/students/me/skill-passport", headers=headers)
        assert passport.status_code == 200
        portfolio = client.get("/api/v1/portfolio", headers=headers)
        assert portfolio.status_code == 200
    finally:
        reset_rate_limits()


def test_ai_rate_limit_semantics_remain_unchanged() -> None:
    reset_rate_limits()
    get_settings.cache_clear()
    try:
        enforce_ai_rate_limit("ai_unchanged_scope", user_id="ai-user", limit=1, window_seconds=60)
        with pytest.raises(HTTPException) as exc_info:
            enforce_ai_rate_limit(
                "ai_unchanged_scope", user_id="ai-user", limit=1, window_seconds=60
            )
        assert exc_info.value.status_code == 429
        assert int(exc_info.value.headers["Retry-After"]) >= 1
        # The general scope is independent from the AI quota scope.
        enforce_rate_limit("api_user", subject_key="user:ai-user", limit=5, window_seconds=60)
    finally:
        reset_rate_limits()


# ---------------------------------------------------------------------------
# Request body guard tests
# ---------------------------------------------------------------------------

def test_request_body_below_limit_is_accepted(
    client: TestClient,
    seeded_db: Session,
) -> None:
    get_settings.cache_clear()
    res = client.post(
        "/api/v1/auth/login",
        json={"email": "below-limit@careeros.ai", "password": "wrong-password"},
    )
    assert res.status_code == 401  # body passed the guard and reached validation


def test_request_body_exceeding_limit_returns_413_before_app(
    client: TestClient,
    seeded_db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_env(monkeypatch, MAX_REQUEST_BODY_BYTES="128", RATE_LIMIT_AUTH_REQUESTS="100")
    reset_rate_limits()
    try:
        payload = json.dumps(
            {"email": "big-body@careeros.ai", "password": "x" * 500}
        ).encode("utf-8")
        res = client.post(
            "/api/v1/auth/login",
            content=payload,
            headers={
                "Content-Type": "application/json",
                "Content-Length": str(len(payload)),
                "X-Request-ID": "trace-413",
            },
        )
        assert res.status_code == 413
        assert res.json()["detail"] == "Request payload exceeds maximum allowed size."
        assert res.headers["X-Request-ID"] == "trace-413"
    finally:
        reset_rate_limits()
        get_settings.cache_clear()


def test_deeply_nested_json_is_rejected(
    client: TestClient,
    seeded_db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_env(monkeypatch, MAX_REQUEST_JSON_DEPTH="8", RATE_LIMIT_AUTH_REQUESTS="100")
    reset_rate_limits()
    try:
        nested = "[" * 20 + "]" * 20
        body = '{"email": ' + nested + ', "password": "wrong-password"}'
        res = client.post(
            "/api/v1/auth/login",
            content=body,
            headers={"Content-Type": "application/json"},
        )
        assert res.status_code == 400
        assert res.json()["detail"] == "JSON payload is too deeply nested."
    finally:
        reset_rate_limits()
        get_settings.cache_clear()


def _drive_body_guard(
    messages: list[dict],
    *,
    headers: list[tuple[str, str]] | None = None,
) -> list[dict]:
    sent: list[dict] = []

    async def fake_app(scope, receive, send):
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                break
            if message["type"] == "http.request" and not message.get("more_body", False):
                break
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", b"application/json")],
            }
        )
        await send({"type": "http.response.body", "body": b'{"ok":true}'})

    queue = list(messages)

    async def receive():
        if queue:
            return queue.pop(0)
        return {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/auth/login",
        "query_string": b"",
        "headers": [
            (key.lower().encode("latin-1"), value.encode("latin-1"))
            for key, value in (headers or [])
        ],
        "client": ("127.0.0.1", 12345),
    }
    middleware = RequestBodyLimitMiddleware(fake_app)
    asyncio.run(middleware(scope, receive, send))
    return sent


def _status_from_sent(sent: list[dict]) -> int:
    for message in sent:
        if message["type"] == "http.response.start":
            return int(message["status"])
    raise AssertionError("No response start message was sent")


def test_chunked_body_over_limit_is_rejected_and_below_limit_passes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_env(monkeypatch, MAX_REQUEST_BODY_BYTES="10")
    try:
        over = [
            {"type": "http.request", "body": b"123456", "more_body": True},
            {"type": "http.request", "body": b"789012", "more_body": False},
        ]
        sent = _drive_body_guard(over, headers=[("Content-Type", "text/plain")])
        assert _status_from_sent(sent) == 413

        within = [
            {"type": "http.request", "body": b"1234", "more_body": True},
            {"type": "http.request", "body": b"5678", "more_body": False},
        ]
        sent_ok = _drive_body_guard(within, headers=[("Content-Type", "text/plain")])
        assert _status_from_sent(sent_ok) == 200
    finally:
        get_settings.cache_clear()


def test_misleading_and_invalid_content_length_handling(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_env(monkeypatch, MAX_REQUEST_BODY_BYTES="10")
    try:
        # Declared Content-Length is small, actual body is too large.
        sent = _drive_body_guard(
            [{"type": "http.request", "body": b"x" * 20, "more_body": False}],
            headers=[("Content-Type", "text/plain"), ("Content-Length", "2")],
        )
        assert _status_from_sent(sent) == 413

        # Non-numeric Content-Length is rejected.
        sent_invalid = _drive_body_guard(
            [{"type": "http.request", "body": b"abc", "more_body": False}],
            headers=[("Content-Type", "text/plain"), ("Content-Length", "not-a-number")],
        )
        assert _status_from_sent(sent_invalid) == 400

        # Negative Content-Length is rejected.
        sent_negative = _drive_body_guard(
            [{"type": "http.request", "body": b"abc", "more_body": False}],
            headers=[("Content-Type", "text/plain"), ("Content-Length", "-5")],
        )
        assert _status_from_sent(sent_negative) == 400

        # Conflicting duplicate Content-Length headers are rejected.
        sent_conflict = _drive_body_guard(
            [{"type": "http.request", "body": b"abc", "more_body": False}],
            headers=[
                ("Content-Type", "text/plain"),
                ("Content-Length", "3"),
                ("Content-Length", "4"),
            ],
        )
        assert _status_from_sent(sent_conflict) == 400

        # Valid declared size within limit is accepted.
        sent_ok = _drive_body_guard(
            [{"type": "http.request", "body": b"abc", "more_body": False}],
            headers=[("Content-Type", "text/plain"), ("Content-Length", "3")],
        )
        assert _status_from_sent(sent_ok) == 200
    finally:
        get_settings.cache_clear()
