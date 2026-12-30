"""PostgreSQL connection, transaction, constraint, readiness, and isolation tests."""

from uuid import uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.main import app
from app.models.career import CareerRole, Skill
from app.models.roadmap import Roadmap, RoadmapItem, RoadmapPhase
from app.models.student_profile import StudentProfile
from app.models.student_skill import StudentSkill
from app.models.user import User
from tests.postgres.conftest import validate_test_database_url

pytestmark = pytest.mark.postgres


def test_connection_and_session_lifecycle(pg_engine, pg_session_factory) -> None:
    assert pg_engine.dialect.name == "postgresql"

    with pg_engine.connect() as conn:
        current_database = conn.execute(text("SELECT current_database()")).scalar_one()
        assert current_database == pg_engine.url.database
        assert current_database == "careeros_test" or current_database.startswith(
            "careeros_test_"
        )

    session = pg_session_factory()
    try:
        assert session.get_bind() is pg_engine
        assert session.execute(text("SELECT 1")).scalar_one() == 1
    finally:
        session.close()

    assert pg_engine.pool.checkedout() == 0


def test_real_commit_and_rollback(pg_session_factory) -> None:
    commit_session = pg_session_factory()
    try:
        user = User(
            email="pg_commit@careeros.ai",
            hashed_password="test-hash",
            full_name="PG Commit User",
        )
        commit_session.add(user)
        commit_session.flush()
        user_id = user.id
        commit_session.commit()
    finally:
        commit_session.close()

    verify_session = pg_session_factory()
    try:
        persisted = verify_session.get(User, user_id)
        assert persisted is not None
        assert persisted.email == "pg_commit@careeros.ai"
    finally:
        verify_session.close()

    rollback_session = pg_session_factory()
    try:
        discarded = User(
            email="pg_rollback@careeros.ai",
            hashed_password="test-hash",
            full_name="PG Rollback User",
        )
        rollback_session.add(discarded)
        rollback_session.flush()
        assert discarded.id is not None
        rollback_session.rollback()
    finally:
        rollback_session.close()

    verify_rollback = pg_session_factory()
    try:
        assert (
            verify_rollback.scalar(
                select(User).where(User.email == "pg_rollback@careeros.ai")
            )
            is None
        )
    finally:
        verify_rollback.close()


def test_savepoint_rolls_back_inner_work_only(pg_session: Session) -> None:
    user = User(
        email="pg_savepoint@careeros.ai",
        hashed_password="test-hash",
        full_name="PG Savepoint User",
    )
    pg_session.add(user)
    pg_session.flush()
    user_id = user.id

    try:
        with pg_session.begin_nested():
            pg_session.add(StudentProfile(user_id=user_id, full_name="Inner Profile"))
            pg_session.flush()
            raise RuntimeError("force inner savepoint rollback")
    except RuntimeError:
        pass

    pg_session.commit()

    assert pg_session.get(User, user_id) is not None
    profile = pg_session.scalar(
        select(StudentProfile).where(StudentProfile.user_id == user_id)
    )
    assert profile is None


