"""PostgreSQL roadmap activation concurrency and lifecycle integrity tests."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import time
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

import app.api.v1.roadmaps as roadmaps_api
import app.services.roadmap_engine as roadmap_engine
from app.api.v1.roadmaps import generate_roadmap, update_roadmap_status
from app.models.career import CareerRole
from app.models.roadmap import (
    Roadmap,
    RoadmapEvent,
    RoadmapItem,
    RoadmapPhase,
)
from app.models.user import User
from app.schemas.roadmap import RoadmapGenerateRequest, RoadmapStatusUpdateRequest

pytestmark = pytest.mark.postgres


def _create_user(db: Session, email: str) -> UUID:
    user = User(email=email, hashed_password="test-hash", full_name="PostgreSQL Test User")
    db.add(user)
    db.commit()
    return user.id


def _create_roadmap(
    db: Session,
    user_id: UUID,
    role_id: UUID,
    *,
    key_prefix: str = "rm",
    status: str = "active",
) -> dict:
    roadmap = Roadmap(
        user_id=user_id,
        career_role_id=role_id,
        title=f"{key_prefix} PostgreSQL Roadmap",
        description="Roadmap for PostgreSQL integration tests.",
        duration_weeks=12,
        weekly_learning_hours=10,
        status=status,
        generation_version=1,
    )
    db.add(roadmap)
    db.flush()

    completed_item_id = None
    skipped_item_id = None
    for seq in range(1, 5):
        phase = RoadmapPhase(
            roadmap_id=roadmap.id,
            phase_title=f"Phase {seq}",
            description=f"Phase {seq} description",
            sequence_number=seq,
            start_week=(seq - 1) * 3 + 1,
            end_week=seq * 3,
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
                    title=f"Pending Task {seq}",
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


def _seed_user_and_role(db: Session, email: str) -> tuple[UUID, UUID]:
    role = db.scalar(select(CareerRole).where(CareerRole.slug == "backend-developer"))
    assert role is not None
    return _create_user(db, email), role.id


def _count(db: Session, model, *criteria) -> int:
    stmt = select(func.count()).select_from(model)
    if criteria:
        stmt = stmt.where(*criteria)
    return int(db.scalar(stmt) or 0)


def _generation_payload(role_id: UUID, *, key: str | None = None) -> RoadmapGenerateRequest:
    return RoadmapGenerateRequest(
        career_role_id=role_id,
        weekly_learning_hours=10,
        target_timeline_weeks=12,
        idempotency_key=key,
    )


def _activate_in_session(
    pg_session_factory,
    user_id: UUID,
    roadmap_id: UUID,
    target: str = "active",
):
    session = pg_session_factory()
    try:
        user = session.get(User, user_id)
        assert user is not None
        return update_roadmap_status(
            roadmap_id=roadmap_id,
            payload=RoadmapStatusUpdateRequest(status=target),
            current_user=user,
            db=session,
        )
    finally:
        session.close()


def _activate_outcome(
    pg_session_factory, user_id: UUID, roadmap_id: UUID, target: str = "active"
) -> tuple[str, object]:
    try:
        detail = _activate_in_session(pg_session_factory, user_id, roadmap_id, target)
        return ("ok", detail.status)
    except HTTPException as exc:
        return ("error", exc.status_code)


def _status_change_count(
    db: Session,
    roadmap_id: UUID,
    from_status: str | None = None,
    to_status: str | None = None,
) -> int:
    rows = list(
        db.scalars(
            select(RoadmapEvent).where(
                RoadmapEvent.roadmap_id == roadmap_id,
                RoadmapEvent.event_type == "roadmap_status_changed",
            )
        ).all()
    )
    return sum(
        1
        for row in rows
        if (from_status is None or row.event_metadata.get("from") == from_status)
        and (to_status is None or row.event_metadata.get("to") == to_status)
    )


def test_activation_succeeds_without_conflict_and_preserves_lifecycle(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id = _seed_user_and_role(pg_seeded_session, "pg_activate_ok@careeros.ai")
    draft = _create_roadmap(
        pg_seeded_session, user_id, role_id, key_prefix="draft", status="draft"
    )
    draft_id = draft["roadmap_id"]
    detail = _activate_in_session(pg_session_factory, user_id, draft_id)

    assert detail.status == "active"
    verify = pg_session_factory()
    try:
        row = verify.get(Roadmap, draft_id)
        assert row is not None and row.status == "active"
        assert _status_change_count(verify, draft_id, "draft", "active") == 1
        # Completed and skipped task history is untouched by activation.
        completed = verify.get(RoadmapItem, draft["completed_item_id"])
        skipped = verify.get(RoadmapItem, draft["skipped_item_id"])
        assert completed is not None and completed.status == "completed"
        assert skipped is not None and skipped.status == "skipped"
    finally:
        verify.close()

    # Existing transition validation remains enforced.
    invalid = _create_roadmap(
        pg_seeded_session, user_id, role_id, key_prefix="invalid", status="draft"
    )
    outcome = _activate_outcome(
        pg_session_factory, user_id, invalid["roadmap_id"], "completed"
    )
    assert outcome == ("error", 409)


def test_activation_conflicts_when_another_same_role_roadmap_is_active(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id = _seed_user_and_role(pg_seeded_session, "pg_activate_conflict@careeros.ai")
    active_id = _create_roadmap(pg_seeded_session, user_id, role_id, status="active")["roadmap_id"]
    archived_id = _create_roadmap(
        pg_seeded_session, user_id, role_id, status="archived"
    )["roadmap_id"]

    with pytest.raises(HTTPException) as exc_info:
        _activate_in_session(pg_session_factory, user_id, archived_id)
    assert exc_info.value.status_code == 409

    verify = pg_session_factory()
    try:
        active_row = verify.get(Roadmap, active_id)
        archived_row = verify.get(Roadmap, archived_id)
        assert active_row is not None and active_row.status == "active"
        assert archived_row is not None and archived_row.status == "archived"
        assert _status_change_count(verify, archived_id) == 0
        active_count = _count(
            verify,
            Roadmap,
            Roadmap.user_id == user_id,
            Roadmap.career_role_id == role_id,
            Roadmap.status == "active",
        )
        assert active_count == 1
    finally:
        verify.close()


def test_concurrent_activation_of_two_same_role_roadmaps_keeps_single_active(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id = _seed_user_and_role(pg_seeded_session, "pg_activate_race@careeros.ai")
    roadmap_ids = [
        _create_roadmap(
            pg_seeded_session, user_id, role_id, key_prefix=f"race{idx}", status="draft"
        )["roadmap_id"]
        for idx in range(2)
    ]
    barrier = Barrier(2)

    def worker(roadmap_id: UUID) -> tuple[str, object]:
        barrier.wait(timeout=10)
        return _activate_outcome(pg_session_factory, user_id, roadmap_id)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker, rid) for rid in roadmap_ids]
        outcomes = [future.result(timeout=30) for future in futures]

    assert outcomes.count(("ok", "active")) == 1
    assert outcomes.count(("error", 409)) == 1

    verify = pg_session_factory()
    try:
        rows = list(
            verify.scalars(select(Roadmap).where(Roadmap.id.in_(roadmap_ids))).all()
        )
        active = [row for row in rows if row.status == "active"]
        drafts = [row for row in rows if row.status == "draft"]
        assert len(active) == 1
        assert len(drafts) == 1
        assert _status_change_count(verify, active[0].id, "draft", "active") == 1
        assert _status_change_count(verify, drafts[0].id) == 0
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


def test_concurrent_activation_versus_generation_keeps_single_active(
    pg_seeded_session: Session,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, role_id = _seed_user_and_role(pg_seeded_session, "pg_activate_generate@careeros.ai")
    draft_id = _create_roadmap(
        pg_seeded_session, user_id, role_id, key_prefix="draft", status="draft"
    )["roadmap_id"]

    def slow_personalise(**kwargs):
        time.sleep(0.15)
        return (
            "Deterministic roadmap motivation",
            {},
            {},
            {"provider": "test", "fallback_used": True},
        )

    monkeypatch.setattr(
        "app.services.roadmap_engine.personalise_roadmap_content",
        slow_personalise,
    )
    barrier = Barrier(2)
    generation_key = "activate-vs-generate-key"

    def activate_worker() -> tuple[str, object]:
        barrier.wait(timeout=10)
        return _activate_outcome(pg_session_factory, user_id, draft_id)

    def generate_worker() -> str:
        session = pg_session_factory()
        try:
            user = session.get(User, user_id)
            assert user is not None
            barrier.wait(timeout=10)
            detail = generate_roadmap(
                payload=_generation_payload(role_id, key=generation_key),
                current_user=user,
                db=session,
                idempotency_header=generation_key,
            )
            return str(detail.id)
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        activate_future = pool.submit(activate_worker)
        generate_future = pool.submit(generate_worker)
        activation_outcome = activate_future.result(timeout=30)
        generated_id = UUID(generate_future.result(timeout=30))

    assert activation_outcome in (("ok", "active"), ("error", 409))

    verify = pg_session_factory()
    try:
        rows = list(
            verify.scalars(
                select(Roadmap).where(
                    Roadmap.user_id == user_id,
                    Roadmap.career_role_id == role_id,
                )
            ).all()
        )
        assert len(rows) == 2
        active = [row for row in rows if row.status == "active"]
        assert len(active) == 1
        generated = verify.get(Roadmap, generated_id)
        assert generated is not None
        draft_row = verify.get(Roadmap, draft_id)
        assert draft_row is not None
        if activation_outcome == ("ok", "active"):
            # Activation won the lock first, then generation archived it.
            assert active[0].id == generated.id
            assert draft_row.status == "archived"
            assert (
                _count(
                    verify,
                    RoadmapEvent,
                    RoadmapEvent.roadmap_id == draft_id,
                    RoadmapEvent.event_type == "roadmap_archived",
                )
                == 1
            )
            assert _status_change_count(verify, draft_id, "draft", "active") == 1
        else:
            # Generation won the lock first, so activation saw the active conflict.
            assert active[0].id == generated.id
            assert draft_row.status == "draft"
            assert _status_change_count(verify, draft_id) == 0
    finally:
        verify.close()


def test_activation_for_different_users_does_not_block(
    pg_seeded_session: Session,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    role = pg_seeded_session.scalar(
        select(CareerRole).where(CareerRole.slug == "backend-developer")
    )
    assert role is not None
    role_id = role.id
    user_a = _create_user(pg_seeded_session, "pg_activate_user_a@careeros.ai")
    user_b = _create_user(pg_seeded_session, "pg_activate_user_b@careeros.ai")
    draft_a = _create_roadmap(
        pg_seeded_session, user_a, role_id, key_prefix="user-a", status="draft"
    )["roadmap_id"]
    draft_b = _create_roadmap(
        pg_seeded_session, user_b, role_id, key_prefix="user-b", status="draft"
    )["roadmap_id"]

    monkeypatch.setattr(roadmap_engine, "ROADMAP_LOCK_TIMEOUT_MS", 250)
    holder = pg_session_factory()
    lock_cm = roadmap_engine.roadmap_generation_lock(holder, user_id=user_a)
    lock_cm.__enter__()
    try:
        detail = _activate_in_session(pg_session_factory, user_b, draft_b)
        assert detail.status == "active"
    finally:
        holder.rollback()
        lock_cm.__exit__(None, None, None)
        holder.close()

    verify = pg_session_factory()
    try:
        row_a = verify.get(Roadmap, draft_a)
        row_b = verify.get(Roadmap, draft_b)
        assert row_a is not None and row_a.status == "draft"
        assert row_b is not None and row_b.status == "active"
    finally:
        verify.close()


def test_activation_allows_different_career_roles_for_same_user(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id = _seed_user_and_role(pg_seeded_session, "pg_activate_roles@careeros.ai")
    other_role = pg_seeded_session.scalar(
        select(CareerRole).where(CareerRole.slug == "full-stack-developer")
    )
    assert other_role is not None
    assert other_role.id != role_id
    active_id = _create_roadmap(pg_seeded_session, user_id, role_id, status="active")["roadmap_id"]
    other_draft_id = _create_roadmap(
        pg_seeded_session, user_id, other_role.id, key_prefix="other", status="draft"
    )["roadmap_id"]

    detail = _activate_in_session(pg_session_factory, user_id, other_draft_id)
    assert detail.status == "active"

    verify = pg_session_factory()
    try:
        first = verify.get(Roadmap, active_id)
        second = verify.get(Roadmap, other_draft_id)
        assert first is not None and first.status == "active"
        assert second is not None and second.status == "active"
    finally:
        verify.close()


def test_activation_enforces_ownership_and_cross_user_isolation(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    role = pg_seeded_session.scalar(
        select(CareerRole).where(CareerRole.slug == "backend-developer")
    )
    assert role is not None
    user_a = _create_user(pg_seeded_session, "pg_activate_owner_a@careeros.ai")
    user_b = _create_user(pg_seeded_session, "pg_activate_owner_b@careeros.ai")
    draft_id = _create_roadmap(
        pg_seeded_session, user_a, role.id, key_prefix="owned", status="draft"
    )["roadmap_id"]

    with pytest.raises(HTTPException) as forbidden:
        _activate_in_session(pg_session_factory, user_b, draft_id)
    assert forbidden.value.status_code == 403

    with pytest.raises(HTTPException) as missing:
        _activate_in_session(pg_session_factory, user_a, uuid4())
    assert missing.value.status_code == 404

    verify = pg_session_factory()
    try:
        row = verify.get(Roadmap, draft_id)
        assert row is not None and row.status == "draft"
        assert _status_change_count(verify, draft_id) == 0
    finally:
        verify.close()


def test_activation_lock_timeout_returns_503_and_retry_succeeds(
    pg_seeded_session: Session,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, role_id = _seed_user_and_role(pg_seeded_session, "pg_activate_timeout@careeros.ai")
    draft_id = _create_roadmap(
        pg_seeded_session, user_id, role_id, key_prefix="timeout", status="draft"
    )["roadmap_id"]

    monkeypatch.setattr(roadmap_engine, "ROADMAP_LOCK_TIMEOUT_MS", 200)
    holder = pg_session_factory()
    lock_cm = roadmap_engine.roadmap_generation_lock(holder, user_id=user_id)
    lock_cm.__enter__()
    try:
        session_b = pg_session_factory()
        try:
            user = session_b.get(User, user_id)
            assert user is not None
            with pytest.raises(HTTPException) as exc_info:
                update_roadmap_status(
                    roadmap_id=draft_id,
                    payload=RoadmapStatusUpdateRequest(status="active"),
                    current_user=user,
                    db=session_b,
                )
            assert exc_info.value.status_code == 503
            detail_text = str(exc_info.value.detail)
            assert "pg_" not in detail_text
            assert "SQL" not in detail_text
            # The failed lock acquisition rolled back and left the session usable.
            assert session_b.execute(text("SELECT 1")).scalar_one() == 1
        finally:
            session_b.close()
    finally:
        holder.rollback()
        lock_cm.__exit__(None, None, None)
        holder.close()

    verify = pg_session_factory()
    try:
        row = verify.get(Roadmap, draft_id)
        assert row is not None and row.status == "draft"
        assert _status_change_count(verify, draft_id) == 0
    finally:
        verify.close()

    detail = _activate_in_session(pg_session_factory, user_id, draft_id)
    assert detail.status == "active"


def test_failed_activation_leaves_no_partial_status_or_events(
    pg_seeded_session: Session,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, role_id = _seed_user_and_role(pg_seeded_session, "pg_activate_failure@careeros.ai")
    draft_id = _create_roadmap(
        pg_seeded_session, user_id, role_id, key_prefix="fail", status="draft"
    )["roadmap_id"]

    verify = pg_session_factory()
    try:
        row_before = verify.get(Roadmap, draft_id)
        assert row_before is not None
        before_updated_at = row_before.updated_at
        before_events = _count(verify, RoadmapEvent)
    finally:
        verify.close()

    real_event = roadmaps_api.RoadmapEvent

    class FailingEvent:
        def __init__(self, *args, **kwargs):
            raise RuntimeError("simulated lifecycle event failure")

    monkeypatch.setattr(roadmaps_api, "RoadmapEvent", FailingEvent)
    with pytest.raises(RuntimeError):
        _activate_in_session(pg_session_factory, user_id, draft_id)

    verify = pg_session_factory()
    try:
        row_after = verify.get(Roadmap, draft_id)
        assert row_after is not None and row_after.status == "draft"
        assert row_after.updated_at == before_updated_at
        assert _count(verify, RoadmapEvent) == before_events
        assert _status_change_count(verify, draft_id) == 0
    finally:
        verify.close()

    monkeypatch.setattr(roadmaps_api, "RoadmapEvent", real_event)
    detail = _activate_in_session(pg_session_factory, user_id, draft_id)
    assert detail.status == "active"
