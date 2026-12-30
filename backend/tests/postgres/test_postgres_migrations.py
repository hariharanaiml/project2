"""Live Alembic migration verification on a disposable PostgreSQL database."""

from uuid import uuid4

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

from tests.postgres.conftest import run_alembic, validate_test_database_url

pytestmark = pytest.mark.postgres


def _create_disposable_database(parsed_url):
    database_name = f"careeros_test_migrations_{uuid4().hex[:8]}"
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


def test_alembic_upgrade_and_downgrade_on_disposable_postgres(postgres_test_url: str) -> None:
    base_url = validate_test_database_url(postgres_test_url)
    admin_engine, database_name, migration_url = _create_disposable_database(
        make_url(base_url)
    )
    test_engine = None
    try:
        run_alembic(migration_url, "upgrade", "head")

        test_engine = create_engine(migration_url, pool_pre_ping=True)
        with test_engine.connect() as conn:
            version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert version == "20241226_0012"

        inspector = inspect(test_engine)
        tables = set(inspector.get_table_names())
        assert {
            "users",
            "roadmaps",
            "roadmap_adaptation_logs",
            "student_projects",
            "project_evidence_submissions",
            "mock_interview_sessions",
            "career_portfolios",
            "portfolio_share_links",
        }.issubset(tables)

        with test_engine.connect() as conn:
            indexdef = conn.execute(
                text(
                    "SELECT indexdef FROM pg_indexes WHERE tablename = "
                    "'project_evidence_submissions' AND indexname = :name"
                ),
                {"name": "uq_project_evidence_completion_active"},
            ).scalar_one_or_none()
        assert indexdef is not None
        assert indexdef.startswith("CREATE UNIQUE INDEX")
        assert "WHERE" in indexdef
        assert "'completion'" in indexdef
        assert "'verified'" in indexdef
        assert "'pending'" in indexdef

        with test_engine.connect() as conn:
            roadmap_indexdef = conn.execute(
                text(
                    "SELECT indexdef FROM pg_indexes WHERE tablename = 'roadmaps' "
                    "AND indexname = :name"
                ),
                {"name": "uq_roadmaps_one_active_per_role"},
            ).scalar_one_or_none()
        assert roadmap_indexdef is not None
        assert roadmap_indexdef.startswith("CREATE UNIQUE INDEX")
        assert "user_id, career_role_id" in roadmap_indexdef
        assert "WHERE" in roadmap_indexdef
        assert "'active'" in roadmap_indexdef

        roadmap_unique = {
            constraint["name"] for constraint in inspector.get_unique_constraints("roadmaps")
        }
        assert "uq_roadmaps_user_idempotency" in roadmap_unique

        evidence_unique = {
            constraint["name"]
            for constraint in inspector.get_unique_constraints("skill_evidence_records")
        }
        assert "uq_skill_evidence_user_skill_idem" in evidence_unique
        assert "uq_skill_evidence_promoted_record" in evidence_unique
        evidence_columns = {
            column["name"] for column in inspector.get_columns("skill_evidence_records")
        }
        assert "evidence_idempotency_key" in evidence_columns
        assert "promoted_to_record_id" in evidence_columns
        evidence_column_info = {
            column["name"]: column
            for column in inspector.get_columns("skill_evidence_records")
        }
        assert evidence_column_info["evidence_reference"]["nullable"] is True
        evidence_foreign_keys = inspector.get_foreign_keys("skill_evidence_records")
        assert any(
            fk["constrained_columns"] == ["promoted_to_record_id"]
            and fk["referred_table"] == "skill_evidence_records"
            and fk["referred_columns"] == ["id"]
            and (fk["options"].get("ondelete") or "").upper() == "SET NULL"
            for fk in evidence_foreign_keys
        )

        adapt_columns = {
            column["name"] for column in inspector.get_columns("roadmap_adaptation_logs")
        }
        assert "idempotency_key" in adapt_columns

        test_engine.dispose()
        test_engine = None

        run_alembic(migration_url, "downgrade", "20241219_0008")
        test_engine = create_engine(migration_url, pool_pre_ping=True)
        with test_engine.connect() as conn:
            version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert version == "20241219_0008"
            index_count = conn.execute(
                text(
                    "SELECT count(*) FROM pg_indexes WHERE tablename = 'roadmaps' "
                    "AND indexname = :name"
                ),
                {"name": "uq_roadmaps_one_active_per_role"},
            ).scalar_one()
        assert index_count == 0
        test_engine.dispose()
        test_engine = None

        run_alembic(migration_url, "upgrade", "head")
        test_engine = create_engine(migration_url, pool_pre_ping=True)
        with test_engine.connect() as conn:
            reupgraded_index = conn.execute(
                text(
                    "SELECT indexdef FROM pg_indexes WHERE tablename = 'roadmaps' "
                    "AND indexname = :name"
                ),
                {"name": "uq_roadmaps_one_active_per_role"},
            ).scalar_one_or_none()
        assert reupgraded_index is not None
        test_engine.dispose()
        test_engine = None

        run_alembic(migration_url, "downgrade", "20241206_0006")
        test_engine = create_engine(migration_url, pool_pre_ping=True)
        tables_after_downgrade = set(inspect(test_engine).get_table_names())
        assert "career_portfolios" not in tables_after_downgrade
        assert "mock_interview_sessions" not in tables_after_downgrade
        with test_engine.connect() as conn:
            index_count = conn.execute(
                text(
                    "SELECT count(*) FROM pg_indexes WHERE tablename = "
                    "'project_evidence_submissions' AND indexname = :name"
                ),
                {"name": "uq_project_evidence_completion_active"},
            ).scalar_one()
        assert index_count == 0
        test_engine.dispose()
        test_engine = None

        run_alembic(migration_url, "upgrade", "head")
        test_engine = create_engine(migration_url, pool_pre_ping=True)
        tables_after_reupgrade = set(inspect(test_engine).get_table_names())
        assert "career_portfolios" in tables_after_reupgrade
        assert "mock_interview_sessions" in tables_after_reupgrade
        with test_engine.connect() as conn:
            indexdef_after_reupgrade = conn.execute(
                text(
                    "SELECT indexdef FROM pg_indexes WHERE tablename = "
                    "'project_evidence_submissions' AND indexname = :name"
                ),
                {"name": "uq_project_evidence_completion_active"},
            ).scalar_one_or_none()
        assert indexdef_after_reupgrade is not None
    finally:
        if test_engine is not None:
            test_engine.dispose()
        _drop_disposable_database(admin_engine, database_name)


