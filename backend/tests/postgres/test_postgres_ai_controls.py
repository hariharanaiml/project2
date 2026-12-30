"""PostgreSQL integration tests for shared AI cache, rate limits, and single-flight coordination."""

from concurrent.futures import ThreadPoolExecutor
import threading
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import func, select, text

from app.core.ai_control import cached_ai_json, distributed_rate_limit_check
from app.core.config import get_settings
from app.core.rate_limit import enforce_ai_rate_limit, reset_rate_limits
from app.models.assessment import AssessmentAnswer, AssessmentAttempt
from app.models.user import User

pytestmark = pytest.mark.postgres


def _patch_ai_transport(monkeypatch: pytest.MonkeyPatch, handler) -> None:
    transport = httpx.MockTransport(handler)
    real_client = httpx.Client

    def _factory(*args, **kwargs):
        kwargs.pop("transport", None)
        return real_client(transport=transport, **kwargs)

    monkeypatch.setattr("app.services.ai_provider.httpx.Client", _factory)


def test_shared_ai_cache_and_rate_limit_are_consistent_across_sessions(
    pg_engine,
    pg_session_factory,
) -> None:
    reset_rate_limits()
    settings = get_settings()
    old_cache = settings.ai_cache_enabled
    try:
        settings.ai_cache_enabled = True
        user_a = str(uuid4())
        user_b = str(uuid4())
        compute_calls = {"count": 0}

        def compute() -> dict:
            compute_calls["count"] += 1
            return {"value": f"result-{compute_calls['count']}"}

        s1 = pg_session_factory()
        s2 = pg_session_factory()
        try:
            r1, status1 = cached_ai_json(
                db=s1,
                user_id=user_a,
                namespace="pg_shared_cache_test",
                cache_payload={"input": "same"},
                compute=compute,
                ttl_seconds=60,
            )
            r2, status2 = cached_ai_json(
                db=s2,
                user_id=user_a,
                namespace="pg_shared_cache_test",
                cache_payload={"input": "same"},
                compute=compute,
                ttl_seconds=60,
            )
            calls_after_shared = compute_calls["count"]
            r3, _ = cached_ai_json(
                db=s1,
                user_id=user_b,
                namespace="pg_shared_cache_test",
                cache_payload={"input": "same"},
                compute=compute,
                ttl_seconds=60,
            )
        finally:
            s1.close()
            s2.close()

        assert r1 == {"value": "result-1"}
        assert status1 == "computed"
        assert r2 == {"value": "result-1"}
        assert status2 == "cache_hit"
        assert calls_after_shared == 1
        # Different user must never reuse another user's cached private response.
        assert r3 == {"value": "result-2"}
        assert compute_calls["count"] == 2

        scope = "pg_shared_rate_test"
        subject = str(uuid4())
        outcomes = [
            distributed_rate_limit_check(
                pg_engine,
                scope=scope,
                subject_key=subject,
                limit=2,
                window_seconds=60,
            )
            for _ in range(3)
        ]
        assert outcomes[0][0] is True
        assert outcomes[1][0] is True
        assert outcomes[2][0] is False
        assert outcomes[2][1] >= 1
    finally:
        settings.ai_cache_enabled = old_cache
        reset_rate_limits()


def test_single_flight_coordinates_across_separate_sessions(pg_engine, pg_session_factory) -> None:
    reset_rate_limits()
    settings = get_settings()
    old_cache = settings.ai_cache_enabled
    compute_calls = {"count": 0}
    entered = threading.Event()
    release = threading.Event()

    def compute() -> dict:
        compute_calls["count"] += 1
        entered.set()
        release.wait(timeout=5)
        return {"value": "shared-single-flight"}

    def call() -> tuple[dict | None, str]:
        session = pg_session_factory()
        try:
            return cached_ai_json(
                db=session,
                user_id=user_id,
                namespace="pg_single_flight_test",
                cache_payload={"input": "identical"},
                compute=compute,
                ttl_seconds=60,
            )
        finally:
            session.close()

    user_id = str(uuid4())
    try:
        settings.ai_cache_enabled = True
        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(call)
            assert entered.wait(timeout=5)
            f2 = pool.submit(call)
            release.set()
            first = f1.result(timeout=15)
            second = f2.result(timeout=15)
        assert compute_calls["count"] == 1
        assert first[0] == {"value": "shared-single-flight"}
        assert second[0] == {"value": "shared-single-flight"}
    finally:
        settings.ai_cache_enabled = old_cache
        reset_rate_limits()


