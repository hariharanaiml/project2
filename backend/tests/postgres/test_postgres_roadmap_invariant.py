"""PostgreSQL database-level active roadmap invariant and 409 handling tests."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import app.api.v1.roadmaps as roadmaps_api
import app.services.roadmap_adapt as roadmap_adapt_module
import app.services.roadmap_engine as roadmap_engine
from app.api.v1.roadmaps import adapt_roadmap, generate_roadmap, update_roadmap_status
from app.models.career import CareerRole
from app.models.roadmap import (
    Roadmap,
    RoadmapAdaptationLog,
    RoadmapEvent,
    RoadmapItem,
    RoadmapPhase,
    RoadmapRevision,
)
from app.models.user import User
from app.schemas.roadmap import (
    RoadmapAdaptRequest,
    RoadmapGenerateRequest,
    RoadmapStatusUpdateRequest,
)
from app.services.roadmap_adapt import adapt_roadmap_to_latest_evidence
from app.services.roadmap_engine import is_active_roadmap_role_conflict

pytestmark = pytest.mark.postgres

INDEX_NAME = "uq_roadmaps_one_active_per_role"


def _create_user(db: Session, email: str) -> UUID:
    user = User(email=email, hashed_password="test-hash", full_name="PostgreSQL Invariant User")
    db.add(user)
    db.commit()
    return user.id


def _role_id(db: Session, slug: str) -> UUID:
    role = db.scalar(select(CareerRole).where(CareerRole.slug == slug))
    assert role is not None, f"missing seeded role {slug}"
    return role.id


def _create_roadmap(
    db: Session,
    user_id: UUID,
    role_id: UUID,
    *,
    key_prefix: str = "rm",
    status: str = "active",
    idempotency_key: str | None = None,
) -> dict:
    roadmap = Roadmap(
        user_id=user_id,
        career_role_id=role_id,
        title=f"{key_prefix} PostgreSQL Roadmap",
        description="Roadmap for PostgreSQL invariant tests.",
        duration_weeks=12,
        weekly_learning_hours=10,
        status=status,
        generation_version=1,
        idempotency_key=idempotency_key,
    )
    db.add(roadmap)
    db.flush()

    completed_item_id = None
    skipped_item_id = None
    for seq in range(1, 3):
        phase = RoadmapPhase(
            roadmap_id=roadmap.id,
            phase_title=f"Phase {seq}",
            description=f"Phase {seq} description",
            sequence_number=seq,
            start_week=(seq - 1) * 6 + 1,
            end_week=seq * 6,
            status="in_progress" if seq == 1 else "pending",
        )
        db.add(phase)
        db.flush()
        if seq == 1:
            completed = RoadmapItem(
                roadmap_phase_id=phase.id,
                title="Completed Task",
                description="Completed task description",
                learning_objective="Preserve completed work.",
                task_type="practice",
                estimated_hours=2.0,
                difficulty=2,
                sequence_number=1,
                status="completed",
            )
            skipped = RoadmapItem(
                roadmap_phase_id=phase.id,
                title="Skipped Task",
                description="Skipped task description",
                learning_objective="Preserve skipped work.",
                task_type="practice",
                estimated_hours=2.0,
                difficulty=2,
                sequence_number=2,
                status="skipped",
                skipped_reason="Already known",
            )
            pending = RoadmapItem(
                roadmap_phase_id=phase.id,
                title="Pending Task",
                description="Pending task description",
                learning_objective="Pending work.",
                task_type="practice",
                estimated_hours=2.0,
                difficulty=2,
                sequence_number=3,
                status="pending",
            )
            db.add_all([completed, skipped, pending])
            db.flush()
            completed_item_id = completed.id
            skipped_item_id = skipped.id
        else:
            db.add(
                RoadmapItem(
                    roadmap_phase_id=phase.id,
                    title="Pending Task 2",
                    description="Pending task description",
                    learning_objective="Pending work.",
                    task_type="practice",
                    estimated_hours=2.0,
                    difficulty=2,
                    sequence_number=1,
                    status="pending",
                )
            )
            db.flush()

    db.commit()
    return {
        "roadmap_id": roadmap.id,
        "completed_item_id": completed_item_id,
        "skipped_item_id": skipped_item_id,
    }


def _count(db: Session, model, *criteria) -> int:
    stmt = select(func.count()).select_from(model)
    if criteria:
        stmt = stmt.where(*criteria)
    return int(db.scalar(stmt) or 0)


def _direct_active_roadmap(pg_session_factory, user_id: UUID, role_id: UUID) -> UUID:
    session = pg_session_factory()
    try:
        roadmap = Roadmap(
            user_id=user_id,
            career_role_id=role_id,
            title="Direct competing active roadmap",
            description="Inserted by an independent PostgreSQL session.",
            duration_weeks=12,
            weekly_learning_hours=10,
            status="active",
            generation_version=1,
        )
        session.add(roadmap)
        session.commit()
        return roadmap.id
    finally:
        session.close()


def _activate_in_session(
    session: Session, user_id: UUID, roadmap_id: UUID, target: str = "active"
):
    user = session.get(User, user_id)
    assert user is not None
    return update_roadmap_status(
        roadmap_id=roadmap_id,
        payload=RoadmapStatusUpdateRequest(status=target),
        current_user=user,
        db=session,
    )


def _adapt_in_session(
    session: Session,
    user_id: UUID,
    roadmap_id: UUID,
    *,
    role_id: UUID | None = None,
    idempotency_key: str | None = None,
):
    user = session.get(User, user_id)
    assert user is not None
    return adapt_roadmap(
        roadmap_id=roadmap_id,
        payload=RoadmapAdaptRequest(
            reason="PostgreSQL invariant test",
            new_career_role_id=role_id,
        ),
        current_user=user,
        db=session,
        idempotency_header=idempotency_key,
    )


def _generation_payload(role_id: UUID, key: str | None = None) -> RoadmapGenerateRequest:
    return RoadmapGenerateRequest(
        career_role_id=role_id,
        weekly_learning_hours=10,
        target_timeline_weeks=12,
        idempotency_key=key,
    )


def test_partial_unique_index_definition_on_postgres(pg_engine: Engine) -> None:
    with pg_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT i.indisunique, pg_get_expr(i.indpred, i.indrelid) AS predicate, "
                "array_agg(a.attname ORDER BY k.ord) AS columns "
                "FROM pg_index i "
                "JOIN pg_class c ON c.oid = i.indexrelid "
                "JOIN unnest(i.indkey) WITH ORDINALITY AS k(attnum, ord) ON true "
                "JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = k.attnum "
                "WHERE c.relname = :name "
                "GROUP BY i.indisunique, i.indpred, i.indrelid"
            ),
            {"name": INDEX_NAME},
        ).one()
        indexdef = conn.execute(
            text(
                "SELECT indexdef FROM pg_indexes WHERE tablename = 'roadmaps' "
                "AND indexname = :name"
            ),
            {"name": INDEX_NAME},
        ).scalar_one()

    assert row.indisunique is True
    assert row.columns == ["user_id", "career_role_id"]
    predicate = row.predicate
    assert "status" in predicate
    assert "'active'" in predicate
    assert " AND " not in predicate
    assert " OR " not in predicate
    assert indexdef.startswith("CREATE UNIQUE INDEX")
    assert INDEX_NAME in indexdef
    assert "WHERE" in indexdef


def test_first_active_allowed_second_same_user_role_rejected_at_database_level(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id = _create_user(pg_seeded_session, "pg_inv_first@careeros.ai")
    role_id = _role_id(pg_seeded_session, "backend-developer")
    _create_roadmap(pg_seeded_session, user_id, role_id, key_prefix="first")

    session = pg_session_factory()
    try:
        session.add(
            Roadmap(
                user_id=user_id,
                career_role_id=role_id,
                title="Second active roadmap",
                description="Must be rejected by the partial unique index.",
                duration_weeks=12,
                weekly_learning_hours=10,
                status="active",
                generation_version=1,
            )
        )
        with pytest.raises(IntegrityError) as exc_info:
            session.flush()
        assert is_active_roadmap_role_conflict(exc_info.value)
        session.rollback()
        assert session.execute(text("SELECT 1")).scalar_one() == 1
        active_count = _count(
            session,
            Roadmap,
            Roadmap.user_id == user_id,
            Roadmap.career_role_id == role_id,
            Roadmap.status == "active",
        )
        assert active_count == 1
    finally:
        session.close()


def test_different_roles_and_different_users_remain_permitted(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_a = _create_user(pg_seeded_session, "pg_inv_roles_a@careeros.ai")
    user_b = _create_user(pg_seeded_session, "pg_inv_roles_b@careeros.ai")
    backend_id = _role_id(pg_seeded_session, "backend-developer")
    analyst_id = _role_id(pg_seeded_session, "data-analyst")

    _create_roadmap(pg_seeded_session, user_a, backend_id, key_prefix="a-backend")
    _create_roadmap(pg_seeded_session, user_a, analyst_id, key_prefix="a-analyst")
    _create_roadmap(pg_seeded_session, user_b, backend_id, key_prefix="b-backend")

    session = pg_session_factory()
    try:
        rows = list(
            session.scalars(
                select(Roadmap).where(Roadmap.status == "active")
            ).all()
        )
        assert len(rows) == 3
    finally:
        session.close()


def test_direct_sql_insert_cannot_bypass_invariant(
    pg_seeded_session: Session,
    pg_engine: Engine,
) -> None:
    user_id = _create_user(pg_seeded_session, "pg_inv_sql@careeros.ai")
    role_id = _role_id(pg_seeded_session, "backend-developer")
    _create_roadmap(pg_seeded_session, user_id, role_id, key_prefix="existing")

    insert_sql = text(
        "INSERT INTO roadmaps (id, user_id, career_role_id, title, description, "
        "duration_weeks, weekly_learning_hours, status, generation_method, generation_version) "
        "VALUES (CAST(:id AS uuid), CAST(:user_id AS uuid), CAST(:role_id AS uuid), "
        "'Direct SQL roadmap', 'Inserted with raw SQL', 12, 10, 'active', 'deterministic', 1)"
    )
    from uuid import uuid4

    with pytest.raises(IntegrityError) as exc_info:
        with pg_engine.begin() as conn:
            conn.execute(
                insert_sql,
                {"id": str(uuid4()), "user_id": str(user_id), "role_id": str(role_id)},
            )
    assert is_active_roadmap_role_conflict(exc_info.value)

    # The same raw insert succeeds for a different role, proving SQL is valid.
    analyst_id = _role_id(pg_seeded_session, "data-analyst")
    with pg_engine.begin() as conn:
        conn.execute(
            insert_sql,
            {"id": str(uuid4()), "user_id": str(user_id), "role_id": str(analyst_id)},
        )


def test_concurrent_activation_remains_safe_with_index(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id = _create_user(pg_seeded_session, "pg_inv_activate_race@careeros.ai")
    role_id = _role_id(pg_seeded_session, "backend-developer")
    ids = [
        _create_roadmap(
            pg_seeded_session, user_id, role_id, key_prefix=f"draft{idx}", status="draft"
        )["roadmap_id"]
        for idx in range(2)
    ]
    barrier = Barrier(2)

    def worker(roadmap_id: UUID) -> tuple[str, object]:
        session = pg_session_factory()
        try:
            barrier.wait(timeout=10)
            try:
                detail = _activate_in_session(session, user_id, roadmap_id)
                return ("ok", detail.status)
            except HTTPException as exc:
                return ("error", exc.status_code)
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker, rid) for rid in ids]
        outcomes = [future.result(timeout=30) for future in futures]

    assert outcomes.count(("ok", "active")) == 1
    assert outcomes.count(("error", 409)) == 1
    verify = pg_session_factory()
    try:
        assert (
            _count(
                verify,
                Roadmap,
                Roadmap.user_id == user_id,
                Roadmap.career_role_id == role_id,
                Roadmap.status == "active",
            )
            == 1
        )
    finally:
        verify.close()


def test_concurrent_role_adaptations_remain_safe_with_index(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id = _create_user(pg_seeded_session, "pg_inv_adapt_race@careeros.ai")
    backend_id = _role_id(pg_seeded_session, "backend-developer")
    fullstack_id = _role_id(pg_seeded_session, "full-stack-developer")
    analyst_id = _role_id(pg_seeded_session, "data-analyst")
    ids = [
        _create_roadmap(pg_seeded_session, user_id, backend_id, key_prefix="one")["roadmap_id"],
        _create_roadmap(pg_seeded_session, user_id, fullstack_id, key_prefix="two")["roadmap_id"],
    ]
    barrier = Barrier(2)

    def worker(roadmap_id: UUID) -> tuple[str, object]:
        session = pg_session_factory()
        try:
            barrier.wait(timeout=10)
            try:
                detail = _adapt_in_session(session, user_id, roadmap_id, role_id=analyst_id)
                return ("ok", detail.career_role_id)
            except HTTPException as exc:
                return ("error", exc.status_code)
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker, rid) for rid in ids]
        outcomes = [future.result(timeout=30) for future in futures]

    assert sorted(kind for kind, _ in outcomes) == ["error", "ok"]
    assert [value for kind, value in outcomes if kind == "error"] == [409]
    verify = pg_session_factory()
    try:
        assert (
            _count(
                verify,
                Roadmap,
                Roadmap.user_id == user_id,
                Roadmap.career_role_id == analyst_id,
                Roadmap.status == "active",
            )
            == 1
        )
    finally:
        verify.close()


def test_generation_returns_409_for_genuine_database_constraint_conflict(
    pg_seeded_session: Session,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id = _create_user(pg_seeded_session, "pg_inv_gen_conflict@careeros.ai")
    role_id = _role_id(pg_seeded_session, "backend-developer")
    inserted = {"done": False, "id": None}

    def hook_personalise(**kwargs):
        if not inserted["done"]:
            inserted["id"] = _direct_active_roadmap(pg_session_factory, user_id, role_id)
            inserted["done"] = True
        return (
            "Deterministic roadmap motivation",
            {},
            {},
            {"provider": "test", "fallback_used": True},
        )

    monkeypatch.setattr(
        "app.services.roadmap_engine.personalise_roadmap_content",
        hook_personalise,
    )

    session = pg_session_factory()
    try:
        user = session.get(User, user_id)
        assert user is not None
        with pytest.raises(HTTPException) as exc_info:
            generate_roadmap(
                payload=_generation_payload(role_id, key="pg-inv-gen-conflict"),
                current_user=user,
                db=session,
                idempotency_header="pg-inv-gen-conflict",
            )
        assert exc_info.value.status_code == 409
        detail = str(exc_info.value.detail)
        assert "already active" in detail
        for forbidden in ("uq_", "SQL", "pg_", "constraint", "Traceback"):
            assert forbidden not in detail
        assert session.execute(text("SELECT 1")).scalar_one() == 1
    finally:
        session.close()

    verify = pg_session_factory()
    try:
        rows = list(
            verify.scalars(
                select(Roadmap).where(
                    Roadmap.user_id == user_id, Roadmap.career_role_id == role_id
                )
            ).all()
        )
        assert [row.id for row in rows] == [inserted["id"]]
        assert _count(verify, RoadmapEvent) == 0
        assert _count(verify, RoadmapRevision) == 0
        assert _count(verify, RoadmapAdaptationLog) == 0
    finally:
        verify.close()

    # The hook now lets generation proceed; it archives the competing active roadmap.
    retry_session = pg_session_factory()
    try:
        user = retry_session.get(User, user_id)
        assert user is not None
        detail = generate_roadmap(
            payload=_generation_payload(role_id, key="pg-inv-gen-conflict"),
            current_user=user,
            db=retry_session,
            idempotency_header="pg-inv-gen-conflict",
        )
        assert detail.id != inserted["id"]
        assert detail.status == "active"
    finally:
        retry_session.close()


def test_activation_returns_409_for_genuine_database_constraint_conflict(
    pg_seeded_session: Session,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id = _create_user(pg_seeded_session, "pg_inv_act_conflict@careeros.ai")
    role_id = _role_id(pg_seeded_session, "backend-developer")
    draft_id = _create_roadmap(
        pg_seeded_session, user_id, role_id, key_prefix="draft", status="draft"
    )["roadmap_id"]
    inserted = {"done": False, "id": None}
    real_event = roadmaps_api.RoadmapEvent

    def hook_event(*args, **kwargs):
        if not inserted["done"]:
            inserted["id"] = _direct_active_roadmap(pg_session_factory, user_id, role_id)
            inserted["done"] = True
        return real_event(*args, **kwargs)

    monkeypatch.setattr(roadmaps_api, "RoadmapEvent", hook_event)

    session = pg_session_factory()
    try:
        with pytest.raises(HTTPException) as exc_info:
            _activate_in_session(session, user_id, draft_id)
        assert exc_info.value.status_code == 409
        detail = str(exc_info.value.detail)
        assert "already active" in detail
        for forbidden in ("uq_", "SQL", "pg_", "constraint", "Traceback"):
            assert forbidden not in detail
        assert session.execute(text("SELECT 1")).scalar_one() == 1
    finally:
        session.close()

    verify = pg_session_factory()
    try:
        draft = verify.get(Roadmap, draft_id)
        assert draft is not None and draft.status == "draft"
        active = verify.get(Roadmap, inserted["id"])
        assert active is not None and active.status == "active"
        assert _count(verify, RoadmapEvent, RoadmapEvent.roadmap_id == draft_id) == 0
    finally:
        verify.close()


def test_role_adaptation_returns_409_for_genuine_database_constraint_conflict(
    pg_seeded_session: Session,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id = _create_user(pg_seeded_session, "pg_inv_adapt_conflict@careeros.ai")
    backend_id = _role_id(pg_seeded_session, "backend-developer")
    analyst_id = _role_id(pg_seeded_session, "data-analyst")
    created = _create_roadmap(pg_seeded_session, user_id, backend_id)
    roadmap_id = created["roadmap_id"]
    inserted = {"done": False, "id": None}
    real_snapshots = roadmap_adapt_module.get_student_skill_snapshots

    def hook_snapshots(db, uid):
        if not inserted["done"]:
            inserted["id"] = _direct_active_roadmap(pg_session_factory, user_id, analyst_id)
            inserted["done"] = True
        return real_snapshots(db, uid)

    monkeypatch.setattr(roadmap_adapt_module, "get_student_skill_snapshots", hook_snapshots)

    session = pg_session_factory()
    try:
        with pytest.raises(HTTPException) as exc_info:
            _adapt_in_session(session, user_id, roadmap_id, role_id=analyst_id)
        assert exc_info.value.status_code == 409
        detail = str(exc_info.value.detail)
        assert "already active" in detail
        for forbidden in ("uq_", "SQL", "pg_", "constraint", "Traceback"):
            assert forbidden not in detail
        assert session.execute(text("SELECT 1")).scalar_one() == 1
    finally:
        session.close()

    verify = pg_session_factory()
    try:
        roadmap = verify.get(Roadmap, roadmap_id)
        assert roadmap is not None
        assert roadmap.career_role_id == backend_id
        assert roadmap.title == f"rm PostgreSQL Roadmap"
        assert roadmap.generation_version == 1
        assert verify.get(Roadmap, inserted["id"]) is not None
        assert _count(verify, RoadmapAdaptationLog) == 0
        assert _count(verify, RoadmapRevision) == 0
        assert _count(verify, RoadmapEvent) == 0
    finally:
        verify.close()


def test_adapt_commit_false_conflict_preserves_caller_work_in_savepoint(
    pg_seeded_session: Session,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id = _create_user(pg_seeded_session, "pg_inv_adapt_savepoint@careeros.ai")
    backend_id = _role_id(pg_seeded_session, "backend-developer")
    analyst_id = _role_id(pg_seeded_session, "data-analyst")
    created = _create_roadmap(pg_seeded_session, user_id, backend_id)
    roadmap_id = created["roadmap_id"]
    inserted = {"done": False, "id": None}
    real_snapshots = roadmap_adapt_module.get_student_skill_snapshots

    def hook_snapshots(db, uid):
        if not inserted["done"]:
            inserted["id"] = _direct_active_roadmap(pg_session_factory, user_id, analyst_id)
            inserted["done"] = True
        return real_snapshots(db, uid)

    monkeypatch.setattr(roadmap_adapt_module, "get_student_skill_snapshots", hook_snapshots)

    caller = pg_session_factory()
    try:
        caller_event = RoadmapEvent(
            roadmap_id=roadmap_id,
            event_type="caller_pending_work",
            event_metadata={"source": "caller"},
        )
        caller.add(caller_event)
        caller.flush()

        with pytest.raises(HTTPException) as exc_info:
            adapt_roadmap_to_latest_evidence(
                caller,
                roadmap_id=roadmap_id,
                user_id=user_id,
                reason="savepoint conflict test",
                trigger_type="manual_adapt",
                new_career_role_id=analyst_id,
                commit=False,
            )
        assert exc_info.value.status_code == 409
        assert caller.execute(text("SELECT 1")).scalar_one() == 1
        caller.commit()
    finally:
        caller.close()

    verify = pg_session_factory()
    try:
        roadmap = verify.get(Roadmap, roadmap_id)
        assert roadmap is not None
        assert roadmap.career_role_id == backend_id
        assert roadmap.generation_version == 1
        assert (
            _count(
                verify,
                RoadmapEvent,
                RoadmapEvent.roadmap_id == roadmap_id,
                RoadmapEvent.event_type == "caller_pending_work",
            )
            == 1
        )
        assert (
            _count(
                verify,
                RoadmapEvent,
                RoadmapEvent.roadmap_id == roadmap_id,
                RoadmapEvent.event_type == "roadmap_adapted",
            )
            == 0
        )
        assert _count(verify, RoadmapRevision) == 0
        assert _count(verify, RoadmapAdaptationLog) == 0
        assert verify.get(Roadmap, inserted["id"]) is not None
    finally:
        verify.close()


def test_unrelated_integrity_errors_are_not_classified_as_roadmap_conflicts(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id = _create_user(pg_seeded_session, "pg_inv_unrelated@careeros.ai")
    role_id = _role_id(pg_seeded_session, "backend-developer")
    session = pg_session_factory()
    try:
        session.add(
            Roadmap(
                user_id=user_id,
                career_role_id=role_id,
                title="Idempotency A",
                description="First idempotent roadmap.",
                duration_weeks=12,
                weekly_learning_hours=10,
                status="archived",
                generation_version=1,
                idempotency_key="same-key",
            )
        )
        session.commit()
        session.add(
            Roadmap(
                user_id=user_id,
                career_role_id=role_id,
                title="Idempotency B",
                description="Duplicate idempotency key.",
                duration_weeks=12,
                weekly_learning_hours=10,
                status="archived",
                generation_version=1,
                idempotency_key="same-key",
            )
        )
        with pytest.raises(IntegrityError) as exc_info:
            session.flush()
        assert not is_active_roadmap_role_conflict(exc_info.value)
        session.rollback()

        session.add(
            Roadmap(
                user_id=user_id,
                career_role_id=role_id,
                title="Invalid duration",
                description="Violates duration check constraint.",
                duration_weeks=999,
                weekly_learning_hours=10,
                status="draft",
                generation_version=1,
            )
        )
        with pytest.raises(IntegrityError) as exc_info2:
            session.flush()
        assert not is_active_roadmap_role_conflict(exc_info2.value)
        session.rollback()
    finally:
        session.close()


def test_generation_activation_and_adaptation_idempotency_still_work(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id = _create_user(pg_seeded_session, "pg_inv_idem@careeros.ai")
    backend_id = _role_id(pg_seeded_session, "backend-developer")
    analyst_id = _role_id(pg_seeded_session, "data-analyst")

    first = pg_session_factory()
    try:
        user = first.get(User, user_id)
        assert user is not None
        detail1 = generate_roadmap(
            payload=_generation_payload(backend_id, key="pg-inv-idem-gen"),
            current_user=user,
            db=first,
            idempotency_header="pg-inv-idem-gen",
        )
        detail2 = generate_roadmap(
            payload=_generation_payload(backend_id, key="pg-inv-idem-gen"),
            current_user=user,
            db=first,
            idempotency_header="pg-inv-idem-gen",
        )
        assert detail1.id == detail2.id
        roadmap_id = detail1.id
    finally:
        first.close()

    verify = pg_session_factory()
    try:
        assert _count(verify, Roadmap, Roadmap.user_id == user_id) == 1
    finally:
        verify.close()

    second = pg_session_factory()
    try:
        _adapt_in_session(
            second, user_id, roadmap_id, role_id=analyst_id, idempotency_key="pg-inv-idem-adapt"
        )
        _adapt_in_session(
            second, user_id, roadmap_id, role_id=analyst_id, idempotency_key="pg-inv-idem-adapt"
        )
    finally:
        second.close()

    verify = pg_session_factory()
    try:
        assert (
            _count(
                verify,
                RoadmapAdaptationLog,
                RoadmapAdaptationLog.roadmap_id == roadmap_id,
                RoadmapAdaptationLog.idempotency_key == "pg-inv-idem-adapt",
            )
            == 1
        )
        active = verify.get(Roadmap, roadmap_id)
        assert active is not None and active.career_role_id == analyst_id
    finally:
        verify.close()

    draft_id = _create_roadmap(
        pg_seeded_session, user_id, backend_id, key_prefix="idem-draft", status="draft"
    )["roadmap_id"]
    third = pg_session_factory()
    try:
        detail = _activate_in_session(third, user_id, draft_id)
        assert detail.status == "active"
        detail_again = _activate_in_session(third, user_id, draft_id)
        assert detail_again.status == "active"
    finally:
        third.close()
    verify = pg_session_factory()
    try:
        assert (
            _count(
                verify,
                Roadmap,
                Roadmap.user_id == user_id,
                Roadmap.career_role_id == backend_id,
                Roadmap.status == "active",
            )
            == 1
        )
    finally:
        verify.close()