def test_migration_0009_fails_safely_when_duplicate_active_roadmaps_exist(
    postgres_test_url: str,
) -> None:
    base_url = validate_test_database_url(postgres_test_url)
    admin_engine, database_name, migration_url = _create_disposable_database(
        make_url(base_url)
    )
    test_engine = None
    try:
        run_alembic(migration_url, "upgrade", "20241219_0008")
        test_engine = create_engine(migration_url, pool_pre_ping=True)

        user_id = str(uuid4())
        role_id = str(uuid4())
        with test_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO users (id, email, hashed_password, full_name) "
                    "VALUES (CAST(:id AS uuid), :email, 'hash', 'Migration Test User')"
                ),
                {"id": user_id, "email": f"migration-{user_id[:8]}@careeros.ai"},
            )
            conn.execute(
                text(
                    "INSERT INTO career_roles (id, slug, title, category, description) "
                    "VALUES (CAST(:id AS uuid), :slug, :title, 'Engineering', 'Test role')"
                ),
                {"id": role_id, "slug": f"role-{role_id[:8]}", "title": f"Role {role_id[:8]}"},
            )
            for _ in range(2):
                conn.execute(
                    text(
                        "INSERT INTO roadmaps (id, user_id, career_role_id, title, "
                        "description, duration_weeks, weekly_learning_hours, status, "
                        "generation_method, generation_version) "
                        "VALUES (CAST(:id AS uuid), CAST(:user_id AS uuid), "
                        "CAST(:role_id AS uuid), 'Duplicate', 'Duplicate', 12, 10, "
                        "'active', 'deterministic', 1)"
                    ),
                    {
                        "id": str(uuid4()),
                        "user_id": user_id,
                        "role_id": role_id,
                    },
                )

        with pytest.raises(RuntimeError, match="more than one active roadmap"):
            run_alembic(migration_url, "upgrade", "head")

        with test_engine.connect() as conn:
            version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            index_count = conn.execute(
                text(
                    "SELECT count(*) FROM pg_indexes WHERE tablename = 'roadmaps' "
                    "AND indexname = :name"
                ),
                {"name": "uq_roadmaps_one_active_per_role"},
            ).scalar_one()
            active_count = conn.execute(
                text("SELECT count(*) FROM roadmaps WHERE status = 'active'")
            ).scalar_one()
        assert version == "20241219_0008"
        assert index_count == 0
        assert active_count == 2
    finally:
        if test_engine is not None:
            test_engine.dispose()
        _drop_disposable_database(admin_engine, database_name)


