"""Subphase 3G-O PostgreSQL concurrency tests for roadmap and project mutations."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from threading import Barrier
from uuid import UUID

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

import app.services.project_service as project_service
import app.services.roadmap_engine as roadmap_engine
from app.api.v1.roadmaps import update_roadmap_status, update_task_status
from app.models.career import CareerRole, Skill
from app.models.portfolio import CareerPortfolio
from app.models.project import (
    ProjectEvidenceSubmission,
    ProjectMilestone,
    SkillEvidenceRecord,
    StudentProject,
)
from app.models.roadmap import (
    Roadmap,
    RoadmapAdaptationLog,
    RoadmapEvent,
    RoadmapItem,
    RoadmapPhase,
    RoadmapRevision,
)
from app.models.user import User
from app.schemas.project import (
    ProjectCreateRequest,
    ProjectEvidenceSubmitRequest,
    ProjectMilestoneCreate,
    ProjectMilestoneUpdateRequest,
    ProjectStatusUpdateRequest,
)
from app.schemas.roadmap import (
    RoadmapItemStatusUpdateRequest,
    RoadmapStatusUpdateRequest,
)
from app.services.project_service import (
    create_student_project,
    get_owned_project,
    submit_project_evidence,
    update_project_milestone,
    update_project_status,
)
from app.services.roadmap_adapt import adapt_roadmap_to_latest_evidence
from app.services.roadmap_engine import lock_roadmap_row

pytestmark = pytest.mark.postgres


def _create_user_role(db: Session, email: str) -> tuple[UUID, UUID]:
    user = User(email=email, hashed_password="test-hash", full_name="PostgreSQL Test User")
    db.add(user)
    db.commit()
    role = db.scalar(select(CareerRole).where(CareerRole.slug == "backend-developer"))
    assert role is not None
    return user.id, role.id


def _create_roadmap_with_tasks(
    db: Session,
    user_id: UUID,
    role_id: UUID,
    *,
    status: str = "active",
    pending_count: int = 1,
) -> dict:
    roadmap = Roadmap(
        user_id=user_id,
        career_role_id=role_id,
        title="3G-O Mutation Roadmap",
        description="Roadmap for mutation concurrency tests.",
        duration_weeks=12,
        weekly_learning_hours=10,
        status=status,
        generation_version=1,
    )
    db.add(roadmap)
    db.flush()

    phase = RoadmapPhase(
        roadmap_id=roadmap.id,
        phase_title="Phase 1",
        description="Concurrency phase",
        sequence_number=1,
        start_week=1,
        end_week=12,
        status="pending",
    )
    db.add(phase)
    db.flush()

    item_ids: list[UUID] = []
    for index in range(1, pending_count + 1):
        item = RoadmapItem(
            roadmap_phase_id=phase.id,
            title=f"Pending Task {index}",
            description="Pending task description",
            learning_objective="Test locking.",
            task_type="practice",
            estimated_hours=2.0,
            difficulty=2,
            sequence_number=index,
            status="pending",
        )
        db.add(item)
        db.flush()
        item_ids.append(item.id)

    db.commit()
    return {"roadmap_id": roadmap.id, "phase_id": phase.id, "item_ids": item_ids}


def _create_project(
    db: Session,
    user_id: UUID,
    role_id: UUID,
    *,
    title: str,
    milestone_count: int = 2,
    target_skill_slugs: list[str] | None = None,
) -> tuple[UUID, list[UUID]]:
    project = create_student_project(
        db,
        user_id,
        ProjectCreateRequest(
            career_role_id=role_id,
            title=title,
            description=f"{title} description with concrete verifiable scope.",
            start_immediately=True,
            target_skill_slugs=target_skill_slugs or [],
            milestones=[
                ProjectMilestoneCreate(
                    title=f"Milestone {index}",
                    description=f"Deliver milestone {index} with tests and notes.",
                    estimated_hours=3.0,
                )
                for index in range(1, milestone_count + 1)
            ],
        ),
    )
    return project.id, [milestone.id for milestone in project.milestones]


def _task_outcome(
    session_factory,
    user_id: UUID,
    item_id: UUID,
    status: str,
    *,
    skipped_reason: str | None = None,
) -> tuple[str, object, object | None]:
    session = session_factory()
    try:
        user = session.get(User, user_id)
        assert user is not None
        detail = update_task_status(
            item_id=item_id,
            payload=RoadmapItemStatusUpdateRequest(
                status=status,
                skipped_reason=skipped_reason,
            ),
            current_user=user,
            db=session,
        )
        return ("ok", detail.status, detail.completed_at)
    except HTTPException as exc:
        session.rollback()
        return ("http", exc.status_code, None)
    finally:
        session.close()


def _archive_outcome(
    session_factory,
    user_id: UUID,
    roadmap_id: UUID,
) -> tuple[str, object]:
    session = session_factory()
    try:
        user = session.get(User, user_id)
        assert user is not None
        detail = update_roadmap_status(
            roadmap_id=roadmap_id,
            payload=RoadmapStatusUpdateRequest(status="archived"),
            current_user=user,
            db=session,
        )
        return ("ok", detail.status)
    except HTTPException as exc:
        session.rollback()
        return ("http", exc.status_code)
    finally:
        session.close()


def _adapt_outcome(
    session_factory,
    user_id: UUID,
    roadmap_id: UUID,
    *,
    key: str,
) -> tuple[str, object]:
    session = session_factory()
    try:
        adapt_roadmap_to_latest_evidence(
            session,
            roadmap_id=roadmap_id,
            user_id=user_id,
            reason="3G-O concurrent adaptation",
            trigger_type="manual_adapt",
            new_weekly_learning_hours=8,
            idempotency_key=key,
        )
        return ("ok", "adapted")
    except HTTPException as exc:
        session.rollback()
        return ("http", exc.status_code)
    finally:
        session.close()


def _milestone_outcome(
    session_factory,
    user_id: UUID,
    milestone_id: UUID,
    status: str = "completed",
    *,
    notes: str | None = "Done.",
) -> tuple[str, object]:
    session = session_factory()
    try:
        update_project_milestone(
            session,
            milestone_id,
            user_id,
            ProjectMilestoneUpdateRequest(status=status, completion_notes=notes),
        )
        return ("ok", status)
    except HTTPException as exc:
        session.rollback()
        return ("http", exc.status_code)
    finally:
        session.close()


def _project_status_outcome(
    session_factory,
    user_id: UUID,
    project_id: UUID,
    status: str,
) -> tuple[str, object]:
    session = session_factory()
    try:
        project = update_project_status(
            session,
            project_id,
            user_id,
            ProjectStatusUpdateRequest(status=status),
        )
        return ("ok", project.status)
    except HTTPException as exc:
        session.rollback()
        return ("http", exc.status_code)
    finally:
        session.close()


def _evidence_outcome(
    session_factory,
    user_id: UUID,
    project_id: UUID,
    *,
    key: str,
) -> tuple[str, object]:
    session = session_factory()
    try:
        submission = submit_project_evidence(
            session,
            project_id,
            user_id,
            ProjectEvidenceSubmitRequest(
                submission_type="completion",
                repository_url="https://github.com/example/3go-concurrency",
                summary="Completed project with repository evidence for 3G-O concurrency.",
                idempotency_key=key,
            ),
            idempotency_key=key,
        )
        return ("ok", str(submission.id))
    except HTTPException as exc:
        session.rollback()
        return ("http", exc.status_code)
    finally:
        session.close()


def _count(db: Session, model, *criteria) -> int:
    stmt = select(func.count()).select_from(model)
    if criteria:
        stmt = stmt.where(*criteria)
    return int(db.scalar(stmt) or 0)


def test_concurrent_duplicate_task_completion_is_idempotent(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id = _create_user_role(pg_seeded_session, "pg_3go_task_complete@careeros.ai")
    created = _create_roadmap_with_tasks(pg_seeded_session, user_id, role_id)
    roadmap_id = created["roadmap_id"]
    item_id = created["item_ids"][0]
    barrier = Barrier(2)

    def worker() -> tuple[str, object, object | None]:
        barrier.wait(timeout=10)
        return _task_outcome(pg_session_factory, user_id, item_id, "completed")

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker) for _ in range(2)]
        results = [future.result(timeout=30) for future in futures]

    assert [kind for kind, _, _ in results] == ["ok", "ok"]
    assert [status for _, status, _ in results] == ["completed", "completed"]

    verify = pg_session_factory()
    try:
        item = verify.get(RoadmapItem, item_id)
        phase = verify.get(RoadmapPhase, created["phase_id"])
        roadmap = verify.get(Roadmap, roadmap_id)
        assert item is not None and item.status == "completed"
        assert item.completed_at is not None
        assert phase is not None and phase.status == "completed"
        assert roadmap is not None and roadmap.status == "active"
        assert _count(
            verify,
            RoadmapEvent,
            RoadmapEvent.roadmap_id == roadmap_id,
            RoadmapEvent.roadmap_item_id == item_id,
            RoadmapEvent.event_type == "task_completed",
        ) == 1
        original_completed_at = item.completed_at
    finally:
        verify.close()

    replay = _task_outcome(pg_session_factory, user_id, item_id, "completed")
    assert replay[0] == "ok" and replay[1] == "completed"
    verify = pg_session_factory()
    try:
        item = verify.get(RoadmapItem, item_id)
        assert item is not None and item.status == "completed"
        assert item.completed_at == original_completed_at
        assert _count(
            verify,
            RoadmapEvent,
            RoadmapEvent.roadmap_id == roadmap_id,
            RoadmapEvent.event_type == "task_completed",
        ) == 1
    finally:
        verify.close()


def test_concurrent_task_completion_and_skip_only_one_wins(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id = _create_user_role(pg_seeded_session, "pg_3go_task_race@careeros.ai")
    created = _create_roadmap_with_tasks(pg_seeded_session, user_id, role_id)
    roadmap_id = created["roadmap_id"]
    item_id = created["item_ids"][0]
    barrier = Barrier(2)

    def completion_worker() -> tuple[str, object, object | None]:
        barrier.wait(timeout=10)
        return _task_outcome(pg_session_factory, user_id, item_id, "completed")

    def skip_worker() -> tuple[str, object, object | None]:
        barrier.wait(timeout=10)
        return _task_outcome(
            pg_session_factory,
            user_id,
            item_id,
            "skipped",
            skipped_reason="Already known",
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        completion_future = pool.submit(completion_worker)
        skip_future = pool.submit(skip_worker)
        outcomes = [completion_future.result(timeout=30), skip_future.result(timeout=30)]

    assert sorted(kind for kind, _, _ in outcomes) == ["http", "ok"]
    assert [value for kind, value, _ in outcomes if kind == "http"] == [409]

    winner_status = next(value for kind, value, _ in outcomes if kind == "ok")
    verify = pg_session_factory()
    try:
        item = verify.get(RoadmapItem, item_id)
        phase = verify.get(RoadmapPhase, created["phase_id"])
        assert item is not None and item.status == winner_status
        assert phase is not None and phase.status == "completed"
        events = list(
            verify.scalars(
                select(RoadmapEvent).where(
                    RoadmapEvent.roadmap_id == roadmap_id,
                    RoadmapEvent.roadmap_item_id == item_id,
                )
            ).all()
        )
        assert len(events) == 1
        expected_event = "task_completed" if winner_status == "completed" else "task_skipped"
        assert events[0].event_type == expected_event
        if winner_status == "completed":
            assert item.completed_at is not None
            assert item.skipped_reason is None
        else:
            assert item.completed_at is None
            assert item.skipped_reason == "Already known"
    finally:
        verify.close()


def test_stale_task_session_after_lock_refreshes_completed_state(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id = _create_user_role(pg_seeded_session, "pg_3go_task_stale@careeros.ai")
    created = _create_roadmap_with_tasks(pg_seeded_session, user_id, role_id)
    roadmap_id = created["roadmap_id"]
    item_id = created["item_ids"][0]

    stale_session = pg_session_factory()
    update_session = pg_session_factory()
    try:
        stale_item = stale_session.get(RoadmapItem, item_id)
        assert stale_item is not None and stale_item.status == "pending"

        locked = lock_roadmap_row(update_session, roadmap_id=roadmap_id)
        assert locked is not None
        fresh_item = update_session.get(RoadmapItem, item_id)
        assert fresh_item is not None
        fresh_item.status = "completed"
        fresh_item.completed_at = datetime.now(timezone.utc)
        update_session.commit()

        user = stale_session.get(User, user_id)
        assert user is not None
        with pytest.raises(HTTPException) as exc_info:
            update_task_status(
                item_id=item_id,
                payload=RoadmapItemStatusUpdateRequest(
                    status="skipped",
                    skipped_reason="Stale session must not overwrite",
                ),
                current_user=user,
                db=stale_session,
            )
        assert exc_info.value.status_code == 409
    finally:
        stale_session.close()
        update_session.close()

    verify = pg_session_factory()
    try:
        item = verify.get(RoadmapItem, item_id)
        assert item is not None and item.status == "completed"
        assert item.skipped_reason is None
        assert _count(
            verify,
            RoadmapEvent,
            RoadmapEvent.roadmap_id == roadmap_id,
            RoadmapEvent.roadmap_item_id == item_id,
            RoadmapEvent.event_type == "task_skipped",
        ) == 0
    finally:
        verify.close()


def test_task_mutation_racing_with_adaptation_preserves_completed_task(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id = _create_user_role(pg_seeded_session, "pg_3go_task_adapt@careeros.ai")
    created = _create_roadmap_with_tasks(pg_seeded_session, user_id, role_id)
    roadmap_id = created["roadmap_id"]
    item_id = created["item_ids"][0]
    original_item = pg_seeded_session.get(RoadmapItem, item_id)
    assert original_item is not None
    original_title = original_item.title
    original_hours = original_item.estimated_hours
    barrier = Barrier(2)

    def task_worker() -> tuple[str, object, object | None]:
        barrier.wait(timeout=10)
        return _task_outcome(pg_session_factory, user_id, item_id, "completed")

    def adapt_worker() -> tuple[str, object]:
        barrier.wait(timeout=10)
        return _adapt_outcome(
            pg_session_factory,
            user_id,
            roadmap_id,
            key="3go-task-vs-adapt",
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        task_future = pool.submit(task_worker)
        adapt_future = pool.submit(adapt_worker)
        task_outcome = task_future.result(timeout=30)
        adapt_outcome = adapt_future.result(timeout=30)

    assert task_outcome[0] == "ok"
    assert adapt_outcome == ("ok", "adapted")

    verify = pg_session_factory()
    try:
        item = verify.get(RoadmapItem, item_id)
        roadmap = verify.get(Roadmap, roadmap_id)
        assert item is not None and item.status == "completed"
        assert item.completed_at is not None
        assert item.title == original_title
        assert item.estimated_hours == original_hours
        assert roadmap is not None and roadmap.status == "active"
        assert roadmap.weekly_learning_hours == 8
        assert _count(
            verify,
            RoadmapAdaptationLog,
            RoadmapAdaptationLog.roadmap_id == roadmap_id,
        ) == 1
        assert _count(
            verify,
            RoadmapRevision,
            RoadmapRevision.roadmap_id == roadmap_id,
        ) == 1
    finally:
        verify.close()


def test_task_mutation_racing_with_archival_never_mutates_archived_roadmap(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id = _create_user_role(pg_seeded_session, "pg_3go_task_archive@careeros.ai")
    created = _create_roadmap_with_tasks(pg_seeded_session, user_id, role_id)
    roadmap_id = created["roadmap_id"]
    item_id = created["item_ids"][0]
    barrier = Barrier(2)

    def task_worker() -> tuple[str, object, object | None]:
        barrier.wait(timeout=10)
        return _task_outcome(pg_session_factory, user_id, item_id, "completed")

    def archive_worker() -> tuple[str, object]:
        barrier.wait(timeout=10)
        return _archive_outcome(pg_session_factory, user_id, roadmap_id)

    with ThreadPoolExecutor(max_workers=2) as pool:
        task_future = pool.submit(task_worker)
        archive_future = pool.submit(archive_worker)
        task_outcome = task_future.result(timeout=30)
        archive_outcome = archive_future.result(timeout=30)

    assert archive_outcome == ("ok", "archived")
    assert task_outcome[0] in ("ok", "http")
    if task_outcome[0] == "http":
        assert task_outcome[1] == 409

    verify = pg_session_factory()
    try:
        roadmap = verify.get(Roadmap, roadmap_id)
        item = verify.get(RoadmapItem, item_id)
        assert roadmap is not None and roadmap.status == "archived"
        assert item is not None
        task_events = _count(
            verify,
            RoadmapEvent,
            RoadmapEvent.roadmap_id == roadmap_id,
            RoadmapEvent.roadmap_item_id == item_id,
        )
        if task_outcome[0] == "ok":
            assert item.status == "completed"
            assert item.completed_at is not None
            assert task_events == 1
        else:
            assert item.status == "pending"
            assert item.completed_at is None
            assert task_events == 0
    finally:
        verify.close()


def test_task_mutation_lock_timeout_returns_503_and_leaves_state_unchanged(
    pg_seeded_session: Session,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, role_id = _create_user_role(pg_seeded_session, "pg_3go_task_timeout@careeros.ai")
    created = _create_roadmap_with_tasks(pg_seeded_session, user_id, role_id)
    roadmap_id = created["roadmap_id"]
    item_id = created["item_ids"][0]

    monkeypatch.setattr(roadmap_engine, "ROADMAP_ROW_LOCK_TIMEOUT_MS", 150)
    holder = pg_session_factory()
    try:
        locked = lock_roadmap_row(holder, roadmap_id=roadmap_id)
        assert locked is not None
        outcome = _task_outcome(pg_session_factory, user_id, item_id, "completed")
        assert outcome[0] == "http" and outcome[1] == 503
    finally:
        holder.rollback()
        holder.close()

    verify = pg_session_factory()
    try:
        item = verify.get(RoadmapItem, item_id)
        assert item is not None and item.status == "pending"
        assert item.completed_at is None
        assert _count(
            verify,
            RoadmapEvent,
            RoadmapEvent.roadmap_id == roadmap_id,
            RoadmapEvent.roadmap_item_id == item_id,
        ) == 0
    finally:
        verify.close()


def test_concurrent_same_milestone_completion_is_idempotent(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id = _create_user_role(pg_seeded_session, "pg_3go_ms_same@careeros.ai")
    project_id, milestone_ids = _create_project(
        pg_seeded_session,
        user_id,
        role_id,
        title="3G-O Same Milestone Project",
    )
    milestone_id = milestone_ids[0]
    barrier = Barrier(2)

    def worker() -> tuple[str, object]:
        barrier.wait(timeout=10)
        return _milestone_outcome(pg_session_factory, user_id, milestone_id)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker) for _ in range(2)]
        outcomes = [future.result(timeout=30) for future in futures]

    assert outcomes == [("ok", "completed"), ("ok", "completed")]

    verify = pg_session_factory()
    try:
        project = verify.get(StudentProject, project_id)
        milestone = verify.get(ProjectMilestone, milestone_id)
        other = verify.get(ProjectMilestone, milestone_ids[1])
        assert project is not None and project.progress_pct == 50.0
        assert milestone is not None and milestone.status == "completed"
        assert milestone.completed_at is not None
        assert other is not None and other.status == "pending"
        original_completed_at = milestone.completed_at
    finally:
        verify.close()

    replay = _milestone_outcome(pg_session_factory, user_id, milestone_id)
    assert replay == ("ok", "completed")
    verify = pg_session_factory()
    try:
        milestone = verify.get(ProjectMilestone, milestone_id)
        assert milestone is not None and milestone.completed_at == original_completed_at
    finally:
        verify.close()


def test_concurrent_different_milestone_completions_preserve_progress(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id = _create_user_role(pg_seeded_session, "pg_3go_ms_diff@careeros.ai")
    project_id, milestone_ids = _create_project(
        pg_seeded_session,
        user_id,
        role_id,
        title="3G-O Different Milestones Project",
    )
    barrier = Barrier(2)

    def worker(milestone_id: UUID) -> tuple[str, object]:
        barrier.wait(timeout=10)
        return _milestone_outcome(pg_session_factory, user_id, milestone_id)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker, mid) for mid in milestone_ids]
        outcomes = [future.result(timeout=30) for future in futures]

    assert outcomes == [("ok", "completed"), ("ok", "completed")]

    verify = pg_session_factory()
    try:
        project = verify.get(StudentProject, project_id)
        milestones = list(
            verify.scalars(
                select(ProjectMilestone).where(
                    ProjectMilestone.student_project_id == project_id
                )
            ).all()
        )
        assert project is not None and project.status == "active"
        assert project.progress_pct == 100.0
        assert len(milestones) == 2
        assert all(m.status == "completed" for m in milestones)
        assert all(m.completed_at is not None for m in milestones)
    finally:
        verify.close()


def test_concurrent_milestone_completion_and_archive_are_consistent(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id = _create_user_role(pg_seeded_session, "pg_3go_ms_archive@careeros.ai")
    project_id, milestone_ids = _create_project(
        pg_seeded_session,
        user_id,
        role_id,
        title="3G-O Milestone Archive Project",
    )
    milestone_id = milestone_ids[0]
    barrier = Barrier(2)

    def milestone_worker() -> tuple[str, object]:
        barrier.wait(timeout=10)
        return _milestone_outcome(pg_session_factory, user_id, milestone_id)

    def archive_worker() -> tuple[str, object]:
        barrier.wait(timeout=10)
        return _project_status_outcome(pg_session_factory, user_id, project_id, "archived")

    with ThreadPoolExecutor(max_workers=2) as pool:
        milestone_future = pool.submit(milestone_worker)
        archive_future = pool.submit(archive_worker)
        milestone_outcome = milestone_future.result(timeout=30)
        archive_outcome = archive_future.result(timeout=30)

    assert archive_outcome == ("ok", "archived")
    assert milestone_outcome[0] in ("ok", "http")
    if milestone_outcome[0] == "http":
        assert milestone_outcome[1] == 409

    verify = pg_session_factory()
    try:
        project = verify.get(StudentProject, project_id)
        milestone = verify.get(ProjectMilestone, milestone_id)
        assert project is not None and project.status == "archived"
        assert milestone is not None
        if milestone_outcome[0] == "ok":
            assert milestone.status == "completed"
            assert project.progress_pct == 50.0
        else:
            assert milestone.status == "pending"
            assert milestone.completed_at is None
            assert project.progress_pct == 0.0
    finally:
        verify.close()


def test_milestone_mutation_racing_with_project_finalization_normalizes_state(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id = _create_user_role(pg_seeded_session, "pg_3go_finalize@careeros.ai")
    project_id, milestone_ids = _create_project(
        pg_seeded_session,
        user_id,
        role_id,
        title="3G-O Finalization Project",
    )
    update_project_status(
        pg_seeded_session,
        project_id,
        user_id,
        ProjectStatusUpdateRequest(status="submitted"),
    )
    now = datetime.now(timezone.utc)
    pg_seeded_session.add(
        ProjectEvidenceSubmission(
            student_project_id=project_id,
            user_id=user_id,
            submission_type="completion",
            repository_url="https://github.com/example/3go-finalize",
            summary="Verified completion evidence for finalization race test.",
            verification_status="verified",
            submitted_at=now,
            verified_at=now,
        )
    )
    pg_seeded_session.commit()
    milestone_id = milestone_ids[0]
    barrier = Barrier(2)

    def finalize_worker() -> tuple[str, object]:
        barrier.wait(timeout=10)
        return _project_status_outcome(pg_session_factory, user_id, project_id, "completed")

    def milestone_worker() -> tuple[str, object]:
        barrier.wait(timeout=10)
        return _milestone_outcome(pg_session_factory, user_id, milestone_id)

    with ThreadPoolExecutor(max_workers=2) as pool:
        finalize_future = pool.submit(finalize_worker)
        milestone_future = pool.submit(milestone_worker)
        finalize_outcome = finalize_future.result(timeout=30)
        milestone_outcome = milestone_future.result(timeout=30)

    assert finalize_outcome == ("ok", "completed")
    assert milestone_outcome == ("ok", "completed")

    verify = pg_session_factory()
    try:
        project = verify.get(StudentProject, project_id)
        milestones = list(
            verify.scalars(
                select(ProjectMilestone).where(
                    ProjectMilestone.student_project_id == project_id
                )
            ).all()
        )
        assert project is not None and project.status == "completed"
        assert project.progress_pct == 100.0
        assert project.completed_at is not None
        assert len(milestones) >= 2
        assert all(m.status == "completed" for m in milestones)
        assert all(m.completed_at is not None for m in milestones)
        assert _count(
            verify,
            ProjectEvidenceSubmission,
            ProjectEvidenceSubmission.student_project_id == project_id,
            ProjectEvidenceSubmission.submission_type == "completion",
        ) == 1
    finally:
        verify.close()


def test_concurrent_milestone_completion_and_completion_evidence_are_consistent(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id = _create_user_role(pg_seeded_session, "pg_3go_evidence_race@careeros.ai")
    project_id, milestone_ids = _create_project(
        pg_seeded_session,
        user_id,
        role_id,
        title="3G-O Evidence Milestone Race Project",
        milestone_count=4,
    )
    _milestone_outcome(pg_session_factory, user_id, milestone_ids[0])
    second_milestone = milestone_ids[1]
    barrier = Barrier(2)

    def evidence_worker() -> tuple[str, object]:
        barrier.wait(timeout=10)
        return _evidence_outcome(
            pg_session_factory,
            user_id,
            project_id,
            key="3go-milestone-evidence-race",
        )

    def milestone_worker() -> tuple[str, object]:
        barrier.wait(timeout=10)
        return _milestone_outcome(pg_session_factory, user_id, second_milestone)

    with ThreadPoolExecutor(max_workers=2) as pool:
        evidence_future = pool.submit(evidence_worker)
        milestone_future = pool.submit(milestone_worker)
        evidence_outcome = evidence_future.result(timeout=30)
        milestone_outcome = milestone_future.result(timeout=30)

    assert milestone_outcome == ("ok", "completed")
    assert evidence_outcome[0] in ("ok", "http")
    if evidence_outcome[0] == "http":
        assert evidence_outcome[1] == 422

    verify = pg_session_factory()
    try:
        project = verify.get(StudentProject, project_id)
        milestones = list(
            verify.scalars(
                select(ProjectMilestone).where(
                    ProjectMilestone.student_project_id == project_id
                )
            ).all()
        )
        submissions = _count(
            verify,
            ProjectEvidenceSubmission,
            ProjectEvidenceSubmission.student_project_id == project_id,
            ProjectEvidenceSubmission.submission_type == "completion",
        )
        assert project is not None
        if evidence_outcome[0] == "ok":
            assert submissions == 1
            assert project.status == "completed"
            assert project.progress_pct == 100.0
            assert len(milestones) == 4
            assert all(m.status == "completed" for m in milestones)
        else:
            assert submissions == 0
            assert project.status == "active"
            assert project.progress_pct == 50.0
            assert sum(1 for m in milestones if m.status == "completed") == 2
    finally:
        verify.close()


def test_concurrent_completion_evidence_syncs_passport_and_portfolio_once(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id = _create_user_role(pg_seeded_session, "pg_3go_evidence_sync@careeros.ai")
    _create_roadmap_with_tasks(pg_seeded_session, user_id, role_id)
    skills = list(
        pg_seeded_session.scalars(select(Skill).order_by(Skill.slug).limit(2)).all()
    )
    assert len(skills) == 2
    project_id, _ = _create_project(
        pg_seeded_session,
        user_id,
        role_id,
        title="3G-O Passport Portfolio Project",
        milestone_count=0,
        target_skill_slugs=[skill.slug for skill in skills],
    )
    pg_seeded_session.add(
        CareerPortfolio(
            user_id=user_id,
            headline="3G-O Concurrency Portfolio",
            cached_snapshot={},
        )
    )
    pg_seeded_session.commit()
    barrier = Barrier(2)

    def worker(index: int) -> tuple[str, object]:
        barrier.wait(timeout=10)
        return _evidence_outcome(
            pg_session_factory,
            user_id,
            project_id,
            key=f"3go-evidence-sync-{index}",
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker, index) for index in range(2)]
        outcomes = [future.result(timeout=30) for future in futures]

    assert sorted(kind for kind, _ in outcomes) == ["http", "ok"]
    assert [value for kind, value in outcomes if kind == "http"] == [409]

    verify = pg_session_factory()
    try:
        assert _count(
            verify,
            ProjectEvidenceSubmission,
            ProjectEvidenceSubmission.student_project_id == project_id,
            ProjectEvidenceSubmission.submission_type == "completion",
        ) == 1
        project = verify.get(StudentProject, project_id)
        assert project is not None and project.status == "completed"
        project_evidence = list(
            verify.scalars(
                select(SkillEvidenceRecord).where(
                    SkillEvidenceRecord.related_project_id == project_id,
                    SkillEvidenceRecord.evidence_source == "project_verified",
                )
            ).all()
        )
        assert len(project_evidence) == 2
        assert len({record.skill_id for record in project_evidence}) == 2
        assert _count(
            verify,
            RoadmapAdaptationLog,
            RoadmapAdaptationLog.trigger_type == "project_verified",
        ) == 1
        portfolio = verify.scalar(
            select(CareerPortfolio).where(CareerPortfolio.user_id == user_id)
        )
        assert portfolio is not None
        assert portfolio.last_synced_at is not None
        snapshot = portfolio.cached_snapshot or {}
        assert any(
            entry.get("title") == "3G-O Passport Portfolio Project"
            for entry in snapshot.get("completed_projects", [])
        )
    finally:
        verify.close()


def test_stale_project_session_after_lock_sees_archived_state(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id = _create_user_role(pg_seeded_session, "pg_3go_project_stale@careeros.ai")
    project_id, milestone_ids = _create_project(
        pg_seeded_session,
        user_id,
        role_id,
        title="3G-O Stale Project Session",
    )
    milestone_id = milestone_ids[0]

    stale_session = pg_session_factory()
    archive_session = pg_session_factory()
    try:
        stale_project = get_owned_project(stale_session, project_id, user_id)
        stale_milestone = stale_session.get(ProjectMilestone, milestone_id)
        assert stale_project.status == "active"
        assert stale_milestone is not None and stale_milestone.status == "pending"

        update_project_status(
            archive_session,
            project_id,
            user_id,
            ProjectStatusUpdateRequest(status="archived"),
        )

        with pytest.raises(HTTPException) as exc_info:
            update_project_milestone(
                stale_session,
                milestone_id,
                user_id,
                ProjectMilestoneUpdateRequest(status="completed", completion_notes="Stale write"),
            )
        assert exc_info.value.status_code == 409
    finally:
        stale_session.close()
        archive_session.close()

    verify = pg_session_factory()
    try:
        project = verify.get(StudentProject, project_id)
        milestone = verify.get(ProjectMilestone, milestone_id)
        assert project is not None and project.status == "archived"
        assert project.progress_pct == 0.0
        assert milestone is not None and milestone.status == "pending"
        assert milestone.completed_at is None
        assert milestone.completion_notes is None
    finally:
        verify.close()


def test_project_mutation_lock_timeout_returns_503_and_leaves_state_unchanged(
    pg_seeded_session: Session,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, role_id = _create_user_role(pg_seeded_session, "pg_3go_project_timeout@careeros.ai")
    project_id, milestone_ids = _create_project(
        pg_seeded_session,
        user_id,
        role_id,
        title="3G-O Project Timeout",
    )
    milestone_id = milestone_ids[0]

    monkeypatch.setattr(project_service, "PROJECT_MUTATION_LOCK_TIMEOUT_MS", 150)
    holder = pg_session_factory()
    try:
        locked = holder.scalar(
            select(StudentProject)
            .where(StudentProject.id == project_id)
            .with_for_update()
        )
        assert locked is not None
        outcome = _milestone_outcome(pg_session_factory, user_id, milestone_id)
        assert outcome == ("http", 503)
    finally:
        holder.rollback()
        holder.close()

    verify = pg_session_factory()
    try:
        project = verify.get(StudentProject, project_id)
        milestone = verify.get(ProjectMilestone, milestone_id)
        assert project is not None and project.status == "active"
        assert project.progress_pct == 0.0
        assert milestone is not None and milestone.status == "pending"
        assert milestone.completed_at is None
    finally:
        verify.close()
