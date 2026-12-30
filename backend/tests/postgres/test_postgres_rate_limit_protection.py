"""PostgreSQL tests for shared, atomic general rate limiting and cleanup (3G-H)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import threading
from uuid import uuid4

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import text

from app.core.ai_control import distributed_rate_limit_check
from app.core.config import get_settings
from app.core.rate_limit import enforce_rate_limit, reset_rate_limits
from app.main import app

pytestmark = pytest.mark.postgres


def test_general_rate_limit_is_atomic_across_independent_pg_sessions(
    pg_engine,
    pg_session_factory,
) -> None:
    reset_rate_limits()
    scope = f"pg_general_atomic_{uuid4().hex}"
    subject = f"user:{uuid4()}"
    barrier = threading.Barrier(5)

    def worker() -> str | int:
        session = pg_session_factory()
        try:
            barrier.wait(timeout=10)
            try:
                enforce_rate_limit(
                    scope,
                    subject_key=subject,
                    limit=2,
                    window_seconds=60,
                    db=session,
                )
                return "ok"
            except HTTPException as exc:
                return exc.status_code
            finally:
                session.rollback()
        finally:
            session.close()

    try:
        with ThreadPoolExecutor(max_workers=5) as pool:
            outcomes = [
                future.result(timeout=30)
                for future in [pool.submit(worker) for _ in range(5)]
            ]
    finally:
        reset_rate_limits()

    assert outcomes.count("ok") == 2
    assert outcomes.count(429) == 3
    with pg_engine.connect() as conn:
        count = conn.execute(
            text(
                "SELECT count(*) FROM ai_runtime_rate_limits "
                "WHERE scope = :scope AND subject_key = :subject"
            ),
            {"scope": scope, "subject": subject},
        ).scalar_one()
    assert count == 2


def test_general_and_unauthenticated_limits_are_shared_across_independent_clients(
    pg_client,
    pg_seeded_session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reset_rate_limits()
    monkeypatch.setenv("RATE_LIMIT_DEFAULT_REQUESTS", "1")
    monkeypatch.setenv("RATE_LIMIT_UNAUTHENTICATED_REQUESTS", "1")
    monkeypatch.setenv("RATE_LIMIT_AUTH_REQUESTS", "100")
    get_settings.cache_clear()
    try:
        email = f"pg3gh-shared-{uuid4().hex}@careeros.ai"
        reg = pg_client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": "Password123!", "full_name": "PG Shared User"},
        )
        assert reg.status_code == 201
        login = pg_client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "Password123!"},
        )
        assert login.status_code == 200
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        with TestClient(app) as second_client:
            first = pg_client.get("/api/v1/careers", headers=headers)
            second = second_client.get("/api/v1/careers", headers=headers)
            assert first.status_code == 200
            assert second.status_code == 429
            assert int(second.headers["Retry-After"]) >= 1

            # Unauthenticated IP bucket is also shared across application clients.
            unauth_first = second_client.get("/api/v1/skills")
            unauth_second = pg_client.get("/api/v1/skills")
            assert unauth_first.status_code == 401
            assert unauth_second.status_code == 429
    finally:
        reset_rate_limits()
        get_settings.cache_clear()


def test_expired_pg_rate_limit_rows_are_cleaned_up(
    pg_engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reset_rate_limits()
    monkeypatch.setenv("RATE_LIMIT_CLEANUP_INTERVAL_SECONDS", "0")
    monkeypatch.setenv("RATE_LIMIT_RETENTION_SECONDS", "60")
    get_settings.cache_clear()
    try:
        live_scope = f"pg_cleanup_live_{uuid4().hex}"
        live_subject = f"user:{uuid4()}"
        dormant_scope = f"pg_cleanup_dormant_{uuid4().hex}"
        dormant_subject = f"user:{uuid4()}"

        distributed_rate_limit_check(
            pg_engine,
            scope=live_scope,
            subject_key=live_subject,
            limit=5,
            window_seconds=60,
        )
        with pg_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO ai_runtime_rate_limits (scope, subject_key, created_at) "
                    "VALUES (:scope, :subject, now() - interval '2 hours')"
                ),
                {"scope": dormant_scope, "subject": dormant_subject},
            )

        # Reset cleanup throttle so the next check runs global expired-row cleanup.
        reset_rate_limits()
        distributed_rate_limit_check(
            pg_engine,
            scope=live_scope,
            subject_key=live_subject,
            limit=5,
            window_seconds=60,
        )

        with pg_engine.connect() as conn:
            old_count = conn.execute(
                text(
                    "SELECT count(*) FROM ai_runtime_rate_limits "
                    "WHERE scope = :scope AND subject_key = :subject"
                ),
                {"scope": dormant_scope, "subject": dormant_subject},
            ).scalar_one()
            live_count = conn.execute(
                text(
                    "SELECT count(*) FROM ai_runtime_rate_limits "
                    "WHERE scope = :scope AND subject_key = :subject"
                ),
                {"scope": live_scope, "subject": live_subject},
            ).scalar_one()
        assert old_count == 0
        assert live_count >= 1
    finally:
        reset_rate_limits()
        get_settings.cache_clear()