def _insert_migration_evidence_owner(conn, *, suffix: str) -> tuple[str, str]:
    user_id = str(uuid4())
    skill_id = str(uuid4())
    conn.execute(
        text(
            "INSERT INTO users (id, email, hashed_password, full_name) "
            "VALUES (CAST(:id AS uuid), :email, 'hash', 'Evidence Migration User')"
        ),
        {"id": user_id, "email": f"evidence-{suffix}-{user_id[:8]}@careeros.ai"},
    )
    conn.execute(
        text(
            "INSERT INTO skills (id, slug, name, category, description) "
            "VALUES (CAST(:id AS uuid), :slug, :name, 'Engineering', 'Test skill')"
        ),
        {
            "id": skill_id,
            "slug": f"skill-{suffix}-{skill_id[:8]}",
            "name": f"Skill {suffix} {skill_id[:8]}",
        },
    )
    return user_id, skill_id


def _insert_legacy_evidence(
    conn,
    *,
    user_id: str,
    skill_id: str,
    reference: str,
) -> str:
    record_id = str(uuid4())
    conn.execute(
        text(
            "INSERT INTO skill_evidence_records (id, user_id, skill_id, evidence_source, "
            "verification_status, proficiency_level, confidence, evidence_reference) "
            "VALUES (CAST(:id AS uuid), CAST(:user_id AS uuid), CAST(:skill_id AS uuid), "
            "'self_reported', 'self_reported', 1.5, 0.35, :reference)"
        ),
        {"id": record_id, "user_id": user_id, "skill_id": skill_id, "reference": reference},
    )
    return record_id


