"""Subphase 3G-I focused tests: startup, health/readiness, shutdown, and configuration."""

from __future__ import annotations

import asyncio
from collections.abc import Generator
import json
import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker

import app.main as main_module
import app.core.database as database_module
from app.core.ai_control import reset_ai_controls
from app.core.config import Settings, get_settings
from app.core.database import Base, get_db
from app.core.rate_limit import reset_rate_limits
from app.main import app
from app.models.career import CareerRole, Skill
from app.models.project import ProjectTemplate
from app.services.ai_provider import invoke_structured_ai
from tests.conftest import TestingSessionLocal, test_engine


def _restore_db_override(previous) -> None:
    if previous is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = previous


def _set_env(monkeypatch: pytest.MonkeyPatch, **values: str) -> None:
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()


# 1. Successful startup with database available (SQLite equivalent)
def test_startup_seeds_once_and_serves_first_authenticated_request(
    db_session: Session,
) -> None:
    get_settings.cache_clear()
    reset_rate_limits()
    try:
        with TestClient(app) as client:
            ready = client.get("/api/v1/health/ready")
            assert ready.status_code == 200
            assert ready.json()["database"] == "connected"
            reg = client.post(
                "/api/v1/auth/register",
                json={
                    "email": "3gi_startup@careeros.ai",
                    "password": "Password123!",
                    "full_name": "Startup Student",
                },
            )
            assert reg.status_code == 201
            login = client.post(
                "/api/v1/auth/login",
                json={"email": "3gi_startup@careeros.ai", "password": "Password123!"},
            )
            assert login.status_code == 200
            headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
            assert client.get("/api/v1/careers", headers=headers).status_code == 200
        assert len(db_session.scalars(select(CareerRole)).all()) == 6
        assert len(db_session.scalars(select(Skill)).all()) == 25
        assert len(db_session.scalars(select(ProjectTemplate)).all()) == 18
    finally:
        reset_rate_limits()
        get_settings.cache_clear()


