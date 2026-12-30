"""Subphase 3G-I PostgreSQL tests: startup, multi-worker seed safety, lifespan schema safety."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import threading
import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, inspect, select, text
from sqlalchemy.orm import Session, sessionmaker

import app.core.database as database_module
import app.main as main_module
from app.core.database import get_db
from app.core.rate_limit import reset_rate_limits
from app.main import app
from app.models.career import CareerRole, Skill
from app.models.project import ProjectTemplate
from app.services.seeder import seed_phase2_data

pytestmark = pytest.mark.postgres


def _restore_override(previous) -> None:
    if previous is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = previous


def test_postgres_startup_success_readiness_and_first_request(
    pg_engine,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reset_rate_limits()
    monkeypatch.setattr(database_module, "engine", pg_engine)
    monkeypatch.setattr(database_module, "SessionLocal", pg_session_factory)
    monkeypatch.setattr(main_module, "SessionLocal", pg_session_factory)

    def override_get_db():
        db = pg_session_factory()
        try:
            yield db
        finally:
            db.close()

    previous = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = override_get_db
    try:
        email = f"3gi-pg-{uuid4().hex}@careeros.ai"
        with TestClient(app) as client:
            ready = client.get("/api/v1/health/ready")
            assert ready.status_code == 200
            assert ready.json()["database"] == "connected"

            reg = client.post(
                "/api/v1/auth/register",
                json={"email": email, "password": "Password123!", "full_name": "PG Startup"},
            )
            assert reg.status_code == 201
            login = client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": "Password123!"},
            )
            assert login.status_code == 200
            headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
            careers = client.get("/api/v1/careers", headers=headers)
            assert careers.status_code == 200
            assert len(careers.json()) == 6
        # Shutdown disposed the pool cleanly; the engine remains usable afterwards.
        assert pg_engine.pool.checkedout() == 0
        with pg_engine.connect() as conn:
            assert conn.execute(text("SELECT 1")).scalar_one() == 1
    finally:
        _restore_override(previous)
        reset_rate_limits()


def test_postgres_multiple_workers_startup_seed_is_safe(pg_engine) -> None:
    worker_count = 3
    engines = [
        create_engine(pg_engine.url, pool_pre_ping=True, pool_size=2, max_overflow=2)
        for _ in range(worker_count)
    ]
    factories = [
        sessionmaker(bind=eng, autocommit=False, autoflush=False, class_=Session)
        for eng in engines
    ]
    barrier = threading.Barrier(worker_count)

    def worker(factory) -> None:
        barrier.wait(timeout=10)
        main_module._run_startup_seed(factory, seed_phase2_data)

    try:
        with ThreadPoolExecutor(max_workers=worker_count) as pool:
            futures = [pool.submit(worker, factory) for factory in factories]
            for future in futures:
                future.result(timeout=30)
    finally:
        for eng in engines:
            eng.dispose()

    session = factories[0]()
    try:
        assert len(session.scalars(select(CareerRole)).all()) == 6
        assert len(session.scalars(select(Skill)).all()) == 25
        assert len(session.scalars(select(ProjectTemplate)).all()) == 18
    finally:
        session.close()


def test_postgres_lifespan_does_not_run_migrations_or_schema_changes(
    pg_engine,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pg_engine.connect() as conn:
        revision_before = conn.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one()
        tables_before = set(inspect(conn).get_table_names())
        indexes_before = {
            row[0]
            for row in conn.execute(
                text("SELECT indexname FROM pg_indexes WHERE schemaname = 'public'")
            ).all()
        }

    statements: list[str] = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement.strip().upper())

    monkeypatch.setattr(database_module, "engine", pg_engine)
    monkeypatch.setattr(database_module, "SessionLocal", pg_session_factory)
    monkeypatch.setattr(main_module, "SessionLocal", pg_session_factory)

    event.listen(pg_engine, "before_cursor_execute", capture)
    try:
        with TestClient(app) as client:
            assert client.get("/health").status_code == 200
    finally:
        event.remove(pg_engine, "before_cursor_execute", capture)

    assert statements
    for statement in statements:
        assert not statement.startswith(("CREATE ", "ALTER ", "DROP ", "TRUNCATE "))
        assert "ALEMBIC_VERSION" not in statement

    with pg_engine.connect() as conn:
        revision_after = conn.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one()
        tables_after = set(inspect(conn).get_table_names())
        indexes_after = {
            row[0]
            for row in conn.execute(
                text("SELECT indexname FROM pg_indexes WHERE schemaname = 'public'")
            ).all()
        }
    assert revision_after == revision_before
    assert tables_after == tables_before
    assert indexes_after == indexes_before

    check_session = pg_session_factory()
    try:
        assert len(check_session.scalars(select(CareerRole)).all()) == 6
    finally:
        check_session.close()


def test_postgres_readiness_unavailable_is_safe_and_bounded(
    pg_engine,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bad_url = pg_engine.url.set(host="127.0.0.1", port=1)
    bad_engine = create_engine(
        bad_url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 1},
        pool_timeout=1,
    )
    BadSession = sessionmaker(bind=bad_engine, autocommit=False, autoflush=False, class_=Session)
    monkeypatch.setattr(database_module, "engine", pg_engine)
    monkeypatch.setattr(database_module, "SessionLocal", pg_session_factory)
    monkeypatch.setattr(main_module, "SessionLocal", pg_session_factory)

    def bad_db():
        session = BadSession()
        try:
            yield session
        finally:
            session.close()

    previous = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = bad_db
    try:
        with TestClient(app) as client:
            assert client.get("/health").status_code == 200
            started = time.perf_counter()
            ready = client.get("/api/v1/health/ready")
            elapsed = time.perf_counter() - started
            assert ready.status_code == 503
            body = ready.json()
            assert body["status"] == "degraded"
            assert body["database"] == "unavailable"
            assert elapsed < 5.0
    finally:
        _restore_override(previous)
        bad_engine.dispose()
        reset_rate_limits()
