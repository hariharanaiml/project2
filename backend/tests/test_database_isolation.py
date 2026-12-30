"""Regression tests verifying pytest database isolation across FastAPI lifespan and dependencies."""

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

import app.core.database as database_module
import app.main as main_module
from app.core.database import get_db
from app.main import app
from app.models.career import CareerRole, Skill
from app.models.project import ProjectTemplate
from app.models.user import User
from app.services.seeder import seed_phase2_data as real_seed_phase2_data
from tests.conftest import TestingSessionLocal, test_engine


def test_lifespan_session_factory_uses_isolated_sqlite_engine(
    monkeypatch: pytest.MonkeyPatch,
    db_session: Session,
) -> None:
    """Prove TestClient lifespan invokes TestingSessionLocal bound to test_engine, never PostgreSQL."""
    assert database_module.engine is test_engine
    assert database_module.SessionLocal is TestingSessionLocal
    assert main_module.SessionLocal is TestingSessionLocal

    observed_binds: list[object] = []

    def spy_session_factory() -> Session:
        session = TestingSessionLocal()
        observed_binds.append(session.get_bind())
        return session

    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    monkeypatch.setattr(main_module, "SessionLocal", spy_session_factory)
    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as local_client:
            res = local_client.get("/health")
            assert res.status_code == 200
            assert res.json()["status"] == "ok"
    finally:
        app.dependency_overrides.clear()

    assert len(observed_binds) == 1
    bind = observed_binds[0]
    assert bind is test_engine
    assert bind.dialect.name == "sqlite"
    assert str(bind.url) == "sqlite:///:memory:"

    # Confirm lifespan seeded catalog rows into the isolated SQLite test database
    assert len(db_session.scalars(select(CareerRole)).all()) == 6
    assert len(db_session.scalars(select(Skill)).all()) == 25
    assert len(db_session.scalars(select(ProjectTemplate)).all()) == 18


def test_lifespan_seed_phase2_data_cannot_target_postgresql(
    monkeypatch: pytest.MonkeyPatch,
    db_session: Session,
) -> None:
    """Prove seed_phase2_data receives an isolated SQLite session during lifespan startup."""
    seed_calls: list[tuple[object, str, str]] = []

    def checked_seed(db: Session) -> dict[str, int]:
        bind = db.get_bind()
        seed_calls.append((bind, bind.dialect.name, str(bind.url)))
        assert bind is test_engine
        assert bind.dialect.name == "sqlite"
        return real_seed_phase2_data(db)

    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    monkeypatch.setattr(main_module, "seed_phase2_data", checked_seed)
    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as local_client:
            assert local_client.get("/api/v1/health").status_code == 200
    finally:
        app.dependency_overrides.clear()

    assert seed_calls == [(test_engine, "sqlite", "sqlite:///:memory:")]


def test_client_dependency_override_reads_lifespan_seeded_sqlite_db(
    client: TestClient,
    db_session: Session,
) -> None:
    """Verify dependency-injected get_db and lifespan startup share the same isolated SQLite DB."""
    assert get_db in app.dependency_overrides

    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "lifespan_shared@careeros.ai",
            "password": "Password123!",
            "full_name": "Lifespan Isolation Student",
        },
    )
    assert reg.status_code == 201

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "lifespan_shared@careeros.ai", "password": "Password123!"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    # Even without the seeded_db fixture, lifespan populated the isolated SQLite DB
    careers = client.get("/api/v1/careers", headers=headers)
    assert careers.status_code == 200
    assert len(careers.json()) == 6

    # Confirm user exists only in test db_session
    assert db_session.scalar(select(User).where(User.email == "lifespan_shared@careeros.ai")) is not None


def test_database_isolation_between_tests_step_one(
    client: TestClient,
    db_session: Session,
) -> None:
    """Create state in test 1 and verify it persists within the same test."""
    res = client.post(
        "/api/v1/auth/register",
        json={
            "email": "isolation_probe@careeros.ai",
            "password": "Password123!",
            "full_name": "Isolation Probe",
        },
    )
    assert res.status_code == 201
    assert db_session.scalar(select(User).where(User.email == "isolation_probe@careeros.ai")) is not None


def test_database_isolation_between_tests_step_two(
    client: TestClient,
    db_session: Session,
) -> None:
    """Verify test 1 data was completely cleared and lifespan cleanly re-seeded fresh DB."""
    assert db_session.scalar(select(User).where(User.email == "isolation_probe@careeros.ai")) is None
    assert len(db_session.scalars(select(User)).all()) == 0
    assert len(db_session.scalars(select(CareerRole)).all()) == 6
