"""Fixtures and safety guards for isolated PostgreSQL integration tests."""

from __future__ import annotations

import os
from collections.abc import Generator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session, sessionmaker

import app.core.database as database_module
import app.main as main_module
from app.core.config import get_settings
from app.core.database import get_db
from app.core.rate_limit import reset_rate_limits
from app.main import app
from app.services.seeder import seed_phase2_data

ALLOWED_TEST_DATABASE = "careeros_test"
ALLOWED_TEST_PREFIX = f"{ALLOWED_TEST_DATABASE}_"


def validate_test_database_url(url: str) -> str:
    """Refuse any URL that is not an explicitly named test database."""
    parsed = make_url(url)
    if not parsed.drivername.startswith("postgresql"):
        raise RuntimeError("TEST_DATABASE_URL must use PostgreSQL.")

    database = parsed.database or ""
    if database == "careeros" or not (
        database == ALLOWED_TEST_DATABASE or database.startswith(ALLOWED_TEST_PREFIX)
    ):
        raise RuntimeError(
            f"Refusing to use database '{database}'. "
            f"Test database must be '{ALLOWED_TEST_DATABASE}' or start with '{ALLOWED_TEST_PREFIX}'."
        )

    app_url = make_url(get_settings().database_url)
    app_database = app_url.database or ""
    if str(parsed) == str(app_url) and not (
        app_database == ALLOWED_TEST_DATABASE or app_database.startswith(ALLOWED_TEST_PREFIX)
    ):
        raise RuntimeError("TEST_DATABASE_URL must not match the development DATABASE_URL.")

    return url


def run_alembic(url: str, action: str, revision: str = "head") -> None:
    """Run Alembic against an explicit test database URL."""
    backend_dir = Path(__file__).resolve().parents[2]
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))

    old_database_url = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = url
    get_settings.cache_clear()
    try:
        if action == "upgrade":
            command.upgrade(cfg, revision)
        elif action == "downgrade":
            command.downgrade(cfg, revision)
        elif action == "stamp":
            command.stamp(cfg, revision)
        else:
            raise ValueError(f"Unsupported Alembic action: {action}")
    finally:
        if old_database_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = old_database_url
        get_settings.cache_clear()


def _truncate_application_tables(engine: Engine) -> None:
    with engine.begin() as conn:
        table_names = [
            name for name in inspect(conn).get_table_names() if name != "alembic_version"
        ]
        if not table_names:
            return
        preparer = conn.dialect.identifier_preparer
        quoted = ", ".join(preparer.quote(name) for name in table_names)
        conn.execute(text(f"TRUNCATE TABLE {quoted} RESTART IDENTITY CASCADE"))


@pytest.fixture(scope="session")
def postgres_test_url() -> str:
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set; skipping PostgreSQL integration tests.")
    return validate_test_database_url(url)


@pytest.fixture(scope="session")
def pg_engine(postgres_test_url: str) -> Generator[Engine, None, None]:
    engine = create_engine(
        postgres_test_url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
    )
    try:
        with engine.connect() as conn:
            current_database = conn.execute(text("SELECT current_database()")).scalar_one()
        expected_database = make_url(postgres_test_url).database
        if current_database != expected_database:
            raise RuntimeError(
                f"Connected to '{current_database}', expected '{expected_database}'."
            )
        run_alembic(postgres_test_url, "upgrade", "head")
        yield engine
    finally:
        engine.dispose()


@pytest.fixture(scope="session")
def pg_session_factory(pg_engine: Engine) -> sessionmaker:
    return sessionmaker(
        bind=pg_engine,
        autocommit=False,
        autoflush=False,
        class_=Session,
    )


@pytest.fixture(autouse=True)
def _clean_postgres_database(pg_engine: Engine) -> Generator[None, None, None]:
    reset_rate_limits()
    _truncate_application_tables(pg_engine)
    yield
    _truncate_application_tables(pg_engine)
    reset_rate_limits()


@pytest.fixture()
def pg_session(pg_session_factory: sessionmaker) -> Generator[Session, None, None]:
    session = pg_session_factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def pg_seeded_session(pg_session: Session) -> Session:
    seed_phase2_data(pg_session)
    return pg_session


@pytest.fixture()
def pg_client(
    pg_engine: Engine,
    pg_session_factory: sessionmaker,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[TestClient, None, None]:
    reset_rate_limits()
    monkeypatch.setattr(database_module, "engine", pg_engine)
    monkeypatch.setattr(database_module, "SessionLocal", pg_session_factory)
    monkeypatch.setattr(main_module, "SessionLocal", pg_session_factory)

    def override_get_db() -> Generator[Session, None, None]:
        db = pg_session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
        reset_rate_limits()