def test_foreign_key_cascade_and_set_null(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    db = pg_seeded_session
    role = db.scalar(select(CareerRole).where(CareerRole.slug == "backend-developer"))
    assert role is not None

    user = User(
        email="pg_cascade@careeros.ai",
        hashed_password="test-hash",
        full_name="PG Cascade User",
    )
    db.add(user)
    db.flush()

    profile = StudentProfile(user_id=user.id, full_name="PG Cascade User")
    skill = Skill(
        slug="pg-cascade-skill",
        name="PG Cascade Skill",
        category="Testing",
        description="Temporary skill for cascade testing.",
    )
    db.add_all([profile, skill])
    db.flush()

    roadmap = Roadmap(
        user_id=user.id,
        career_role_id=role.id,
        title="PG Cascade Roadmap",
        description="Temporary roadmap for cascade testing.",
        duration_weeks=4,
        weekly_learning_hours=5,
        status="active",
    )
    db.add(roadmap)
    db.flush()

    phase = RoadmapPhase(
        roadmap_id=roadmap.id,
        phase_title="Phase 1",
        description="Cascade phase",
        sequence_number=1,
        start_week=1,
        end_week=4,
    )
    db.add(phase)
    db.flush()

    item = RoadmapItem(
        roadmap_phase_id=phase.id,
        title="Cascade Task",
        description="Cascade task description",
        learning_objective="Verify foreign-key behavior.",
        task_type="practice",
        estimated_hours=2.0,
        difficulty=2,
        sequence_number=1,
        related_skill_id=skill.id,
    )
    db.add(item)
    db.commit()

    user_id = user.id
    profile_id = profile.id
    roadmap_id = roadmap.id
    item_id = item.id
    skill_id = skill.id

    # Invalid foreign key must fail on PostgreSQL.
    bad_profile = StudentProfile(user_id=uuid4(), full_name="Invalid FK Profile")
    db.add(bad_profile)
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()

    # Deleting a skill must set nullable roadmap item references to null.
    skill_session = pg_session_factory()
    try:
        skill_row = skill_session.get(Skill, skill_id)
        assert skill_row is not None
        skill_session.delete(skill_row)
        skill_session.commit()
        skill_session.expire_all()
        refreshed_item = skill_session.get(RoadmapItem, item_id)
        assert refreshed_item is not None
        assert refreshed_item.related_skill_id is None
    finally:
        skill_session.close()

    # Deleting a user must cascade to profile, roadmap, phases, and items.
    delete_session = pg_session_factory()
    try:
        user_row = delete_session.get(User, user_id)
        assert user_row is not None
        delete_session.delete(user_row)
        delete_session.commit()
        delete_session.expire_all()
        assert delete_session.get(StudentProfile, profile_id) is None
        assert delete_session.get(Roadmap, roadmap_id) is None
        assert delete_session.get(RoadmapItem, item_id) is None
    finally:
        delete_session.close()


def test_unique_and_check_constraints(pg_seeded_session: Session) -> None:
    db = pg_seeded_session
    role = db.scalar(select(CareerRole).where(CareerRole.slug == "backend-developer"))
    skill = db.scalar(select(Skill).where(Skill.slug == "python"))
    assert role is not None
    assert skill is not None

    user = User(
        email="pg_unique@careeros.ai",
        hashed_password="test-hash",
        full_name="PG Unique User",
    )
    db.add(user)
    db.flush()
    user_id = user.id
    db.commit()

    # Duplicate email must fail.
    db.add(
        User(
            email="pg_unique@careeros.ai",
            hashed_password="test-hash",
            full_name="Duplicate Email",
        )
    )
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()

    # Invalid check constraint value must fail.
    db.add(
        StudentSkill(
            user_id=user_id,
            skill_id=skill.id,
            proficiency_level=6.0,
            evidence_source="self_reported",
        )
    )
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()

    # Duplicate roadmap idempotency key must fail.
    first = Roadmap(
        user_id=user_id,
        career_role_id=role.id,
        title="Idempotent Roadmap 1",
        description="First roadmap",
        duration_weeks=4,
        weekly_learning_hours=5,
        idempotency_key="pg-roadmap-idem-key",
    )
    db.add(first)
    db.flush()
    db.add(
        Roadmap(
            user_id=user_id,
            career_role_id=role.id,
            title="Idempotent Roadmap 2",
            description="Second roadmap",
            duration_weeks=4,
            weekly_learning_hours=5,
            idempotency_key="pg-roadmap-idem-key",
        )
    )
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_health_and_readiness_endpoints(pg_client) -> None:
    health = pg_client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    ready = pg_client.get("/api/v1/health/ready")
    assert ready.status_code == 200
    ready_body = ready.json()
    assert ready_body["status"] == "ok"
    assert ready_body["database"] == "connected"

    class BrokenSession:
        def execute(self, *args, **kwargs):
            raise RuntimeError("database unavailable")

    def broken_db():
        yield BrokenSession()

    app.dependency_overrides[get_db] = broken_db
    degraded = pg_client.get("/api/v1/health/ready")
    assert degraded.status_code == 503
    degraded_body = degraded.json()
    assert degraded_body["status"] == "degraded"
    assert degraded_body["database"] == "unavailable"


def test_isolation_step_one_writes_user(pg_client, pg_session_factory) -> None:
    response = pg_client.post(
        "/api/v1/auth/register",
        json={
            "email": "pg_isolation@careeros.ai",
            "password": "Password123!",
            "full_name": "PG Isolation User",
        },
    )
    assert response.status_code == 201

    session = pg_session_factory()
    try:
        assert (
            session.scalar(select(User).where(User.email == "pg_isolation@careeros.ai"))
            is not None
        )
    finally:
        session.close()


def test_isolation_step_two_starts_clean(pg_session: Session) -> None:
    assert (
        pg_session.scalar(select(User).where(User.email == "pg_isolation@careeros.ai"))
        is None
    )
    assert len(pg_session.scalars(select(User)).all()) == 0


def test_guard_rejects_development_database() -> None:
    with pytest.raises(RuntimeError):
        validate_test_database_url(
            "postgresql+psycopg://careeros:careeros@localhost:5433/careeros"
        )
    with pytest.raises(RuntimeError):
        validate_test_database_url(
            "postgresql+psycopg://careeros:careeros@localhost:5433/careeros_other"
        )