def test_migration_0010_preserves_existing_evidence_and_enforces_idempotency(
    postgres_test_url: str,
) -> None:
    base_url = validate_test_database_url(postgres_test_url)
    admin_engine, database_name, migration_url = _create_disposable_database(make_url(base_url))
    test_engine = None
    try:
        run_alembic(migration_url, "upgrade", "20241220_0009")
        test_engine = create_engine(migration_url, pool_pre_ping=True)
        with test_engine.begin() as conn:
            user_id, skill_id = _insert_migration_evidence_owner(conn, suffix="preserve")
            first_id = _insert_legacy_evidence(
                conn, user_id=user_id, skill_id=skill_id, reference="legacy:first"
            )
            second_id = _insert_legacy_evidence(
                conn, user_id=user_id, skill_id=skill_id, reference="legacy:second"
            )
        test_engine.dispose()
        test_engine = None

        run_alembic(migration_url, "upgrade", "head")
        test_engine = create_engine(migration_url, pool_pre_ping=True)
        with test_engine.connect() as conn:
            version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert version == "20241226_0012"
            rows = conn.execute(
                text(
                    "SELECT id::text, evidence_reference, evidence_idempotency_key, "
                    "promoted_to_record_id::text FROM skill_evidence_records "
                    "WHERE user_id = CAST(:user_id AS uuid) ORDER BY evidence_reference"
                ),
                {"user_id": user_id},
            ).all()
            assert len(rows) == 2
            assert {row[0] for row in rows} == {first_id, second_id}
            assert all(row[1].startswith("legacy:") for row in rows)
            assert all(row[2] is not None and len(row[2]) == 64 for row in rows)
            assert all(row[3] is None for row in rows)
            idempotency_keys = {row[0]: row[2] for row in rows}

        # Direct duplicate insert with the same canonical key is rejected by PostgreSQL.
        from sqlalchemy.exc import IntegrityError

        with pytest.raises(IntegrityError):
            with test_engine.begin() as conn:
                conn.execute(
                    text(
                        "INSERT INTO skill_evidence_records (id, user_id, skill_id, "
                        "evidence_source, verification_status, proficiency_level, confidence, "
                        "evidence_reference, evidence_idempotency_key) "
                        "VALUES (CAST(:id AS uuid), CAST(:user_id AS uuid), "
                        "CAST(:skill_id AS uuid), 'self_reported', 'self_reported', "
                        "1.5, 0.35, 'legacy:first', :key)"
                    ),
                    {
                        "id": str(uuid4()),
                        "user_id": user_id,
                        "skill_id": skill_id,
                        "key": idempotency_keys[first_id],
                    },
                )
        test_engine.dispose()
        test_engine = None

        run_alembic(migration_url, "downgrade", "20241220_0009")
        test_engine = create_engine(migration_url, pool_pre_ping=True)
        with test_engine.connect() as conn:
            version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            column_names = {
                row[0]
                for row in conn.execute(
                    text(
                        "SELECT column_name FROM information_schema.columns "
                        "WHERE table_name = 'skill_evidence_records'"
                    )
                ).all()
            }
            count = conn.execute(
                text("SELECT count(*) FROM skill_evidence_records")
            ).scalar_one()
        assert version == "20241220_0009"
        assert "evidence_idempotency_key" not in column_names
        assert "promoted_to_record_id" not in column_names
        assert count == 2
        test_engine.dispose()
        test_engine = None

        run_alembic(migration_url, "upgrade", "head")
        test_engine = create_engine(migration_url, pool_pre_ping=True)
        with test_engine.connect() as conn:
            version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            count = conn.execute(
                text("SELECT count(*) FROM skill_evidence_records")
            ).scalar_one()
        assert version == "20241226_0012"
        assert count == 2
    finally:
        if test_engine is not None:
            test_engine.dispose()
        _drop_disposable_database(admin_engine, database_name)


def test_migration_0010_fails_safely_when_duplicate_evidence_exist(
    postgres_test_url: str,
) -> None:
    base_url = validate_test_database_url(postgres_test_url)
    admin_engine, database_name, migration_url = _create_disposable_database(make_url(base_url))
    test_engine = None
    try:
        run_alembic(migration_url, "upgrade", "20241220_0009")
        test_engine = create_engine(migration_url, pool_pre_ping=True)
        with test_engine.begin() as conn:
            user_id, skill_id = _insert_migration_evidence_owner(conn, suffix="dup")
            first_id = _insert_legacy_evidence(
                conn, user_id=user_id, skill_id=skill_id, reference="legacy:duplicate"
            )
            second_id = _insert_legacy_evidence(
                conn, user_id=user_id, skill_id=skill_id, reference="legacy:duplicate"
            )

        with pytest.raises(RuntimeError, match="duplicate skill evidence group"):
            run_alembic(migration_url, "upgrade", "head")

        with test_engine.connect() as conn:
            version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            rows = conn.execute(
                text(
                    "SELECT id::text, evidence_reference FROM skill_evidence_records "
                    "WHERE user_id = CAST(:user_id AS uuid)"
                ),
                {"user_id": user_id},
            ).all()
            column_names = {
                row[0]
                for row in conn.execute(
                    text(
                        "SELECT column_name FROM information_schema.columns "
                        "WHERE table_name = 'skill_evidence_records'"
                    )
                ).all()
            }
        assert version == "20241220_0009"
        assert {row[0] for row in rows} == {first_id, second_id}
        assert {row[1] for row in rows} == {"legacy:duplicate"}
        assert "evidence_idempotency_key" not in column_names
    finally:
        if test_engine is not None:
            test_engine.dispose()
        _drop_disposable_database(admin_engine, database_name)