def test_shared_rate_limit_blocks_across_sessions_and_concurrent_workers(
    pg_engine,
    pg_session_factory,
) -> None:
    reset_rate_limits()
    scope = f"pg_shared_quota_{uuid4().hex}"
    user = str(uuid4())
    try:
        s1 = pg_session_factory()
        s2 = pg_session_factory()
        try:
            enforce_ai_rate_limit(scope, user_id=user, db=s1, limit=1, window_seconds=60)
            with pytest.raises(HTTPException) as exc_info:
                enforce_ai_rate_limit(scope, user_id=user, db=s2, limit=1, window_seconds=60)
            assert exc_info.value.status_code == 429
            retry_after = int(exc_info.value.headers["Retry-After"])
            assert retry_after >= 1
            # A different user keeps an independent quota.
            enforce_ai_rate_limit(scope, user_id=str(uuid4()), db=s2, limit=1, window_seconds=60)
        finally:
            s1.close()
            s2.close()

        # Two independent sessions racing on one quota cannot both pass.
        race_scope = f"pg_shared_race_{uuid4().hex}"
        race_user = str(uuid4())
        barrier = threading.Barrier(2)

        def worker() -> str | int:
            session = pg_session_factory()
            try:
                barrier.wait(timeout=10)
                try:
                    enforce_ai_rate_limit(
                        race_scope,
                        user_id=race_user,
                        db=session,
                        limit=1,
                        window_seconds=60,
                    )
                    return "ok"
                except HTTPException as exc:
                    return exc.status_code
            finally:
                session.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = [future.result(timeout=20) for future in (pool.submit(worker), pool.submit(worker))]
        assert sorted(outcomes, key=str) == [429, "ok"]
    finally:
        reset_rate_limits()


def test_shared_rate_limit_failure_returns_503_blocks_provider_and_keeps_ordinary_and_transactions_working(
    pg_client,
    pg_seeded_session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reset_rate_limits()
    monkeypatch.setenv("LLM_API_KEY", "sk-test-3gd1-DO-NOT-CALL-LIVE")
    monkeypatch.setenv("RATE_LIMIT_AI_REQUESTS", "5")
    get_settings.cache_clear()
    provider_calls: list[int] = []

    def fake_llm_handler(request: httpx.Request) -> httpx.Response:
        provider_calls.append(1)
        return httpx.Response(500, json={"error": "unexpected provider call"})

    _patch_ai_transport(monkeypatch, fake_llm_handler)

    email = f"pg3gd1-{uuid4().hex}@careeros.ai"
    try:
        reg = pg_client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": "Password123!", "full_name": "PG Failure User"},
        )
        assert reg.status_code == 201
        login = pg_client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "Password123!"},
        )
        assert login.status_code == 200
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        careers = pg_client.get("/api/v1/careers", headers=headers)
        assert careers.status_code == 200
        role_id = next(c["id"] for c in careers.json() if c["slug"] == "backend-developer")
        secret_error = "password=supersecret host=db.internal SQL syntax error"

        with monkeypatch.context() as mp:
            mp.setattr(
                "app.core.rate_limit.distributed_rate_limit_check",
                lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError(secret_error)),
            )
            result = pg_client.get(
                f"/api/v1/students/me/career-matches/{role_id}/skill-gaps",
                headers=headers,
            )
            assert result.status_code == 503
            assert result.json()["detail"] == (
                "AI service is temporarily unavailable. Please try again later."
            )
            body = result.text.lower()
            for leaked in ("supersecret", "db.internal", "sql", "runtimeerror", "postgres"):
                assert leaked not in body
            assert provider_calls == []

            # Ordinary non-AI endpoint behavior is preserved via local fail-safe limiting.
            ordinary = pg_client.get("/api/v1/careers", headers=headers)
            assert ordinary.status_code == 200
            ordinary_login = pg_client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": "Password123!"},
            )
            assert ordinary_login.status_code == 200

            # A request-scoped session stays usable after the shared limiter error.
            db = pg_seeded_session
            with pytest.raises(HTTPException) as exc_info:
                enforce_ai_rate_limit(
                    "pg_failure_tx_check",
                    user_id=str(uuid4()),
                    db=db,
                    limit=5,
                    window_seconds=60,
                )
            assert exc_info.value.status_code == 503
            assert db.execute(text("SELECT 1")).scalar_one() == 1
            assert db.scalar(select(User).where(User.email == email)) is not None
    finally:
        reset_rate_limits()
        get_settings.cache_clear()