# 2. Startup failure when required database dependency is unavailable
def test_startup_fails_cleanly_when_database_unavailable(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret_host = "postgresql+psycopg://admin:topsecret@db.internal:5432/prod"

    def broken_session_factory():
        raise RuntimeError(f"could not connect to {secret_host}")

    monkeypatch.setattr(main_module, "SessionLocal", broken_session_factory)
    with pytest.raises(RuntimeError) as exc_info:
        with TestClient(app):
            pass
    message = str(exc_info.value)
    assert message == "Application startup failed: required database dependency is unavailable."
    assert "topsecret" not in message
    assert "db.internal" not in message
    assert "postgresql" not in message


# 3. Optional AI provider missing without startup failure + fallback
def test_startup_without_ai_provider_succeeds_and_ai_falls_back(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    get_settings.cache_clear()
    try:
        with TestClient(app) as client:
            assert client.get("/health").status_code == 200
            assert client.get("/api/v1/health/ready").status_code == 200

        class _Sample(BaseModel):
            value: str

        def _no_network(*args, **kwargs):
            raise AssertionError("LLM HTTP client must not run when key is missing")

        monkeypatch.setattr("app.services.ai_provider.httpx.Client", _no_network)
        result, meta = invoke_structured_ai(
            system_prompt="Return JSON.",
            user_payload={"x": 1},
            response_schema=_Sample,
            fallback_factory=lambda: _Sample(value="deterministic"),
        )
        assert result.value == "deterministic"
        assert meta.provider == "none"
        assert meta.fallback_used is True
        assert meta.attempts == 0
    finally:
        get_settings.cache_clear()


# 4. Invalid production configuration
def test_invalid_production_configuration_is_rejected_safely() -> None:
    strong_secret = "V9pQ!2zR#7tLm4Xq8Wb3Nc6Yh1Kj5Ds0"
    valid_db = "postgresql+psycopg://app_user:strong_db_pass@db.example.com:5432/careeros"

    with pytest.raises(RuntimeError, match="DEBUG"):
        Settings(
            environment="production",
            debug=True,
            secret_key=strong_secret,
            cors_origins="https://app.example.com",
            github_redirect_uri="https://app.example.com/github/callback",
            database_url=valid_db,
        ).validate_production_readiness()

    with pytest.raises(RuntimeError, match="Wildcard CORS"):
        Settings(
            environment="production",
            debug=False,
            secret_key=strong_secret,
            cors_origins="*",
            database_url=valid_db,
        ).validate_production_readiness()

    with pytest.raises(RuntimeError, match="PostgreSQL"):
        Settings(
            environment="production",
            debug=False,
            secret_key=strong_secret,
            cors_origins="https://app.example.com",
            database_url="sqlite:///./prod.db",
        ).validate_production_readiness()

    with pytest.raises(RuntimeError, match="default development credentials"):
        Settings(
            environment="production",
            debug=False,
            secret_key=strong_secret,
            cors_origins="https://app.example.com",
            github_redirect_uri="https://app.example.com/github/callback",
            database_url="postgresql+psycopg://careeros:careeros@db.example.com:5432/careeros",
        ).validate_production_readiness()

    # Invalid database URL fails without echoing the configured value.
    bad_url = "postgresql+psycopg://leak-user:leak-pass@db.example.com:notaport/careeros"
    with pytest.raises(RuntimeError) as exc_info:
        Settings(database_url=bad_url).validate_startup_configuration()
    message = str(exc_info.value)
    assert "DATABASE_URL is invalid" in message
    assert "leak-user" not in message
    assert "leak-pass" not in message

    # Valid production configuration passes.
    Settings(
            environment="production",
            debug=False,
            secret_key=strong_secret,
            cors_origins="https://app.example.com",
            github_redirect_uri="https://app.example.com/github/callback",
            database_url=valid_db,
        ).validate_startup_configuration()


# 5. Weak production secret rejection
@pytest.mark.parametrize(
    "weak_secret",
    [
        "change-me-to-a-long-random-secret",
        "a" * 40,
        "passwordpasswordpasswordpassword",
        "short-secret",
        "strongsecretvalue1234567890secret",
    ],
)
def test_weak_production_secret_is_rejected(weak_secret: str) -> None:
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        Settings(
            environment="production",
            debug=False,
            secret_key=weak_secret,
            cors_origins="https://app.example.com",
            github_redirect_uri="https://app.example.com/github/callback",
            database_url="postgresql+psycopg://app_user:strong_db_pass@db.example.com:5432/careeros",
        ).validate_production_readiness()


# 6 & 7. Readiness unavailable and liveness during dependency outage
def test_readiness_unavailable_while_liveness_stays_ok(
    client: TestClient,
) -> None:
    class BrokenSession:
        def execute(self, *args, **kwargs):
            raise RuntimeError("password=hidden conninfo=postgresql://user:pw@db")

    def broken_db() -> Generator:
        yield BrokenSession()

    previous = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = broken_db
    try:
        for path in ("/health", "/api/v1/health"):
            live = client.get(path)
            assert live.status_code == 200
            assert live.json()["status"] == "ok"
        ready = client.get("/api/v1/health/ready")
        assert ready.status_code == 503
        body = ready.json()
        assert body["status"] == "degraded"
        assert body["database"] == "unavailable"
        serialized = json.dumps(body)
        for leaked in ("password", "postgresql", "RuntimeError", "Traceback"):
            assert leaked not in serialized
    finally:
        _restore_db_override(previous)


# 8. Bounded health-check timeout
def test_readiness_timeout_is_bounded(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class SlowSession:
        def execute(self, *args, **kwargs):
            time.sleep(0.8)
            return 1

    def slow_db() -> Generator:
        yield SlowSession()

    monkeypatch.setenv("HEALTH_CHECK_TIMEOUT_SECONDS", "0.05")
    get_settings.cache_clear()
    previous = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = slow_db
    try:
        started = time.perf_counter()
        res = client.get("/api/v1/health/ready")
        elapsed = time.perf_counter() - started
        assert res.status_code == 503
        assert res.json()["database"] == "unavailable"
        assert elapsed < 0.6
    finally:
        _restore_db_override(previous)
        get_settings.cache_clear()


# 9. Repeated and partial startup/shutdown safety
def test_repeated_startup_shutdown_and_partial_failure_recovery(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get_settings.cache_clear()
    # First startup succeeds.
    with TestClient(app) as first:
        assert first.get("/health").status_code == 200
    # Second startup succeeds and seeding stays idempotent.
    with TestClient(app) as second:
        assert second.get("/api/v1/health/ready").status_code == 200
    assert len(db_session.scalars(select(CareerRole)).all()) == 6
    assert len(db_session.scalars(select(Skill)).all()) == 25
    assert len(db_session.scalars(select(ProjectTemplate)).all()) == 18

    # Partial initialization failure does not leave a broken app.
    class FailingSession:
        closed = False

        def execute(self, *args, **kwargs):
            raise RuntimeError("transient failure")

        def rollback(self):
            return None

        def close(self):
            self.closed = True
            return None

    broken = FailingSession()
    original_factory = main_module.SessionLocal
    monkeypatch.setattr(main_module, "SessionLocal", lambda: broken)
    with pytest.raises(RuntimeError, match="required database dependency is unavailable"):
        with TestClient(app):
            pass
    assert broken.closed is True

    monkeypatch.setattr(main_module, "SessionLocal", original_factory)
    with TestClient(app) as recovered:
        assert recovered.get("/api/v1/health/ready").status_code == 200


# 10. Graceful shutdown and engine disposal
def test_shutdown_disposes_engine_and_is_safe_to_repeat(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_file = tmp_path / "startup_shutdown.db"
    file_engine = create_engine(f"sqlite:///{db_file.as_posix()}")
    Base.metadata.create_all(bind=file_engine)
    FileSession = sessionmaker(
        bind=file_engine, autocommit=False, autoflush=False, class_=Session
    )

    class ObservingEngine:
        def __init__(self, inner):
            self.inner = inner
            self.dispose_calls = 0
            self.dialect = inner.dialect
            self.url = inner.url

        def dispose(self):
            self.dispose_calls += 1
            self.inner.dispose()

    observer = ObservingEngine(file_engine)
    monkeypatch.setattr(database_module, "engine", observer)
    monkeypatch.setattr(main_module, "SessionLocal", FileSession)
    get_settings.cache_clear()
    try:
        with TestClient(app) as first:
            assert first.get("/health").status_code == 200
        assert observer.dispose_calls == 1
        assert file_engine.pool.checkedout() == 0

        with TestClient(app) as second:
            assert second.get("/health").status_code == 200
        assert observer.dispose_calls == 2

        # Direct helper is safe when called repeatedly or with no engine.
        asyncio.run(main_module._dispose_engine_safely())
        assert observer.dispose_calls == 3
    finally:
        file_engine.dispose()
        get_settings.cache_clear()


# 13. No migration or schema mutation triggered by application lifespan
def test_lifespan_does_not_run_migrations_or_schema_ddl(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import alembic.command as alembic_command

    def _forbidden(*args, **kwargs):
        raise AssertionError("Alembic must not run inside application lifespan")

    monkeypatch.setattr(alembic_command, "upgrade", _forbidden)
    monkeypatch.setattr(alembic_command, "downgrade", _forbidden)

    statements: list[str] = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement.strip().upper())

    event.listen(test_engine, "before_cursor_execute", capture)
    try:
        with TestClient(app) as client:
            assert client.get("/health").status_code == 200
    finally:
        event.remove(test_engine, "before_cursor_execute", capture)

    assert statements  # seeding ran
    for statement in statements:
        assert not statement.startswith(("CREATE ", "ALTER ", "DROP ", "TRUNCATE "))
        assert "ALEMBIC_VERSION" not in statement


# 14. Existing health compatibility and rate-limit exclusion
def test_health_endpoints_compatibility_and_rate_limit_exclusion(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_env(
        monkeypatch,
        RATE_LIMIT_DEFAULT_REQUESTS="1",
        RATE_LIMIT_UNAUTHENTICATED_REQUESTS="1",
        RATE_LIMIT_AUTH_REQUESTS="100",
    )
    reset_rate_limits()
    try:
        for _ in range(3):
            root = client.get("/health")
            api = client.get("/api/v1/health")
            ready = client.get("/api/v1/health/ready")
            assert root.status_code == 200
            assert root.json() == {
                "status": "ok",
                "service": "CareerOS AI",
                "environment": get_settings().environment,
            }
            assert api.status_code == 200
            assert api.json()["status"] == "ok"
            assert "environment" in api.json()
            assert ready.status_code == 200
            assert ready.json()["status"] == "ok"
            assert ready.json()["database"] == "connected"
    finally:
        reset_rate_limits()
        get_settings.cache_clear()