def test_migration_0011_preserves_existing_ai_runtime_data_and_round_trips(
    postgres_test_url: str,
) -> None:
    base_url = validate_test_database_url(postgres_test_url)
    admin_engine, database_name, migration_url = _create_disposable_database(make_url(base_url))
    test_engine = None
    try:
        run_alembic(migration_url, "upgrade", "20241224_0010")
        test_engine = create_engine(migration_url, pool_pre_ping=True)
        # Emulate tables created by the old on-demand PostgreSQL DDL, including one
        # pre-existing cache row and a missing cache index.
        with test_engine.begin() as conn:
            conn.execute(
                text(
                    "CREATE TABLE ai_runtime_cache ("
                    "cache_key VARCHAR(64) PRIMARY KEY, "
                    "user_id VARCHAR(64) NOT NULL, "
                    "namespace VARCHAR(80) NOT NULL, "
                    "payload TEXT NOT NULL, "
                    "expires_at TIMESTAMPTZ NOT NULL, "
                    "created_at TIMESTAMPTZ NOT NULL DEFAULT now())"
                )
            )
            conn.execute(
                text(
                    "CREATE TABLE ai_runtime_rate_limits ("
                    "id BIGSERIAL PRIMARY KEY, "
                    "scope VARCHAR(80) NOT NULL, "
                    "subject_key VARCHAR(200) NOT NULL, "
                    "created_at TIMESTAMPTZ NOT NULL DEFAULT now())"
                )
            )
            conn.execute(
                text(
                    "CREATE INDEX ix_ai_runtime_rate_limits_lookup "
                    "ON ai_runtime_rate_limits (scope, subject_key, created_at)"
                )
            )
            conn.execute(
                text(
                    "CREATE INDEX ix_ai_runtime_rate_limits_created_at "
                    "ON ai_runtime_rate_limits (created_at)"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO ai_runtime_cache "
                    "(cache_key, user_id, namespace, payload, expires_at) "
                    "VALUES ('existing-cache', 'user-1', 'ns', '{\"kept\": true}', now())"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO ai_runtime_rate_limits (scope, subject_key) "
                    "VALUES ('existing-scope', 'existing-subject')"
                )
            )
        test_engine.dispose()
        test_engine = None

        run_alembic(migration_url, "upgrade", "head")
        test_engine = create_engine(migration_url, pool_pre_ping=True)
        with test_engine.connect() as conn:
            version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            payload = conn.execute(
                text("SELECT payload FROM ai_runtime_cache WHERE cache_key = 'existing-cache'")
            ).scalar_one()
            rate_rows = conn.execute(
                text(
                    "SELECT id, scope, subject_key FROM ai_runtime_rate_limits "
                    "WHERE scope = 'existing-scope'"
                )
            ).all()
            runtime_indexes = {
                row[0]
                for row in conn.execute(
                    text(
                        "SELECT indexname FROM pg_indexes WHERE schemaname = 'public' "
                        "AND tablename LIKE 'ai_runtime%' "
                        "AND indexname LIKE 'ix_ai_runtime%'"
                    )
                ).all()
            }
            first_rate_id = rate_rows[0][0]
        assert version == "20241226_0012"
        assert payload == '{"kept": true}'
        assert len(rate_rows) == 1
        assert rate_rows[0][1:] == ("existing-scope", "existing-subject")
        assert runtime_indexes == {
            "ix_ai_runtime_cache_expires_at",
            "ix_ai_runtime_rate_limits_lookup",
            "ix_ai_runtime_rate_limits_created_at",
        }
        with test_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO ai_runtime_rate_limits (scope, subject_key) "
                    "VALUES ('second-scope', 'second-subject')"
                )
            )
        with test_engine.connect() as conn:
            second_rate_id = conn.execute(
                text(
                    "SELECT id FROM ai_runtime_rate_limits "
                    "WHERE scope = 'second-scope'"
                )
            ).scalar_one()
        assert second_rate_id > first_rate_id
        test_engine.dispose()
        test_engine = None

        run_alembic(migration_url, "downgrade", "20241224_0010")
        test_engine = create_engine(migration_url, pool_pre_ping=True)
        tables_down = set(inspect(test_engine).get_table_names())
        with test_engine.connect() as conn:
            version_down = conn.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one()
        assert "ai_runtime_cache" not in tables_down
        assert "ai_runtime_rate_limits" not in tables_down
        assert version_down == "20241224_0010"
        test_engine.dispose()
        test_engine = None

        run_alembic(migration_url, "upgrade", "head")
        test_engine = create_engine(migration_url, pool_pre_ping=True)
        tables_reup = set(inspect(test_engine).get_table_names())
        with test_engine.connect() as conn:
            cache_count = conn.execute(
                text("SELECT count(*) FROM ai_runtime_cache")
            ).scalar_one()
            rate_count = conn.execute(
                text("SELECT count(*) FROM ai_runtime_rate_limits")
            ).scalar_one()
            reup_indexes = {
                row[0]
                for row in conn.execute(
                    text(
                        "SELECT indexname FROM pg_indexes WHERE schemaname = 'public' "
                        "AND tablename LIKE 'ai_runtime%' "
                        "AND indexname LIKE 'ix_ai_runtime%'"
                    )
                ).all()
            }
        assert "ai_runtime_cache" in tables_reup
        assert "ai_runtime_rate_limits" in tables_reup
        assert cache_count == 0
        assert rate_count == 0
        assert reup_indexes == runtime_indexes
    finally:
        if test_engine is not None:
            test_engine.dispose()
        _drop_disposable_database(admin_engine, database_name)


