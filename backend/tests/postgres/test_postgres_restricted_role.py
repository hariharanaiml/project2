"""Subphase 3G-N restricted PostgreSQL role verification for AI runtime schema."""

from __future__ import annotations

from collections.abc import Generator
from uuid import uuid4

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

import app.core.database as database_module
import app.main as main_module
from app.core.ai_control import ai_cache_get, ai_cache_set, cached_ai_json, distributed_rate_limit_check
from app.core.config import get_settings
from app.core.database import get_db
from app.core.rate_limit import enforce_ai_rate_limit, reset_rate_limits
from app.main import app
from tests.postgres.conftest import run_alembic, validate_test_database_url

pytestmark = pytest.mark.postgres


def _create_disposable_database(parsed_url):
    database_name = f"careeros_test_runtime_{uuid4().hex[:8]}"
    migration_url = parsed_url.set(database=database_name).render_as_string(
        hide_password=False
    )
    validate_test_database_url(migration_url)
    admin_engine = create_engine(
        parsed_url.set(database="postgres"), isolation_level="AUTOCOMMIT"
    )
    with admin_engine.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{database_name}"'))
    return admin_engine, database_name, migration_url


def _drop_disposable_database(admin_engine, database_name: str, role_name: str) -> None:
    try:
        with admin_engine.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{database_name}" WITH (FORCE)'))
            conn.execute(text(f'DROP ROLE IF EXISTS "{role_name}"'))
    finally:
        admin_engine.dispose()


def _grant_runtime_dml(conn, *, database_name: str, role_name: str) -> None:
    conn.execute(text(f'REVOKE CREATE ON SCHEMA public FROM PUBLIC'))
    conn.execute(
        text(f'GRANT CONNECT ON DATABASE "{database_name}" TO "{role_name}"')
    )
    conn.execute(text(f'GRANT USAGE ON SCHEMA public TO "{role_name}"'))
    conn.execute(
        text(
            f'GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public '
            f'TO "{role_name}"'
        )
    )
    conn.execute(
        text(
            f'GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO "{role_name}"'
        )
    )


def _role_has_create_privileges(conn, *, database_name: str, role_name: str) -> tuple[bool, bool]:
    schema_create = bool(
        conn.execute(
            text("SELECT has_schema_privilege(:role, 'public', 'CREATE')"),
            {"role": role_name},
        ).scalar_one()
    )
    database_create = bool(
        conn.execute(
            text("SELECT has_database_privilege(:role, :db, 'CREATE')"),
            {"role": role_name, "db": database_name},
        ).scalar_one()
    )
    return schema_create, database_create