def test_assessment_submission_succeeds_when_ai_storage_and_insights_are_unavailable(
    pg_client,
    pg_seeded_session,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reset_rate_limits()
    monkeypatch.setenv("LLM_API_KEY", "sk-test-3gd1-DO-NOT-CALL-LIVE")
    monkeypatch.setenv("RATE_LIMIT_AI_REQUESTS", "5")
    get_settings.cache_clear()
    provider_calls: list[int] = []

    def unavailable_llm_handler(request: httpx.Request) -> httpx.Response:
        provider_calls.append(1)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "{malformed-json"}}]},
        )

    _patch_ai_transport(monkeypatch, unavailable_llm_handler)

    def broken_storage(*args, **kwargs):
        raise RuntimeError("shared storage down")

    email = f"pg3gd1-submit-{uuid4().hex}@careeros.ai"
    try:
        monkeypatch.setattr(
            "app.core.rate_limit.distributed_rate_limit_check", broken_storage
        )
        monkeypatch.setattr("app.core.ai_control._pg_cache_get", broken_storage)
        monkeypatch.setattr("app.core.ai_control._pg_cache_set", broken_storage)

        reg = pg_client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": "Password123!", "full_name": "PG Submit User"},
        )
        assert reg.status_code == 201
        login = pg_client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "Password123!"},
        )
        assert login.status_code == 200
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        careers = pg_client.get("/api/v1/careers", headers=headers).json()
        career_id = next(c["id"] for c in careers if c["slug"] == "backend-developer")
        assessment = pg_client.get(
            f"/api/v1/careers/{career_id}/assessment", headers=headers
        ).json()
        attempt_res = pg_client.post(
            f"/api/v1/assessments/{assessment['id']}/attempts", headers=headers
        )
        assert attempt_res.status_code == 201
        attempt_id = attempt_res.json()["attempt_id"]
        answers = [
            {"question_id": q["id"], "selected_option_index": 0}
            for q in assessment["questions"]
        ]
        submit = pg_client.post(
            f"/api/v1/assessments/attempts/{attempt_id}/submit",
            json={"answers": answers},
            headers=headers,
        )
        assert submit.status_code == 200
        result = submit.json()
        assert result["status"] == "submitted"
        assert result["score_percentage"] == 100.0
        assert result["correct_count"] == len(answers)
        assert result["insights"]["source"] == "deterministic_fallback"
        calls_after_submit = len(provider_calls)

        # Submitted-result read is a protected AI endpoint: fail closed, no LLM call.
        get_result = pg_client.get(
            f"/api/v1/assessments/attempts/{attempt_id}", headers=headers
        )
        assert get_result.status_code == 503
        assert len(provider_calls) == calls_after_submit

        verify = pg_session_factory()
        try:
            attempt = verify.get(AssessmentAttempt, attempt_id)
            assert attempt is not None
            assert attempt.status == "submitted"
            assert attempt.correct_count == len(answers)
            answer_count = verify.scalar(
                select(func.count())
                .select_from(AssessmentAnswer)
                .where(AssessmentAnswer.attempt_id == attempt_id)
            )
            assert answer_count == len(answers)
        finally:
            verify.close()
    finally:
        reset_rate_limits()
        get_settings.cache_clear()
