"""PostgreSQL migration verification for 20241226_0012."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

from tests.postgres.conftest import run_alembic, validate_test_database_url

pytestmark = pytest.mark.postgres


def _create_disposable_database(parsed_url):
    database_name = f"careeros_test_jwt_{uuid4().hex[:8]}"
    migration_url = parsed_url.set(database=database_name).render_as_string(
        hide_password=False
    )
    validate_test_database_url(migration_url)
    admin_engine = create_engine(parsed_url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin_engine.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{database_name}"'))
    return admin_engine, database_name, migration_url


def _drop_disposable_database(admin_engine, database_name: str) -> None:
    try:
        with admin_engine.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{database_name}" WITH (FORCE)'))
    finally:
        admin_engine.dispose()


def test_migration_0012_parent_and_revocation_table_round_trip(postgres_test_url: str) -> None:
    backend_dir = Path(__file__).resolve().parents[2]
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    script = ScriptDirectory.from_config(cfg)
    revision = script.get_revision("20241226_0012")
    assert revision is not None
    assert revision.down_revision == "20241225_0011"

    base_url = validate_test_database_url(postgres_test_url)
    admin_engine, database_name, migration_url = _create_disposable_database(
        make_url(base_url)
    )
    test_engine = None
    try:
        run_alembic(migration_url, "upgrade", "20241225_0011")
        test_engine = create_engine(migration_url, pool_pre_ping=True)
        with test_engine.connect() as conn:
            assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "20241225_0011"
        assert "revoked_access_tokens" not in set(inspect(test_engine).get_table_names())
        test_engine.dispose()
        test_engine = None

        run_alembic(migration_url, "upgrade", "head")
        test_engine = create_engine(migration_url, pool_pre_ping=True)
        with test_engine.connect() as conn:
            assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "20241226_0012"
        inspector = inspect(test_engine)
        assert "revoked_access_tokens" in set(inspector.get_table_names())
        columns = {column["name"] for column in inspector.get_columns("revoked_access_tokens")}
        assert {"jti", "user_id", "expires_at", "created_at"}.issubset(columns)
        indexes = {index["name"] for index in inspector.get_indexes("revoked_access_tokens")}
        assert "ix_revoked_access_tokens_user_id" in indexes
        assert "ix_revoked_access_tokens_expires_at" in indexes
        test_engine.dispose()
        test_engine = None

        run_alembic(migration_url, "downgrade", "20241225_0011")
        test_engine = create_engine(migration_url, pool_pre_ping=True)
        with test_engine.connect() as conn:
            assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "20241225_0011"
        assert "revoked_access_tokens" not in set(inspect(test_engine).get_table_names())
        test_engine.dispose()
        test_engine = None

        run_alembic(migration_url, "upgrade", "head")
        test_engine = create_engine(migration_url, pool_pre_ping=True)
        with test_engine.connect() as conn:
            assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "20241226_0012"
        assert "revoked_access_tokens" in set(inspect(test_engine).get_table_names())
    finally:
        if test_engine is not None:
            test_engine.dispose()
        _drop_disposable_database(admin_engine, database_name)