def test_restricted_runtime_role_starts_uses_ai_storage_and_does_not_run_ddl(
    postgres_test_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    base_url = validate_test_database_url(postgres_test_url)
    admin_engine, database_name, migration_url = _create_disposable_database(
        make_url(base_url)
    )
    role_name = f"careeros_runtime_ro_{uuid4().hex[:12]}"
    role_password = f"RuntimePass{uuid4().hex}"
    migration_engine = None
    restricted_engine = None
    try:
        with admin_engine.connect() as conn:
            conn.execute(
                text(
                    f"CREATE ROLE \"{role_name}\" LOGIN PASSWORD '{role_password}' "
                    "NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT"
                )
            )

        # 1. Migration-capable role creates all schema, including AI runtime tables.
        run_alembic(migration_url, "upgrade", "head")
        migration_engine = create_engine(migration_url, pool_pre_ping=True)
        with migration_engine.begin() as conn:
            _grant_runtime_dml(
                conn, database_name=database_name, role_name=role_name
            )
            assert _role_has_create_privileges(
                conn, database_name=database_name, role_name=role_name
            ) == (False, False)
            tables = set(inspect(conn).get_table_names())
        assert "ai_runtime_cache" in tables
        assert "ai_runtime_rate_limits" in tables

        restricted_url = make_url(migration_url).set(
            username=role_name, password=role_password
        )
        restricted_engine = create_engine(restricted_url, pool_pre_ping=True)
        RestrictedSession = sessionmaker(
            bind=restricted_engine, autocommit=False, autoflush=False, class_=Session
        )

        monkeypatch.setattr(database_module, "engine", restricted_engine)
        monkeypatch.setattr(database_module, "SessionLocal", RestrictedSession)
        monkeypatch.setattr(main_module, "SessionLocal", RestrictedSession)

        def override_get_db() -> Generator[Session, None, None]:
            db = RestrictedSession()
            try:
                yield db
            finally:
                db.close()

        previous_override = app.dependency_overrides.get(get_db)
        app.dependency_overrides[get_db] = override_get_db

        statements: list[str] = []

        def capture(conn, cursor, statement, parameters, context, executemany):
            statements.append(statement.strip().upper())

        event.listen(restricted_engine, "before_cursor_execute", capture)
        reset_rate_limits()
        get_settings.cache_clear()
        settings = get_settings()
        old_cache_enabled = settings.ai_cache_enabled
        try:
            # 2-3. Application startup and readiness use only DML/DQL with the restricted role.
            with TestClient(app) as client:
                ready = client.get("/api/v1/health/ready")
                assert ready.status_code == 200, ready.text
                assert ready.json()["database"] == "connected"

                email = f"restricted-role-{uuid4().hex[:8]}@careeros.ai"
                reg = client.post(
                    "/api/v1/auth/register",
                    json={
                        "email": email,
                        "password": "Password123!",
                        "full_name": "Restricted Role Student",
                    },
                )
                assert reg.status_code == 201, reg.text
                login = client.post(
                    "/api/v1/auth/login",
                    json={"email": email, "password": "Password123!"},
                )
                assert login.status_code == 200, login.text
                headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

                # 5. General rate limiting writes to migrated AI runtime storage.
                careers = client.get("/api/v1/careers", headers=headers)
                assert careers.status_code == 200, careers.text
                with restricted_engine.connect() as conn:
                    rate_limit_rows = conn.execute(
                        text("SELECT count(*) FROM ai_runtime_rate_limits")
                    ).scalar_one()
                assert rate_limit_rows >= 1

            # 4, 5, 6. Shared AI cache, single-flight, and AI rate limit use migrated tables.
            settings.ai_cache_enabled = True
            session = RestrictedSession()
            try:
                user_id = str(uuid4())
                compute_calls = {"count": 0}

                def compute() -> dict:
                    compute_calls["count"] += 1
                    return {"value": f"cached-{compute_calls['count']}"}

                first, first_status = cached_ai_json(
                    db=session,
                    user_id=user_id,
                    namespace="restricted_role_cache",
                    cache_payload={"input": "same"},
                    compute=compute,
                    ttl_seconds=60,
                )
                second, second_status = cached_ai_json(
                    db=session,
                    user_id=user_id,
                    namespace="restricted_role_cache",
                    cache_payload={"input": "same"},
                    compute=compute,
                    ttl_seconds=60,
                )
                assert first == {"value": "cached-1"}
                assert second == {"value": "cached-1"}
                assert first_status == "computed"
                assert second_status == "cache_hit"
                assert compute_calls["count"] == 1

                # Direct cache write with user isolation remains available.
                ai_cache_set(
                    session,
                    namespace="restricted_role_cache",
                    user_id="isolated-user",
                    cache_key="isolated-key",
                    payload={"private": True},
                    ttl_seconds=60,
                )
                assert ai_cache_get(
                    session,
                    namespace="restricted_role_cache",
                    user_id="another-user",
                    cache_key="isolated-key",
                ) is None

                quota_scope = f"restricted_role_quota_{uuid4().hex}"
                enforce_ai_rate_limit(
                    quota_scope,
                    user_id=user_id,
                    db=session,
                    limit=1,
                    window_seconds=60,
                )
                with pytest.raises(HTTPException) as exc_info:
                    enforce_ai_rate_limit(
                        quota_scope,
                        user_id=user_id,
                        db=session,
                        limit=1,
                        window_seconds=60,
                    )
                assert exc_info.value.status_code == 429
                assert int(exc_info.value.headers["Retry-After"]) >= 1
            finally:
                session.close()

            with restricted_engine.connect() as conn:
                cache_rows = conn.execute(
                    text("SELECT count(*) FROM ai_runtime_cache")
                ).scalar_one()
                ai_quota_rows = conn.execute(
                    text(
                        "SELECT count(*) FROM ai_runtime_rate_limits "
                        "WHERE scope = :scope"
                    ),
                    {"scope": quota_scope},
                ).scalar_one()
            assert cache_rows >= 2
            assert ai_quota_rows == 1

            # 7. No request, startup, or AI path attempted schema DDL.
            assert statements
            for statement in statements:
                assert not statement.startswith(
                    ("CREATE ", "ALTER ", "DROP ", "TRUNCATE ", "GRANT ", "REVOKE ")
                )
        finally:
            settings.ai_cache_enabled = old_cache_enabled
            event.remove(restricted_engine, "before_cursor_execute", capture)
            if previous_override is None:
                app.dependency_overrides.pop(get_db, None)
            else:
                app.dependency_overrides[get_db] = previous_override
            reset_rate_limits()
            get_settings.cache_clear()

        # 8. Missing migration fails safely: no implicit table creation.
        run_alembic(migration_url, "downgrade", "20241224_0010")
        with migration_engine.connect() as conn:
            missing_tables = set(inspect(conn).get_table_names())
            assert "ai_runtime_cache" not in missing_tables
            assert "ai_runtime_rate_limits" not in missing_tables

        rate_limit_error_messages: list[str] = []

        def _capture_rate_limit_error(message, *args, **kwargs):
            rate_limit_error_messages.append(str(message) % args if args else str(message))

        monkeypatch.setattr(
            "app.core.rate_limit.logger.error", _capture_rate_limit_error
        )
        missing_session = RestrictedSession()
        statements_before_missing = len(statements)
        try:
            with pytest.raises(HTTPException) as missing_exc:
                enforce_ai_rate_limit(
                    "missing_migration_scope",
                    user_id=str(uuid4()),
                    db=missing_session,
                    limit=5,
                    window_seconds=60,
                )
            assert missing_exc.value.status_code == 503
            assert "temporarily unavailable" in missing_exc.value.detail

            # Cache bypasses storage safely instead of raising or creating tables.
            assert (
                ai_cache_get(
                    missing_session,
                    namespace="missing_migration_cache",
                    user_id="u1",
                    cache_key="k1",
                )
                is None
            )
            ai_cache_set(
                missing_session,
                namespace="missing_migration_cache",
                user_id="u1",
                cache_key="k1",
                payload={"should": "not-write"},
                ttl_seconds=60,
            )
        finally:
            missing_session.close()

        with migration_engine.connect() as conn:
            tables_after_failed_requests = set(inspect(conn).get_table_names())
        assert "ai_runtime_cache" not in tables_after_failed_requests
        assert "ai_runtime_rate_limits" not in tables_after_failed_requests
        assert all(
            not statement.startswith(("CREATE ", "ALTER ", "DROP ", "TRUNCATE "))
            for statement in statements[statements_before_missing:]
        )
        assert any(
            "verify Alembic migrations are applied" in message
            for message in rate_limit_error_messages
        )

        # Recovery: re-apply migration and DML grants; role still has no DDL privileges.
        run_alembic(migration_url, "upgrade", "head")
        with migration_engine.begin() as conn:
            _grant_runtime_dml(
                conn, database_name=database_name, role_name=role_name
            )
            assert _role_has_create_privileges(
                conn, database_name=database_name, role_name=role_name
            ) == (False, False)
        allowed, retry_after = distributed_rate_limit_check(
            restricted_engine,
            scope=f"recovered_{uuid4().hex}",
            subject_key="user-1",
            limit=5,
            window_seconds=60,
        )
        assert allowed is True
        assert retry_after == 0
    finally:
        if restricted_engine is not None:
            restricted_engine.dispose()
        if migration_engine is not None:
            migration_engine.dispose()
        _drop_disposable_database(admin_engine, database_name, role_name)
