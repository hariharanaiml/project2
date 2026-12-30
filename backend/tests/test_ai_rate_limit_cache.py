"""Subphase 3G-D tests: AI rate limiting, response caching, single-flight, and provider resilience."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import threading
import time
from typing import Callable
from unittest.mock import patch
from uuid import UUID

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.ai_control import (
    cached_ai_json,
    get_ai_usage_snapshot,
    reset_ai_usage_metrics,
)
from app.core.config import get_settings
from app.core.rate_limit import (
    enforce_ai_rate_limit,
    enforce_rate_limit,
    reset_rate_limits,
)
from app.services.roadmap_ai import personalise_roadmap_content

_REAL_HTTPX_CLIENT = httpx.Client


def _install_transport(module: str, handler: Callable[[httpx.Request], httpx.Response]):
    transport = httpx.MockTransport(handler)

    def _factory(*args, **kwargs):
        kwargs.pop("transport", None)
        return _REAL_HTTPX_CLIENT(transport=transport, **kwargs)

    return patch(f"{module}.httpx.Client", side_effect=_factory)


def _register_and_login(
    client: TestClient,
    email: str,
    full_name: str = "AI Control Student",
) -> tuple[dict[str, str], UUID]:
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": full_name},
    )
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    me = client.get("/api/v1/auth/me", headers=headers).json()
    return headers, UUID(me["id"])


def _enable_llm(monkeypatch: pytest.MonkeyPatch, *, retries: int = 0) -> None:
    monkeypatch.setenv("LLM_API_KEY", "sk-test-3gd-DO-NOT-CALL-LIVE")
    monkeypatch.setenv("LLM_MAX_RETRIES", str(retries))
    get_settings.cache_clear()


def _skill_gap_handler(
    counter: list[int],
    *,
    status_code: int = 200,
    prefix: str = "AI insight",
    usage: dict | None = None,
) -> Callable[[httpx.Request], httpx.Response]:
    def handler(request: httpx.Request) -> httpx.Response:
        counter.append(1)
        if status_code != 200:
            return httpx.Response(status_code, json={"error": "provider failure"})
        body = {
            "summary": f"{prefix} #{len(counter)}",
            "strongest_areas": ["Python"],
            "priority_focus_areas": ["SQL"],
            "beginner_explanation": f"{prefix} explanation #{len(counter)}",
        }
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": json.dumps(body)}}],
                "usage": usage or {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            },
        )

    return handler


def _backend_role_id(client: TestClient, headers: dict[str, str]) -> str:
    careers = client.get("/api/v1/careers", headers=headers).json()
    return next(c["id"] for c in careers if c["slug"] == "backend-developer")


def _onboard(client: TestClient, headers: dict[str, str], skills: list[str]) -> None:
    res = client.post(
        "/api/v1/students/me/complete-onboarding",
        json={
            "full_name": "AI Control Student",
            "education_level": "Undergraduate",
            "degree": "B.S. Computer Science",
            "specialization": "Backend",
            "institution": "State University",
            "graduation_year": 2026,
            "current_year_of_study": 3,
            "interests": ["Backend", "Databases"],
            "self_reported_skills": skills,
            "preferred_career": "Backend Developer",
            "weekly_learning_hours": 10,
            "target_timeline": "3 months",
        },
        headers=headers,
    )
    assert res.status_code == 200


def _skill_gap_call(client: TestClient, headers: dict[str, str], role_id: str):
    return client.get(
        f"/api/v1/students/me/career-matches/{role_id}/skill-gaps",
        headers=headers,
    )


def test_ai_rate_limit_enforces_quota_retry_after_and_user_isolation(
    client: TestClient,
    seeded_db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enable_llm(monkeypatch)
    monkeypatch.setenv("RATE_LIMIT_AI_REQUESTS", "2")
    get_settings.cache_clear()
    reset_rate_limits()
    try:
        headers_a, _ = _register_and_login(client, "3gd_limit_a@careeros.ai")
        headers_b, _ = _register_and_login(client, "3gd_limit_b@careeros.ai")
        role_a = _backend_role_id(client, headers_a)
        role_b = _backend_role_id(client, headers_b)
        calls: list[int] = []

        with _install_transport("app.services.ai_provider", _skill_gap_handler(calls)):
            r1 = _skill_gap_call(client, headers_a, role_a)
            r2 = _skill_gap_call(client, headers_a, role_a)
            r3 = _skill_gap_call(client, headers_a, role_a)
            # Unrelated ordinary GET stays available even when AI quota is exhausted.
            ordinary = client.get("/api/v1/careers", headers=headers_a)
            # Second user has an independent quota.
            other = _skill_gap_call(client, headers_b, role_b)

        assert r1.status_code == 200 and r2.status_code == 200
        assert r3.status_code == 429
        retry_after = int(r3.headers["Retry-After"])
        assert retry_after >= 1
        assert ordinary.status_code == 200
        assert other.status_code == 200
        assert len(calls) == 2  # A's second call was a cache hit; B called the provider.
    finally:
        reset_rate_limits()
        get_settings.cache_clear()


def test_simultaneous_requests_cannot_exceed_quota_and_storage_failure_is_fail_safe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reset_rate_limits()
    barrier = threading.Barrier(2)

    def worker():
        barrier.wait(timeout=5)
        try:
            enforce_ai_rate_limit(
                "simultaneous_scope",
                user_id="user-quota-1",
                limit=1,
                window_seconds=60,
            )
            return "ok"
        except HTTPException as exc:
            return exc.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = [f.result(timeout=10) for f in (pool.submit(worker), pool.submit(worker))]

    assert sorted(outcomes, key=str) == [429, "ok"]

    # Simulate shared PostgreSQL rate-limit storage failing; local fallback must still limit.
    class _FakePostgresEngine:
        class dialect:
            name = "postgresql"

    monkeypatch.setattr(
        "app.core.rate_limit.resolve_engine",
        lambda db=None: _FakePostgresEngine(),
    )
    monkeypatch.setattr(
        "app.core.ai_control.distributed_rate_limit_check",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("storage down")),
    )
    reset_rate_limits()
    enforce_rate_limit("fallback_scope", subject_key="u1", limit=1, window_seconds=60)
    with pytest.raises(HTTPException) as exc_info:
        enforce_rate_limit("fallback_scope", subject_key="u1", limit=1, window_seconds=60)
    assert exc_info.value.status_code == 429
    reset_rate_limits()


def test_sqlite_local_limiter_preserves_429_and_retry_after(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reset_rate_limits()
    try:
        enforce_ai_rate_limit("sqlite_local_scope", user_id="sqlite-user", limit=1, window_seconds=60)
        with pytest.raises(HTTPException) as exc_info:
            enforce_ai_rate_limit(
                "sqlite_local_scope", user_id="sqlite-user", limit=1, window_seconds=60
            )
        assert exc_info.value.status_code == 429
        retry_after = int(exc_info.value.headers["Retry-After"])
        assert retry_after >= 1
    finally:
        reset_rate_limits()


def test_ai_rate_limit_fails_closed_503_when_shared_storage_unavailable_and_provider_not_called(
    client: TestClient,
    seeded_db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enable_llm(monkeypatch)
    monkeypatch.setenv("RATE_LIMIT_AI_REQUESTS", "5")
    get_settings.cache_clear()
    reset_rate_limits()
    headers, _ = _register_and_login(client, "3gd1_fail_closed@careeros.ai")
    role_id = _backend_role_id(client, headers)
    calls: list[int] = []
    secret_error = "password=supersecret host=db.internal SQL syntax error"

    class _FakePostgresEngine:
        class dialect:
            name = "postgresql"

    try:
        monkeypatch.setattr(
            "app.core.rate_limit.resolve_engine",
            lambda db=None: _FakePostgresEngine(),
        )
        monkeypatch.setattr(
            "app.core.rate_limit.distributed_rate_limit_check",
            lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError(secret_error)),
        )

        with _install_transport("app.services.ai_provider", _skill_gap_handler(calls)):
            result = _skill_gap_call(client, headers, role_id)

        assert result.status_code == 503
        assert result.json()["detail"] == (
            "AI service is temporarily unavailable. Please try again later."
        )
        body = result.text.lower()
        for leaked in ("supersecret", "db.internal", "sql", "runtimeerror", "postgres"):
            assert leaked not in body
        assert calls == []

        # Ordinary endpoints keep the local fail-safe limiter when shared storage fails.
        ordinary = client.post(
            "/api/v1/auth/login",
            json={"email": "3gd1_fail_closed@careeros.ai", "password": "Password123!"},
        )
        assert ordinary.status_code == 200
    finally:
        reset_rate_limits()
        get_settings.cache_clear()


def test_ai_cache_reuses_output_isolates_users_invalidates_on_data_change_and_expires(
    client: TestClient,
    seeded_db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enable_llm(monkeypatch)
    monkeypatch.setenv("RATE_LIMIT_AI_REQUESTS", "50")
    monkeypatch.setenv("AI_CACHE_TTL_SECONDS", "1")
    get_settings.cache_clear()
    reset_rate_limits()
    reset_ai_usage_metrics()
    try:
        headers_a, _ = _register_and_login(client, "3gd_cache_a@careeros.ai")
        headers_b, _ = _register_and_login(client, "3gd_cache_b@careeros.ai")
        _onboard(client, headers_a, ["Python"])
        _onboard(client, headers_b, ["Python"])
        role_a = _backend_role_id(client, headers_a)
        role_b = _backend_role_id(client, headers_b)
        calls: list[int] = []

        with _install_transport("app.services.ai_provider", _skill_gap_handler(calls)):
            first = _skill_gap_call(client, headers_a, role_a)
            second = _skill_gap_call(client, headers_a, role_a)
            assert first.status_code == 200 and second.status_code == 200
            assert first.json()["insights"]["summary"] == "AI insight #1"
            assert second.json()["insights"]["summary"] == "AI insight #1"
            assert len(calls) == 1  # identical request reused cached output

            # Different user must never receive another user's cached AI response.
            other = _skill_gap_call(client, headers_b, role_b)
            assert other.status_code == 200
            assert other.json()["insights"]["summary"] == "AI insight #2"
            assert len(calls) == 2

            # Relevant evidence/profile change invalidates stale cache result.
            _onboard(client, headers_a, ["Python", "SQL"])
            changed = _skill_gap_call(client, headers_a, role_a)
            assert changed.status_code == 200
            assert changed.json()["insights"]["summary"] == "AI insight #3"
            assert len(calls) == 3

            # Expired entry is recomputed after TTL.
            time.sleep(1.15)
            expired = _skill_gap_call(client, headers_a, role_a)
            assert expired.status_code == 200
            assert expired.json()["insights"]["summary"] == "AI insight #4"
            assert len(calls) == 4

        usage = get_ai_usage_snapshot()
        assert usage["provider_calls"] == 4
        assert usage["provider_successes"] == 4
        assert usage["total_tokens"] == 60  # 4 calls * 15 tokens; cache hits add no provider calls
        assert usage["cache_hits"] >= 1
        assert usage["cache_misses"] >= 1
    finally:
        reset_rate_limits()
        get_settings.cache_clear()


def test_provider_failures_are_not_cached_and_cache_unavailable_does_not_break_feature(
    client: TestClient,
    seeded_db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enable_llm(monkeypatch)
    monkeypatch.setenv("RATE_LIMIT_AI_REQUESTS", "50")
    get_settings.cache_clear()
    reset_rate_limits()
    try:
        headers, _ = _register_and_login(client, "3gd_fail_cache@careeros.ai")
        role_id = _backend_role_id(client, headers)
        calls: list[int] = []
        state = {"fail": True}

        base_handler = _skill_gap_handler(calls)

        def flaky_handler(request: httpx.Request) -> httpx.Response:
            if state["fail"]:
                calls.append(1)
                state["fail"] = False
                return httpx.Response(503, json={"error": "unavailable"})
            return base_handler(request)

        with _install_transport("app.services.ai_provider", flaky_handler):
            first = _skill_gap_call(client, headers, role_id)
            second = _skill_gap_call(client, headers, role_id)

        assert first.status_code == 200
        assert first.json()["insights"]["source"] == "deterministic_fallback"
        assert second.status_code == 200
        assert second.json()["insights"]["source"] == "llm"
        assert len(calls) == 2  # failure was not cached; second request reached provider

        # Cache storage failure must not corrupt or break the AI endpoint.
        reset_rate_limits()
        calls2: list[int] = []
        with patch(
            "app.core.ai_control._local_cache.get",
            side_effect=RuntimeError("cache read down"),
        ), patch(
            "app.core.ai_control._local_cache.set",
            side_effect=RuntimeError("cache write down"),
        ), _install_transport("app.services.ai_provider", _skill_gap_handler(calls2)):
            r1 = _skill_gap_call(client, headers, role_id)
            r2 = _skill_gap_call(client, headers, role_id)
        assert r1.status_code == 200 and r2.status_code == 200
        assert r1.json()["insights"]["source"] == "llm"
        assert len(calls2) == 2
    finally:
        reset_rate_limits()
        get_settings.cache_clear()


def test_single_flight_deduplicates_identical_requests_releases_failures_and_does_not_block_others(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reset_rate_limits()
    monkeypatch.setenv("AI_CACHE_ENABLED", "true")
    get_settings.cache_clear()
    try:
        compute_calls = {"count": 0}
        entered = threading.Event()
        release = threading.Event()

        def compute() -> dict:
            compute_calls["count"] += 1
            entered.set()
            release.wait(timeout=5)
            return {"value": "single-flight-result"}

        results: list[tuple[dict | None, str]] = []

        def caller() -> None:
            results.append(
                cached_ai_json(
                    db=None,
                    user_id="single-flight-user",
                    namespace="test_single_flight",
                    cache_payload={"input": "same"},
                    compute=compute,
                )
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(caller)
            assert entered.wait(timeout=5)
            f2 = pool.submit(caller)
            time.sleep(0.1)
            release.set()
            f1.result(timeout=10)
            f2.result(timeout=10)

        assert compute_calls["count"] == 1
        assert all(result[0] == {"value": "single-flight-result"} for result in results)

        # Failed first computation releases coordination lock so a later request can proceed.
        reset_rate_limits()
        attempts = {"count": 0}

        def failing_compute() -> dict | None:
            attempts["count"] += 1
            if attempts["count"] == 1:
                return None
            return {"value": "recovered"}

        first_payload, _ = cached_ai_json(
            db=None,
            user_id="fail-user",
            namespace="test_failure_release",
            cache_payload={"input": "retry"},
            compute=failing_compute,
        )
        second_payload, _ = cached_ai_json(
            db=None,
            user_id="fail-user",
            namespace="test_failure_release",
            cache_payload={"input": "retry"},
            compute=failing_compute,
        )
        assert first_payload is None
        assert second_payload == {"value": "recovered"}

        # Unrelated keys must run concurrently and never share a global serialization lock.
        barrier = threading.Barrier(2)

        def concurrent_compute(tag: str) -> Callable[[], dict]:
            def _compute() -> dict:
                barrier.wait(timeout=3)
                return {"value": tag}

            return _compute

        with ThreadPoolExecutor(max_workers=2) as pool:
            f_a = pool.submit(
                cached_ai_json,
                db=None,
                user_id="parallel-user",
                namespace="test_parallel",
                cache_payload={"input": "A"},
                compute=concurrent_compute("A"),
            )
            f_b = pool.submit(
                cached_ai_json,
                db=None,
                user_id="parallel-user",
                namespace="test_parallel",
                cache_payload={"input": "B"},
                compute=concurrent_compute("B"),
            )
            out_a = f_a.result(timeout=10)
            out_b = f_b.result(timeout=10)
        assert out_a[0] == {"value": "A"}
        assert out_b[0] == {"value": "B"}
    finally:
        reset_rate_limits()
        get_settings.cache_clear()


def test_provider_timeout_429_500_and_malformed_json_fall_back_and_are_tracked(
    client: TestClient,
    seeded_db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enable_llm(monkeypatch)
    monkeypatch.setenv("RATE_LIMIT_AI_REQUESTS", "50")
    get_settings.cache_clear()
    reset_rate_limits()
    try:
        headers, _ = _register_and_login(client, "3gd_provider_resilience@careeros.ai")
        role_id = _backend_role_id(client, headers)

        def timeout_handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timeout", request=request)

        def malformed_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"choices": [{"message": {"content": "{bad-json"}}]})

        handlers: list[Callable[[httpx.Request], httpx.Response]] = [
            timeout_handler,
            lambda req: httpx.Response(429, json={"error": "rate limit"}),
            lambda req: httpx.Response(500, json={"error": "internal"}),
            malformed_handler,
        ]
        for handler in handlers:
            with _install_transport("app.services.ai_provider", handler):
                res = _skill_gap_call(client, headers, role_id)
            assert res.status_code == 200
            assert res.json()["insights"]["source"] == "deterministic_fallback"

        usage = get_ai_usage_snapshot()
        assert usage["provider_calls"] == 4
        assert usage["provider_failures"] == 4
        assert usage["provider_timeouts"] >= 1
        assert usage["provider_rate_limited"] >= 1
        assert usage["provider_invalid_output"] >= 1
    finally:
        reset_rate_limits()
        get_settings.cache_clear()


def test_mutating_and_interview_evaluations_are_not_cached_across_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enable_llm(monkeypatch, retries=0)
    reset_rate_limits()
    calls: list[int] = []

    def roadmap_handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "roadmap_motivation": f"Motivation #{len(calls)}",
                                    "phases": [],
                                    "tasks": [],
                                }
                            )
                        }
                    }
                ],
                "usage": {"prompt_tokens": 5, "completion_tokens": 5, "total_tokens": 10},
            },
        )

    try:
        with _install_transport("app.services.ai_provider", roadmap_handler):
            m1, _, _, meta1 = personalise_roadmap_content(
                "Backend Developer", 12, 10, ["Backend"], "Undergraduate", [], []
            )
            m2, _, _, meta2 = personalise_roadmap_content(
                "Backend Developer", 12, 10, ["Backend"], "Undergraduate", [], []
            )
        assert m1 == "Motivation #1"
        assert m2 == "Motivation #2"
        assert meta1["fallback_used"] is False
        assert meta2["fallback_used"] is False
        assert len(calls) == 2
    finally:
        reset_rate_limits()
        get_settings.cache_clear()
