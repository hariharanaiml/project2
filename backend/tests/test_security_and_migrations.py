from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.exc import IntegrityError

from app.core.config import Settings
from app.core.database import Base
from app.core.observability import redact_sensitive_text


def test_security_headers_correlation_id_and_oversized_payload(client: TestClient) -> None:
    res = client.get("/health", headers={"X-Request-ID": "trace-req-001"})
    assert res.status_code == 200
    assert res.headers["X-Request-ID"] == "trace-req-001"
    assert res.headers["X-Content-Type-Options"] == "nosniff"
    assert res.headers["X-Frame-Options"] == "DENY"

    auth_res = client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@careeros.ai", "password": "wrongpassword"},
    )
    assert auth_res.status_code == 401
    assert auth_res.headers.get("Cache-Control") == "no-store"

    # 1.5 MiB body exceeds 1 MiB guard -> 413
    too_large = "x" * 1_600_000
    big_res = client.post(
        "/api/v1/auth/login",
        content=too_large,
        headers={"Content-Type": "application/json", "Content-Length": str(len(too_large))},
    )
    assert big_res.status_code == 413


def test_auth_rate_limiting_returns_429(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("RATE_LIMIT_AUTH_REQUESTS", "3")
    get_settings.cache_clear()

    try:
        for _ in range(3):
            r = client.post(
                "/api/v1/auth/login",
                json={"email": "rate_limit_check@careeros.ai", "password": "wrongpassword"},
            )
            assert r.status_code == 401

        blocked = client.post(
            "/api/v1/auth/login",
            json={"email": "rate_limit_check@careeros.ai", "password": "wrongpassword"},
        )
        assert blocked.status_code == 429
        assert "Retry-After" in blocked.headers
    finally:
        get_settings.cache_clear()


def test_log_redaction_and_production_validation() -> None:
    msg = "Authorization: Bearer gho_secretToken999 token=abc12345"
    redacted = redact_sensitive_text(msg)
    assert "gho_secretToken999" not in redacted
    assert "abc12345" not in redacted

    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        Settings(environment="production", debug=False).validate_production_readiness()


def test_alembic_upgrade_and_downgrade_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Verify full PostgreSQL migration SQL generation (0001..0009) and live upgrade/downgrade."""
    from app.core.config import get_settings

    backend_dir = Path(__file__).resolve().parents[1]

    # 1. Verify full 0001 -> head offline PostgreSQL DDL generation succeeds cleanly
    pg_cfg = Config(str(backend_dir / "alembic.ini"))
    pg_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://careeros:careeros@localhost:5433/careeros")
    get_settings.cache_clear()
    command.upgrade(pg_cfg, "head", sql=True)
    rendered_sql = capsys.readouterr().out
    assert "CREATE TABLE mock_interview_sessions" in rendered_sql
    assert "CREATE TABLE career_portfolios" in rendered_sql
    assert "CREATE TABLE simulation_scenarios" in rendered_sql
    assert "CREATE TABLE student_projects" in rendered_sql
    assert "CREATE TABLE ai_runtime_cache" in rendered_sql
    assert "CREATE TABLE ai_runtime_rate_limits" in rendered_sql
    assert "ix_ai_runtime_cache_expires_at" in rendered_sql
    assert "ix_ai_runtime_rate_limits_lookup" in rendered_sql
    assert "ix_ai_runtime_rate_limits_created_at" in rendered_sql

    # 2. Verify incremental 0006 -> 0007 upgrade, downgrade, and re-upgrade on disposable SQLite DB
    db_file = tmp_path / "alembic_0007.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    get_settings.cache_clear()

    engine = create_engine(db_url)
    try:
        # Build schema prior to 0007 tables/columns
        pre_0007_tables = [
            t
            for name, t in Base.metadata.tables.items()
            if name
            not in {
                "simulation_scenarios",
                "mock_interview_sessions",
                "mock_interview_questions",
                "mock_interview_answers",
                "career_portfolios",
                "portfolio_share_links",
                "revoked_access_tokens",
            }
        ]
        Base.metadata.create_all(bind=engine, tables=pre_0007_tables)
        # Remove 0008/0009 partial indexes so the schema matches the pre-0007 state.
        with engine.begin() as conn:
            conn.exec_driver_sql("DROP INDEX IF EXISTS uq_project_evidence_completion_active")
            conn.exec_driver_sql("DROP INDEX IF EXISTS uq_roadmaps_one_active_per_role")
        # Remove idempotency_key from roadmap_adaptation_logs to emulate 0006 exact state
        with engine.begin() as conn:
            conn.exec_driver_sql("DROP TABLE roadmap_adaptation_logs")
            conn.exec_driver_sql(
                """
                CREATE TABLE roadmap_adaptation_logs (
                    id CHAR(32) NOT NULL PRIMARY KEY,
                    roadmap_id CHAR(32) NOT NULL REFERENCES roadmaps(id) ON DELETE CASCADE,
                    reason VARCHAR(255) NOT NULL,
                    trigger_type VARCHAR(50) NOT NULL,
                    changes_summary TEXT NOT NULL,
                    affected_skills JSON DEFAULT '[]' NOT NULL,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
                )
                """
            )

        alembic_cfg = Config(str(backend_dir / "alembic.ini"))
        alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
        alembic_cfg.set_main_option("sqlalchemy.url", db_url)

        command.stamp(alembic_cfg, "20241206_0006")
        command.upgrade(alembic_cfg, "head")
        tables_after_up = set(inspect(engine).get_table_names())
        assert {
            "simulation_scenarios",
            "mock_interview_sessions",
            "mock_interview_questions",
            "mock_interview_answers",
            "career_portfolios",
            "portfolio_share_links",
        }.issubset(tables_after_up)
        index_names_after_up = {
            idx["name"] for idx in inspect(engine).get_indexes("project_evidence_submissions")
        }
        assert "uq_project_evidence_completion_active" in index_names_after_up
        roadmap_index_names_after_up = {
            idx["name"] for idx in inspect(engine).get_indexes("roadmaps")
        }
        assert "uq_roadmaps_one_active_per_role" in roadmap_index_names_after_up

        command.downgrade(alembic_cfg, "20241206_0006")
        tables_after_down = set(inspect(engine).get_table_names())
        assert "career_portfolios" not in tables_after_down
        assert "mock_interview_sessions" not in tables_after_down
        index_names_after_down = {
            idx["name"] for idx in inspect(engine).get_indexes("project_evidence_submissions")
        }
        assert "uq_project_evidence_completion_active" not in index_names_after_down
        roadmap_index_names_after_down = {
            idx["name"] for idx in inspect(engine).get_indexes("roadmaps")
        }
        assert "uq_roadmaps_one_active_per_role" not in roadmap_index_names_after_down

        command.upgrade(alembic_cfg, "head")
        tables_reup = set(inspect(engine).get_table_names())
        assert "career_portfolios" in tables_reup
        assert "mock_interview_sessions" in tables_reup
        index_names_after_reup = {
            idx["name"] for idx in inspect(engine).get_indexes("project_evidence_submissions")
        }
        assert "uq_project_evidence_completion_active" in index_names_after_reup
        roadmap_index_names_after_reup = {
            idx["name"] for idx in inspect(engine).get_indexes("roadmaps")
        }
        assert "uq_roadmaps_one_active_per_role" in roadmap_index_names_after_reup
    finally:
        engine.dispose()
        get_settings.cache_clear()


def test_migration_0010_sqlite_self_fk_parity_and_round_trip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import get_settings
    from app.core.evidence_identity import compute_evidence_idempotency_key

    backend_dir = Path(__file__).resolve().parents[1]
    db_file = tmp_path / "alembic_0010_sqlite.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    get_settings.cache_clear()
    engine = create_engine(db_url)

    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    try:
        # Build the rest of the schema, then a pre-0010 skill_evidence_records table.
        tables = [
            table
            for name, table in Base.metadata.tables.items()
            if name not in {"skill_evidence_records", "revoked_access_tokens"}
        ]
        Base.metadata.create_all(bind=engine, tables=tables)
        with engine.begin() as conn:
            conn.exec_driver_sql(
                """
                CREATE TABLE skill_evidence_records (
                    id CHAR(32) NOT NULL,
                    user_id CHAR(32) NOT NULL,
                    skill_id CHAR(32) NOT NULL,
                    evidence_source VARCHAR(50) NOT NULL,
                    verification_status VARCHAR(30) NOT NULL,
                    proficiency_level FLOAT,
                    confidence FLOAT NOT NULL,
                    related_assessment_attempt_id CHAR(32),
                    related_project_id CHAR(32),
                    evidence_reference VARCHAR(500) NOT NULL,
                    notes TEXT,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
                    PRIMARY KEY (id),
                    CONSTRAINT ck_skill_evidence_prof_range CHECK (
                        proficiency_level IS NULL OR
                        (proficiency_level >= 1.0 AND proficiency_level <= 5.0)
                    ),
                    CONSTRAINT ck_skill_evidence_confidence_range
                        CHECK (confidence >= 0.0 AND confidence <= 1.0),
                    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
                    FOREIGN KEY(skill_id) REFERENCES skills (id) ON DELETE CASCADE,
                    FOREIGN KEY(related_assessment_attempt_id)
                        REFERENCES assessment_attempts (id) ON DELETE SET NULL,
                    FOREIGN KEY(related_project_id)
                        REFERENCES student_projects (id) ON DELETE SET NULL
                )
                """
            )

        alembic_cfg = Config(str(backend_dir / "alembic.ini"))
        alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
        command.stamp(alembic_cfg, "20241220_0009")
        command.upgrade(alembic_cfg, "head")

        def _inspect_0010():
            inspector = inspect(engine)
            cols = {
                column["name"]: column
                for column in inspector.get_columns("skill_evidence_records")
            }
            uniques = {
                constraint["name"]
                for constraint in inspector.get_unique_constraints(
                    "skill_evidence_records"
                )
                if constraint.get("name")
            }
            foreign_keys = inspector.get_foreign_keys("skill_evidence_records")
            return cols, uniques, foreign_keys

        cols, uniques, foreign_keys = _inspect_0010()
        assert cols["evidence_idempotency_key"]["nullable"] is False
        assert cols["promoted_to_record_id"]["nullable"] is True
        assert cols["evidence_reference"]["nullable"] is True
        assert "uq_skill_evidence_user_skill_idem" in uniques
        assert "uq_skill_evidence_promoted_record" in uniques
        promoted_fks = [
            fk
            for fk in foreign_keys
            if fk["constrained_columns"] == ["promoted_to_record_id"]
        ]
        assert len(promoted_fks) == 1
        assert promoted_fks[0]["referred_table"] == "skill_evidence_records"
        assert promoted_fks[0]["referred_columns"] == ["id"]
        assert (promoted_fks[0]["options"].get("ondelete") or "").upper() == "SET NULL"

        user_id = uuid4()
        skill_id = uuid4()
        candidate_id = uuid4()
        promoted_id = uuid4()
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO users (id, email, hashed_password, full_name, "
                    "is_active, is_verified) VALUES (:id, :email, 'hash', "
                    "'SQLite FK Parity User', 1, 0)"
                ),
                {
                    "id": user_id.hex,
                    "email": f"fk-parity-{user_id.hex[:8]}@careeros.ai",
                },
            )
            conn.execute(
                text(
                    "INSERT INTO skills (id, slug, name, category, description) "
                    "VALUES (:id, :slug, :name, 'Engineering', 'Test skill')"
                ),
                {
                    "id": skill_id.hex,
                    "slug": f"fk-skill-{skill_id.hex[:8]}",
                    "name": f"FK Skill {skill_id.hex[:8]}",
                },
            )

        def _key(reference: str) -> str:
            return compute_evidence_idempotency_key(
                user_id=user_id,
                skill_id=skill_id,
                evidence_source="self_reported",
                verification_status="self_reported",
                evidence_reference=reference,
            )

        insert_sql = text(
            "INSERT INTO skill_evidence_records (id, user_id, skill_id, "
            "evidence_source, verification_status, proficiency_level, confidence, "
            "evidence_reference, evidence_idempotency_key, promoted_to_record_id) "
            "VALUES (:id, :user_id, :skill_id, 'self_reported', 'self_reported', "
            "1.5, 0.35, :reference, :key, :promoted)"
        )
        with engine.begin() as conn:
            conn.execute(
                insert_sql,
                {
                    "id": candidate_id.hex,
                    "user_id": user_id.hex,
                    "skill_id": skill_id.hex,
                    "reference": "sqlite:candidate",
                    "key": _key("sqlite:candidate"),
                    "promoted": None,
                },
            )
            conn.execute(
                insert_sql,
                {
                    "id": promoted_id.hex,
                    "user_id": user_id.hex,
                    "skill_id": skill_id.hex,
                    "reference": "sqlite:promoted",
                    "key": _key("sqlite:promoted"),
                    "promoted": None,
                },
            )
            conn.execute(
                text(
                    "UPDATE skill_evidence_records SET promoted_to_record_id = :promoted "
                    "WHERE id = :id"
                ),
                {"promoted": promoted_id.hex, "id": candidate_id.hex},
            )
        with engine.connect() as conn:
            linked = conn.execute(
                text(
                    "SELECT promoted_to_record_id FROM skill_evidence_records "
                    "WHERE id = :id"
                ),
                {"id": candidate_id.hex},
            ).scalar_one()
        assert linked == promoted_id.hex

        missing_id = uuid4()
        with pytest.raises(IntegrityError):
            with engine.begin() as conn:
                conn.execute(
                    insert_sql,
                    {
                        "id": uuid4().hex,
                        "user_id": user_id.hex,
                        "skill_id": skill_id.hex,
                        "reference": "sqlite:invalid-insert",
                        "key": _key("sqlite:invalid-insert"),
                        "promoted": missing_id.hex,
                    },
                )
        with pytest.raises(IntegrityError):
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "UPDATE skill_evidence_records SET promoted_to_record_id = :promoted "
                        "WHERE id = :id"
                    ),
                    {"promoted": missing_id.hex, "id": promoted_id.hex},
                )

        command.downgrade(alembic_cfg, "20241220_0009")
        inspector = inspect(engine)
        downgraded_cols = {
            column["name"]: column
            for column in inspector.get_columns("skill_evidence_records")
        }
        assert "evidence_idempotency_key" not in downgraded_cols
        assert "promoted_to_record_id" not in downgraded_cols
        assert downgraded_cols["evidence_reference"]["nullable"] is False
        downgraded_fks = [
            fk
            for fk in inspector.get_foreign_keys("skill_evidence_records")
            if fk["constrained_columns"] == ["promoted_to_record_id"]
        ]
        assert downgraded_fks == []
        with engine.connect() as conn:
            version = conn.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one()
            rows = conn.execute(
                text(
                    "SELECT id, evidence_reference FROM skill_evidence_records "
                    "ORDER BY evidence_reference"
                )
            ).all()
        assert version == "20241220_0009"
        assert [row[1] for row in rows] == ["sqlite:candidate", "sqlite:promoted"]

        command.upgrade(alembic_cfg, "head")
        cols, uniques, foreign_keys = _inspect_0010()
        assert cols["evidence_idempotency_key"]["nullable"] is False
        assert cols["evidence_reference"]["nullable"] is True
        assert "uq_skill_evidence_user_skill_idem" in uniques
        assert "uq_skill_evidence_promoted_record" in uniques
        assert any(
            fk["constrained_columns"] == ["promoted_to_record_id"]
            and fk["referred_table"] == "skill_evidence_records"
            for fk in foreign_keys
        )
        with engine.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT evidence_reference, evidence_idempotency_key "
                    "FROM skill_evidence_records ORDER BY evidence_reference"
                )
            ).all()
        assert [row[0] for row in rows] == ["sqlite:candidate", "sqlite:promoted"]
        assert all(row[1] is not None and len(row[1]) == 64 for row in rows)
        with pytest.raises(IntegrityError):
            with engine.begin() as conn:
                conn.execute(
                    insert_sql,
                    {
                        "id": uuid4().hex,
                        "user_id": user_id.hex,
                        "skill_id": skill_id.hex,
                        "reference": "sqlite:invalid-after-reupgrade",
                        "key": _key("sqlite:invalid-after-reupgrade"),
                        "promoted": missing_id.hex,
                    },
                )
    finally:
        engine.dispose()
        get_settings.cache_clear()


def test_migration_0011_sqlite_ai_runtime_tables_round_trip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import get_settings

    backend_dir = Path(__file__).resolve().parents[1]
    db_file = tmp_path / "alembic_0011_sqlite.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    get_settings.cache_clear()
    engine = create_engine(db_url)
    try:
        alembic_cfg = Config(str(backend_dir / "alembic.ini"))
        alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
        alembic_cfg.set_main_option("sqlalchemy.url", db_url)
        command.stamp(alembic_cfg, "20241224_0010")
        command.upgrade(alembic_cfg, "head")

        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        assert "ai_runtime_cache" in tables
        assert "ai_runtime_rate_limits" in tables
        cache_cols = {c["name"]: c for c in inspector.get_columns("ai_runtime_cache")}
        assert set(cache_cols) == {
            "cache_key",
            "user_id",
            "namespace",
            "payload",
            "expires_at",
            "created_at",
        }
        assert all(not c["nullable"] for c in cache_cols.values())
        assert inspector.get_pk_constraint("ai_runtime_cache")["constrained_columns"] == [
            "cache_key"
        ]
        rate_cols = {c["name"]: c for c in inspector.get_columns("ai_runtime_rate_limits")}
        assert set(rate_cols) == {"id", "scope", "subject_key", "created_at"}
        assert all(not c["nullable"] for c in rate_cols.values())
        assert inspector.get_pk_constraint("ai_runtime_rate_limits")["constrained_columns"] == ["id"]
        cache_indexes = {i["name"] for i in inspector.get_indexes("ai_runtime_cache")}
        rate_indexes = {i["name"] for i in inspector.get_indexes("ai_runtime_rate_limits")}
        assert "ix_ai_runtime_cache_expires_at" in cache_indexes
        assert "ix_ai_runtime_rate_limits_lookup" in rate_indexes
        assert "ix_ai_runtime_rate_limits_created_at" in rate_indexes

        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO ai_runtime_cache "
                    "(cache_key, user_id, namespace, payload, expires_at, created_at) "
                    "VALUES ('sqlite-cache', 'user-1', 'ns', '{\"ok\": true}', "
                    "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO ai_runtime_rate_limits (scope, subject_key, created_at) "
                    "VALUES ('scope', 'user-1', CURRENT_TIMESTAMP)"
                )
            )
            version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert version == "20241226_0012"
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM ai_runtime_cache")).scalar_one() == 1
            rate_id = conn.execute(
                text("SELECT id FROM ai_runtime_rate_limits")
            ).scalar_one()
            assert isinstance(rate_id, int) and rate_id >= 1

        command.downgrade(alembic_cfg, "20241224_0010")
        tables_down = set(inspect(engine).get_table_names())
        assert "ai_runtime_cache" not in tables_down
        assert "ai_runtime_rate_limits" not in tables_down
        with engine.connect() as conn:
            assert (
                conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
                == "20241224_0010"
            )

        command.upgrade(alembic_cfg, "head")
        tables_reup = set(inspect(engine).get_table_names())
        assert "ai_runtime_cache" in tables_reup
        assert "ai_runtime_rate_limits" in tables_reup
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM ai_runtime_cache")).scalar_one() == 0
            assert (
                conn.execute(text("SELECT count(*) FROM ai_runtime_rate_limits")).scalar_one()
                == 0
            )
    finally:
        engine.dispose()
        get_settings.cache_clear()