def test_migration_0011_fails_safely_on_existing_runtime_schema_drift(
    postgres_test_url: str,
) -> None:
    base_url = validate_test_database_url(postgres_test_url)
    admin_engine, database_name, migration_url = _create_disposable_database(make_url(base_url))
    test_engine = None
    try:
        run_alembic(migration_url, "upgrade", "20241224_0010")
        test_engine = create_engine(migration_url, pool_pre_ping=True)
        with test_engine.begin() as conn:
            conn.execute(
                text(
                    "CREATE TABLE ai_runtime_cache ("
                    "cache_key VARCHAR(64) PRIMARY KEY, "
                    "user_id VARCHAR(64) NOT NULL)"
                )
            )
            conn.execute(
                text("INSERT INTO ai_runtime_cache (cache_key, user_id) VALUES ('drift', 'u1')")
            )

        with pytest.raises(RuntimeError, match="unexpected columns"):
            run_alembic(migration_url, "upgrade", "head")

        with test_engine.connect() as conn:
            version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            tables = set(inspect(test_engine).get_table_names())
            columns = {
                column["name"]
                for column in inspect(test_engine).get_columns("ai_runtime_cache")
            }
            rows = conn.execute(
                text("SELECT cache_key, user_id FROM ai_runtime_cache")
            ).all()
        assert version == "20241224_0010"
        assert "ai_runtime_rate_limits" not in tables
        assert columns == {"cache_key", "user_id"}
        assert rows == [("drift", "u1")]
    finally:
        if test_engine is not None:
            test_engine.dispose()
        _drop_disposable_database(admin_engine, database_name)
