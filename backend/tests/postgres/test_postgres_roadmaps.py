"""PostgreSQL locking, roadmap concurrency, idempotency, and savepoint tests."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import time
from threading import Barrier, Lock
from uuid import UUID

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

import app.api.v1.roadmaps as roadmaps_api
import app.services.roadmap_engine as roadmap_engine
from fastapi import HTTPException
from app.api.v1.roadmaps import adapt_roadmap, generate_roadmap, update_roadmap_status
from app.models.career import CareerRole, Skill
from app.models.interview import (
    MockInterviewAnswer,
    MockInterviewQuestion,
    MockInterviewSession,
)
from app.models.project import ProjectEvidenceSubmission, StudentProject
from app.models.roadmap import (
    Roadmap,
    RoadmapAdaptationLog,
    RoadmapEvent,
    RoadmapItem,
    RoadmapPhase,
    RoadmapResource,
    RoadmapRevision,
)
from app.models.user import User
from app.schemas.interview import (
    MockInterviewAnswerInput,
    MockInterviewCreateRequest,
    MockInterviewSubmitRequest,
)
from app.schemas.project import (
    ProjectCreateRequest,
    ProjectEvidenceSubmitRequest,
)
from app.schemas.roadmap import (
    RoadmapAdaptRequest,
    RoadmapGenerateRequest,
    RoadmapStatusUpdateRequest,
)
from app.services.interview_engine import (
    create_mock_interview_session,
    submit_and_evaluate_mock_interview,
)
from app.services.project_service import create_student_project, submit_project_evidence
from app.services.roadmap_adapt import (
    _load_locked_roadmap,
    adapt_roadmap_to_latest_evidence,
)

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


def _generate_in_session(pg_session_factory, user_id: UUID, payload, key: str) -> str:
    session = pg_session_factory()
    try:
        user = session.get(User, user_id)
        assert user is not None
        detail = generate_roadmap(
            payload=payload,
            current_user=user,
            db=session,
            idempotency_header=key,
        )
        return str(detail.id)
    finally:
        session.close()


def _generate_counts(db: Session) -> dict[str, int]:
    return {
        "roadmaps": _count(db, Roadmap),
        "phases": _count(db, RoadmapPhase),
        "items": _count(db, RoadmapItem),
        "resources": _count(db, RoadmapResource),
        "revisions": _count(db, RoadmapRevision),
        "events": _count(db, RoadmapEvent),
        "logs": _count(db, RoadmapAdaptationLog),
    }


def test_roadmap_row_lock_blocks_second_transaction(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id = _seed_user_and_role(pg_seeded_session, "pg_lock@careeros.ai")
    roadmap_id = _create_roadmap(pg_seeded_session, user_id, role_id)["roadmap_id"]

    session_a = pg_session_factory()
    session_b = pg_session_factory()
    try:
        locked = _load_locked_roadmap(session_a, roadmap_id=roadmap_id, user_id=user_id)
        assert locked.id == roadmap_id

        session_b.execute(text("SET lock_timeout = '300ms'"))
        with pytest.raises(OperationalError):
            session_b.scalar(
                select(Roadmap).where(Roadmap.id == roadmap_id).with_for_update()
            )
        session_b.rollback()
        session_a.rollback()

        acquired = session_b.scalar(
            select(Roadmap).where(Roadmap.id == roadmap_id).with_for_update()
        )
        assert acquired is not None
        session_b.rollback()
    finally:
        session_a.close()
        session_b.close()


def test_concurrent_roadmap_adaptation_serializes(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id = _seed_user_and_role(pg_seeded_session, "pg_adapt_race@careeros.ai")
    created = _create_roadmap(pg_seeded_session, user_id, role_id)
    roadmap_id = created["roadmap_id"]
    completed_item_id = created["completed_item_id"]
    skipped_item_id = created["skipped_item_id"]

    barrier = Barrier(2)

    def worker(index: int) -> str:
        session = pg_session_factory()
        try:
            barrier.wait(timeout=10)
            _, log = adapt_roadmap_to_latest_evidence(
                session,
                roadmap_id=roadmap_id,
                user_id=user_id,
                reason=f"Concurrent adaptation {index}",
                trigger_type="manual_adapt",
                new_weekly_learning_hours=8 + index,
                idempotency_key=f"concurrent-adapt-key-{index}",
            )
            return str(log.id)
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker, index) for index in range(2)]
        log_ids = [future.result(timeout=30) for future in futures]

    assert len(set(log_ids)) == 2

    verify = pg_session_factory()
    try:
        logs = list(
            verify.scalars(
                select(RoadmapAdaptationLog).where(
                    RoadmapAdaptationLog.roadmap_id == roadmap_id
                )
            ).all()
        )
        revisions = list(
            verify.scalars(
                select(RoadmapRevision).where(RoadmapRevision.roadmap_id == roadmap_id)
            ).all()
        )
        roadmap = verify.get(Roadmap, roadmap_id)
        completed = verify.get(RoadmapItem, completed_item_id)
        skipped = verify.get(RoadmapItem, skipped_item_id)

        assert len(logs) == 2
        assert len(revisions) == 2
        assert {rev.revision_number for rev in revisions} == {1, 2}
        assert roadmap is not None
        assert roadmap.generation_version == 3
        assert completed is not None and completed.status == "completed"
        assert skipped is not None and skipped.status == "skipped"
    finally:
        verify.close()


def test_concurrent_api_adaptation_refreshes_preloaded_roadmap(
    pg_seeded_session: Session,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, role_id = _seed_user_and_role(pg_seeded_session, "pg_adapt_preload@careeros.ai")
    created = _create_roadmap(pg_seeded_session, user_id, role_id)
    roadmap_id = created["roadmap_id"]
    completed_item_id = created["completed_item_id"]

    real_adapt = roadmaps_api.adapt_roadmap_to_latest_evidence
    preload_barrier = Barrier(2)

    def gated_adapt(*args, **kwargs):
        # Both API requests have already preloaded the roadmap through
        # _get_owned_roadmap when they reach this point.
        preload_barrier.wait(timeout=10)
        return real_adapt(*args, **kwargs)

    monkeypatch.setattr(roadmaps_api, "adapt_roadmap_to_latest_evidence", gated_adapt)

    def worker(index: int) -> float:
        session = pg_session_factory()
        try:
            user = session.get(User, user_id)
            assert user is not None
            detail = adapt_roadmap(
                roadmap_id=roadmap_id,
                payload=RoadmapAdaptRequest(
                    reason=f"Concurrent API adaptation {index}",
                    new_weekly_learning_hours=8 + index,
                ),
                current_user=user,
                db=session,
                idempotency_header=f"api-preload-key-{index}",
            )
            return detail.weekly_learning_hours
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker, index) for index in range(2)]
        weekly_values = [future.result(timeout=30) for future in futures]

    assert sorted(weekly_values) == [8.0, 9.0]

    verify = pg_session_factory()
    try:
        roadmap = verify.get(Roadmap, roadmap_id)
        assert roadmap is not None
        assert roadmap.generation_version == 3
        assert roadmap.weekly_learning_hours in (8, 9)

        logs = list(
            verify.scalars(
                select(RoadmapAdaptationLog)
                .where(RoadmapAdaptationLog.roadmap_id == roadmap_id)
                .order_by(RoadmapAdaptationLog.created_at)
            ).all()
        )
        assert len(logs) == 2

        revisions = list(
            verify.scalars(
                select(RoadmapRevision)
                .where(RoadmapRevision.roadmap_id == roadmap_id)
                .order_by(RoadmapRevision.revision_number)
            ).all()
        )
        assert [rev.revision_number for rev in revisions] == [1, 2]
        assert sorted(
            rev.updated_snapshot["weekly_learning_hours"] for rev in revisions
        ) == [8.0, 9.0]

        completed = verify.get(RoadmapItem, completed_item_id)
        assert completed is not None and completed.status == "completed"
    finally:
        verify.close()


def test_concurrent_same_idempotency_key_returns_one_adaptation(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id = _seed_user_and_role(pg_seeded_session, "pg_adapt_idem@careeros.ai")
    roadmap_id = _create_roadmap(pg_seeded_session, user_id, role_id)["roadmap_id"]
    barrier = Barrier(2)

    def worker(_: int) -> str:
        session = pg_session_factory()
        try:
            barrier.wait(timeout=10)
            _, log = adapt_roadmap_to_latest_evidence(
                session,
                roadmap_id=roadmap_id,
                user_id=user_id,
                reason="Concurrent same-key adaptation",
                trigger_type="manual_adapt",
                new_weekly_learning_hours=9,
                idempotency_key="same-adapt-key",
            )
            return str(log.id)
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker, index) for index in range(2)]
        log_ids = [future.result(timeout=30) for future in futures]

    assert len(set(log_ids)) == 1

    verify = pg_session_factory()
    try:
        logs = list(
            verify.scalars(
                select(RoadmapAdaptationLog).where(
                    RoadmapAdaptationLog.roadmap_id == roadmap_id,
                    RoadmapAdaptationLog.idempotency_key == "same-adapt-key",
                )
            ).all()
        )
        revisions = list(
            verify.scalars(
                select(RoadmapRevision).where(RoadmapRevision.roadmap_id == roadmap_id)
            ).all()
        )
        assert len(logs) == 1
        assert len(revisions) == 1
    finally:
        verify.close()


def test_concurrent_project_creation_idempotency(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id = _seed_user_and_role(pg_seeded_session, "pg_project_idem@careeros.ai")
    barrier = Barrier(2)
    payload = ProjectCreateRequest(
        career_role_id=role_id,
        title="Concurrent PostgreSQL Project",
        description="Project created concurrently in PostgreSQL tests.",
        idempotency_key="same-project-key",
    )

    def worker(_: int) -> str:
        session = pg_session_factory()
        try:
            barrier.wait(timeout=10)
            project = create_student_project(
                session,
                user_id,
                payload,
                idempotency_key="same-project-key",
            )
            return str(project.id)
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker, index) for index in range(2)]
        project_ids = [future.result(timeout=30) for future in futures]

    assert len(set(project_ids)) == 1

    verify = pg_session_factory()
    try:
        projects = list(
            verify.scalars(
                select(StudentProject).where(
                    StudentProject.user_id == user_id,
                    StudentProject.idempotency_key == "same-project-key",
                )
            ).all()
        )
        assert len(projects) == 1
    finally:
        verify.close()


def test_concurrent_evidence_idempotency(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id = _seed_user_and_role(pg_seeded_session, "pg_evidence_idem@careeros.ai")
    project = create_student_project(
        pg_seeded_session,
        user_id,
        ProjectCreateRequest(
            career_role_id=role_id,
            title="Evidence PostgreSQL Project",
            description="Project for concurrent evidence idempotency testing.",
        ),
    )
    project_id = project.id
    barrier = Barrier(2)
    payload = ProjectEvidenceSubmitRequest(
        submission_type="milestone",
        summary="Concurrent milestone evidence submitted during PostgreSQL test.",
        idempotency_key="same-evidence-key",
    )

    def worker(_: int) -> str:
        session = pg_session_factory()
        try:
            barrier.wait(timeout=10)
            submission = submit_project_evidence(
                session,
                project_id,
                user_id,
                payload,
                idempotency_key="same-evidence-key",
            )
            return str(submission.id)
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker, index) for index in range(2)]
        submission_ids = [future.result(timeout=30) for future in futures]

    assert len(set(submission_ids)) == 1

    verify = pg_session_factory()
    try:
        submissions = list(
            verify.scalars(
                select(ProjectEvidenceSubmission).where(
                    ProjectEvidenceSubmission.student_project_id == project_id,
                    ProjectEvidenceSubmission.idempotency_key == "same-evidence-key",
                )
            ).all()
        )
        assert len(submissions) == 1
    finally:
        verify.close()


def test_concurrent_interview_creation_idempotency(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id = _seed_user_and_role(pg_seeded_session, "pg_interview_idem@careeros.ai")
    barrier = Barrier(2)
    payload = MockInterviewCreateRequest(
        career_role_id=role_id,
        difficulty="standard",
        question_count=3,
        idempotency_key="same-interview-key",
    )

    def worker(_: int) -> str:
        session = pg_session_factory()
        try:
            barrier.wait(timeout=10)
            detail = create_mock_interview_session(
                session,
                user_id=user_id,
                payload=payload,
                idempotency_key="same-interview-key",
            )
            return str(detail.id)
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker, index) for index in range(2)]
        interview_ids = [future.result(timeout=30) for future in futures]

    assert len(set(interview_ids)) == 1

    verify = pg_session_factory()
    try:
        sessions = list(
            verify.scalars(
                select(MockInterviewSession).where(
                    MockInterviewSession.user_id == user_id,
                    MockInterviewSession.idempotency_key == "same-interview-key",
                )
            ).all()
        )
        assert len(sessions) == 1
        questions = list(
            verify.scalars(
                select(MockInterviewQuestion).where(
                    MockInterviewQuestion.session_id == sessions[0].id
                )
            ).all()
        )
        assert len(questions) == 3
    finally:
        verify.close()


def test_concurrent_roadmap_generation_idempotency(
    pg_seeded_session: Session,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, role_id = _seed_user_and_role(pg_seeded_session, "pg_generate_idem@careeros.ai")
    ai_calls: list[int] = []
    ai_lock = Lock()

    def fallback_personalise(**kwargs):
        with ai_lock:
            ai_calls.append(1)
        time.sleep(0.15)  # Widen the race window between AI call and persistence.
        return (
            "Deterministic roadmap motivation",
            {},
            {},
            {"provider": "test", "fallback_used": True},
        )

    monkeypatch.setattr(
        "app.services.roadmap_engine.personalise_roadmap_content",
        fallback_personalise,
    )

    barrier = Barrier(2)
    payload = _generation_payload(role_id, key="same-generation-key")

    def worker(_: int) -> str:
        session = pg_session_factory()
        try:
            user = session.get(User, user_id)
            assert user is not None
            barrier.wait(timeout=10)
            detail = generate_roadmap(
                payload=payload,
                current_user=user,
                db=session,
                idempotency_header="same-generation-key",
            )
            return str(detail.id)
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker, index) for index in range(2)]
        roadmap_ids = [future.result(timeout=30) for future in futures]

    assert len(set(roadmap_ids)) == 1
    assert len(ai_calls) == 1  # The losing request returns the winner before AI.

    verify = pg_session_factory()
    try:
        roadmaps = list(
            verify.scalars(
                select(Roadmap).where(
                    Roadmap.user_id == user_id,
                    Roadmap.idempotency_key == "same-generation-key",
                )
            ).all()
        )
        assert len(roadmaps) == 1
        roadmap = roadmaps[0]
        assert roadmap.status == "active"
        phase_ids = select(RoadmapPhase.id).where(RoadmapPhase.roadmap_id == roadmap.id)
        assert _count(verify, RoadmapPhase, RoadmapPhase.roadmap_id == roadmap.id) == 4
        assert _count(verify, RoadmapItem, RoadmapItem.roadmap_phase_id.in_(phase_ids)) > 0
        assert _count(verify, RoadmapRevision, RoadmapRevision.roadmap_id == roadmap.id) == 1
        assert _count(verify, RoadmapAdaptationLog, RoadmapAdaptationLog.roadmap_id == roadmap.id) == 1
        assert (
            _count(
                verify,
                RoadmapEvent,
                RoadmapEvent.roadmap_id == roadmap.id,
                RoadmapEvent.event_type == "roadmap_generated",
            )
            == 1
        )
        assert (
            _count(
                verify,
                RoadmapEvent,
                RoadmapEvent.roadmap_id == roadmap.id,
                RoadmapEvent.event_type == "roadmap_archived",
            )
            == 0
        )
    finally:
        verify.close()


def test_savepoint_keeps_interview_when_roadmap_adaptation_fails(
    pg_seeded_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, role_id = _seed_user_and_role(pg_seeded_session, "pg_savepoint_iv@careeros.ai")
    detail = create_mock_interview_session(
        pg_seeded_session,
        user_id=user_id,
        payload=MockInterviewCreateRequest(
            career_role_id=role_id,
            difficulty="standard",
            question_count=3,
        ),
    )
    answers = [
        MockInterviewAnswerInput(
            question_id=question["id"],
            answer_text="I would read the docs and implement a simple function.",
        )
        for question in detail.model_dump()["questions"]
    ]

    class FakeMeta:
        def to_dict(self) -> dict:
            return {"provider": "test", "fallback_used": True}

    def fake_invoke_structured_ai(
        *,
        system_prompt,
        user_payload,
        response_schema,
        fallback_factory,
    ):
        return fallback_factory(), FakeMeta()

    def fail_adaptation(*args, **kwargs):
        raise RuntimeError("simulated roadmap adaptation failure")

    monkeypatch.setattr(
        "app.services.interview_engine.invoke_structured_ai",
        fake_invoke_structured_ai,
    )
    monkeypatch.setattr(
        "app.services.roadmap_adapt.adapt_active_roadmaps_for_user",
        fail_adaptation,
    )

    evaluated = submit_and_evaluate_mock_interview(
        pg_seeded_session,
        session_id=detail.id,
        user_id=user_id,
        payload=MockInterviewSubmitRequest(answers=answers),
    )
    assert evaluated.status == "evaluated"

    pg_seeded_session.expire_all()
    session_row = pg_seeded_session.get(MockInterviewSession, detail.id)
    assert session_row is not None
    assert session_row.status == "evaluated"
    answer_count = len(
        pg_seeded_session.scalars(
            select(MockInterviewAnswer).where(
                MockInterviewAnswer.session_id == detail.id
            )
        ).all()
    )
    assert answer_count == 3


def test_concurrent_same_user_different_keys_keep_single_active_roadmap(
    pg_seeded_session: Session,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, role_id = _seed_user_and_role(
        pg_seeded_session, "pg_generate_diff_key@careeros.ai"
    )
    ai_calls: list[int] = []
    ai_lock = Lock()

    def fallback_personalise(**kwargs):
        with ai_lock:
            ai_calls.append(1)
        time.sleep(0.1)
        return (
            "Deterministic roadmap motivation",
            {},
            {},
            {"provider": "test", "fallback_used": True},
        )

    monkeypatch.setattr(
        "app.services.roadmap_engine.personalise_roadmap_content",
        fallback_personalise,
    )
    barrier = Barrier(2)
    keys = ["same-user-diff-key-a", "same-user-diff-key-b"]

    def worker(key: str) -> str:
        session = pg_session_factory()
        try:
            user = session.get(User, user_id)
            assert user is not None
            barrier.wait(timeout=10)
            detail = generate_roadmap(
                payload=_generation_payload(role_id, key=key),
                current_user=user,
                db=session,
                idempotency_header=key,
            )
            return str(detail.id)
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker, key) for key in keys]
        roadmap_ids = [future.result(timeout=30) for future in futures]

    assert len(set(roadmap_ids)) == 2
    assert len(ai_calls) == 2

    verify = pg_session_factory()
    try:
        roadmaps = list(
            verify.scalars(select(Roadmap).where(Roadmap.user_id == user_id)).all()
        )
        assert len(roadmaps) == 2
        active = [r for r in roadmaps if r.status == "active"]
        archived = [r for r in roadmaps if r.status == "archived"]
        assert len(active) == 1
        assert len(archived) == 1
        assert (
            _count(
                verify,
                RoadmapEvent,
                RoadmapEvent.roadmap_id == archived[0].id,
                RoadmapEvent.event_type == "roadmap_archived",
            )
            == 1
        )
        for rm in roadmaps:
            assert _count(verify, RoadmapPhase, RoadmapPhase.roadmap_id == rm.id) == 4
            assert _count(verify, RoadmapRevision, RoadmapRevision.roadmap_id == rm.id) == 1
            assert _count(verify, RoadmapAdaptationLog, RoadmapAdaptationLog.roadmap_id == rm.id) == 1
            assert (
                _count(
                    verify,
                    RoadmapEvent,
                    RoadmapEvent.roadmap_id == rm.id,
                    RoadmapEvent.event_type == "roadmap_generated",
                )
                == 1
            )
            phase_ids = select(RoadmapPhase.id).where(RoadmapPhase.roadmap_id == rm.id)
            phases = set(verify.scalars(phase_ids).all())
            assert len(phases) == 4
            items = list(
                verify.scalars(
                    select(RoadmapItem).where(RoadmapItem.roadmap_phase_id.in_(phases))
                ).all()
            )
            assert len(items) > 0
            assert all(item.roadmap_phase_id in phases for item in items)
    finally:
        verify.close()


def test_concurrent_generation_for_different_users_is_isolated_and_not_blocked(
    pg_seeded_session: Session,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    role = pg_seeded_session.scalar(
        select(CareerRole).where(CareerRole.slug == "backend-developer")
    )
    assert role is not None
    role_id = role.id
    user_a = _create_user(pg_seeded_session, "pg_generate_user_a@careeros.ai")
    user_b = _create_user(pg_seeded_session, "pg_generate_user_b@careeros.ai")
    inside_ai = Barrier(2)

    def overlapping_personalise(**kwargs):
        # Both users must enter AI personalization at the same time. A global
        # serialization lock would break this barrier.
        inside_ai.wait(timeout=5)
        return (
            "Deterministic roadmap motivation",
            {},
            {},
            {"provider": "test", "fallback_used": True},
        )

    monkeypatch.setattr(
        "app.services.roadmap_engine.personalise_roadmap_content",
        overlapping_personalise,
    )
    start = Barrier(2)
    shared_key = "shared-key-across-users"

    def worker(user_id: UUID) -> str:
        session = pg_session_factory()
        try:
            user = session.get(User, user_id)
            assert user is not None
            start.wait(timeout=10)
            detail = generate_roadmap(
                payload=_generation_payload(role_id, key=shared_key),
                current_user=user,
                db=session,
                idempotency_header=shared_key,
            )
            assert detail.user_id == user_id
            return str(detail.id)
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker, uid) for uid in (user_a, user_b)]
        ids = [future.result(timeout=30) for future in futures]

    assert len(set(ids)) == 2
    verify = pg_session_factory()
    try:
        rows = list(
            verify.scalars(
                select(Roadmap).where(Roadmap.idempotency_key == shared_key)
            ).all()
        )
        assert len(rows) == 2
        by_user = {row.user_id: row for row in rows}
        assert set(by_user) == {user_a, user_b}
        assert all(row.status == "active" for row in rows)
        for row in rows:
            assert _count(verify, RoadmapPhase, RoadmapPhase.roadmap_id == row.id) == 4
            assert _count(verify, RoadmapRevision, RoadmapRevision.roadmap_id == row.id) == 1
    finally:
        verify.close()


def test_idempotent_retry_after_success_returns_existing_without_duplicates(
    pg_seeded_session: Session,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, role_id = _seed_user_and_role(
        pg_seeded_session, "pg_generate_retry_success@careeros.ai"
    )
    ai_calls: list[int] = []

    def fallback_personalise(**kwargs):
        ai_calls.append(1)
        return (
            "Deterministic roadmap motivation",
            {},
            {},
            {"provider": "test", "fallback_used": True},
        )

    monkeypatch.setattr(
        "app.services.roadmap_engine.personalise_roadmap_content",
        fallback_personalise,
    )
    payload = _generation_payload(role_id, key="retry-success-key")
    first_id = _generate_in_session(pg_session_factory, user_id, payload, "retry-success-key")

    verify = pg_session_factory()
    try:
        counts_before = _generate_counts(verify)
    finally:
        verify.close()

    second_id = _generate_in_session(pg_session_factory, user_id, payload, "retry-success-key")
    assert second_id == first_id
    assert len(ai_calls) == 1

    verify = pg_session_factory()
    try:
        assert _generate_counts(verify) == counts_before
    finally:
        verify.close()


def test_failed_generation_rolls_back_archive_and_retry_reuses_key(
    pg_seeded_session: Session,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, role_id = _seed_user_and_role(
        pg_seeded_session, "pg_generate_failure_retry@careeros.ai"
    )
    baseline_id = _create_roadmap(pg_seeded_session, user_id, role_id)["roadmap_id"]
    verify = pg_session_factory()
    try:
        before = _generate_counts(verify)
    finally:
        verify.close()

    real_budget = roadmap_engine.enforce_roadmap_workload_budget
    state = {"fail": True}

    def flaky_budget(*args, **kwargs):
        if state["fail"]:
            raise RuntimeError("simulated failure during workload enforcement")
        return real_budget(*args, **kwargs)

    monkeypatch.setattr(roadmap_engine, "enforce_roadmap_workload_budget", flaky_budget)
    payload = _generation_payload(role_id, key="retry-after-failure-key")
    with pytest.raises(RuntimeError):
        _generate_in_session(
            pg_session_factory, user_id, payload, "retry-after-failure-key"
        )

    verify = pg_session_factory()
    try:
        assert _generate_counts(verify) == before
        existing = verify.get(Roadmap, baseline_id)
        assert existing is not None and existing.status == "active"
        assert (
            _count(
                verify,
                RoadmapEvent,
                RoadmapEvent.roadmap_id == baseline_id,
                RoadmapEvent.event_type == "roadmap_archived",
            )
            == 0
        )
        assert (
            verify.scalar(
                select(Roadmap).where(
                    Roadmap.user_id == user_id,
                    Roadmap.idempotency_key == "retry-after-failure-key",
                )
            )
            is None
        )
    finally:
        verify.close()

    state["fail"] = False
    new_id = _generate_in_session(
        pg_session_factory, user_id, payload, "retry-after-failure-key"
    )
    assert UUID(new_id) != baseline_id

    verify = pg_session_factory()
    try:
        new_rm = verify.get(Roadmap, UUID(new_id))
        assert new_rm is not None
        assert new_rm.status == "active"
        assert new_rm.idempotency_key == "retry-after-failure-key"
        old_rm = verify.get(Roadmap, baseline_id)
        assert old_rm is not None and old_rm.status == "archived"
        assert (
            _count(
                verify,
                RoadmapEvent,
                RoadmapEvent.roadmap_id == baseline_id,
                RoadmapEvent.event_type == "roadmap_archived",
            )
            == 1
        )
        assert _count(verify, RoadmapPhase, RoadmapPhase.roadmap_id == new_rm.id) == 4
        assert _count(verify, RoadmapRevision, RoadmapRevision.roadmap_id == new_rm.id) == 1
    finally:
        verify.close()


def test_transaction_failure_after_build_leaves_no_partial_records(
    pg_seeded_session: Session,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, role_id = _seed_user_and_role(
        pg_seeded_session, "pg_generate_partial_failure@careeros.ai"
    )
    real_revision = roadmap_engine.RoadmapRevision

    class FailingRevision:
        def __init__(self, *args, **kwargs):
            raise RuntimeError("simulated revision persistence failure")

    monkeypatch.setattr(roadmap_engine, "RoadmapRevision", FailingRevision)
    payload = _generation_payload(role_id, key="failure-after-build-key")
    with pytest.raises(RuntimeError):
        _generate_in_session(
            pg_session_factory, user_id, payload, "failure-after-build-key"
        )

    verify = pg_session_factory()
    try:
        assert _generate_counts(verify) == {
            "roadmaps": 0,
            "phases": 0,
            "items": 0,
            "resources": 0,
            "revisions": 0,
            "events": 0,
            "logs": 0,
        }
        assert (
            verify.scalar(
                select(Roadmap).where(
                    Roadmap.user_id == user_id,
                    Roadmap.idempotency_key == "failure-after-build-key",
                )
            )
            is None
        )
    finally:
        verify.close()

    monkeypatch.setattr(roadmap_engine, "RoadmapRevision", real_revision)
    new_id = _generate_in_session(
        pg_session_factory, user_id, payload, "failure-after-build-key"
    )
    verify = pg_session_factory()
    try:
        rm = verify.get(Roadmap, UUID(new_id))
        assert rm is not None and rm.idempotency_key == "failure-after-build-key"
        assert _count(verify, RoadmapPhase, RoadmapPhase.roadmap_id == rm.id) == 4
        assert _count(verify, RoadmapRevision, RoadmapRevision.roadmap_id == rm.id) == 1
    finally:
        verify.close()


def test_ai_personalization_failure_uses_deterministic_fallback(
    pg_seeded_session: Session,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, role_id = _seed_user_and_role(
        pg_seeded_session, "pg_generate_ai_fallback@careeros.ai"
    )
    from app.services.ai_provider import AIInvocationMetadata

    def fake_invoke_structured_ai(
        *,
        system_prompt,
        user_payload,
        response_schema,
        fallback_factory,
        max_retries=None,
    ):
        return fallback_factory(), AIInvocationMetadata(
            provider="test",
            model="deterministic",
            fallback_used=True,
            attempts=1,
            latency_ms=0,
            token_usage=None,
        )

    monkeypatch.setattr(
        "app.services.roadmap_ai.invoke_structured_ai",
        fake_invoke_structured_ai,
    )

    session = pg_session_factory()
    try:
        user = session.get(User, user_id)
        assert user is not None
        detail = generate_roadmap(
            payload=_generation_payload(role_id, key="ai-fallback-key"),
            current_user=user,
            db=session,
            idempotency_header="ai-fallback-key",
        )
        assert detail.generation_method == "deterministic"
        assert detail.ai_metadata["fallback_used"] is True
        assert len(detail.phases) == 4
        assert detail.stats.weekly_workload_hours <= 10.0
        assert detail.stats.is_overloaded is False
        all_items = [it for ph in detail.phases for it in ph.items]
        assert any(it.task_type == "project" for it in all_items)
        assert any(it.task_type == "assessment" for it in all_items)
    finally:
        session.close()


def test_ai_personalization_exception_rolls_back_and_key_can_retry(
    pg_seeded_session: Session,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, role_id = _seed_user_and_role(
        pg_seeded_session, "pg_generate_ai_exception@careeros.ai"
    )
    baseline_id = _create_roadmap(pg_seeded_session, user_id, role_id)["roadmap_id"]
    verify = pg_session_factory()
    try:
        before = _generate_counts(verify)
    finally:
        verify.close()

    real_personalise = roadmap_engine.personalise_roadmap_content

    def fail_personalise(**kwargs):
        raise RuntimeError("simulated AI personalization failure")

    monkeypatch.setattr(roadmap_engine, "personalise_roadmap_content", fail_personalise)
    payload = _generation_payload(role_id, key="ai-exception-key")
    with pytest.raises(RuntimeError):
        _generate_in_session(pg_session_factory, user_id, payload, "ai-exception-key")

    verify = pg_session_factory()
    try:
        assert _generate_counts(verify) == before
        old_rm = verify.get(Roadmap, baseline_id)
        assert old_rm is not None and old_rm.status == "active"
        assert (
            _count(
                verify,
                RoadmapEvent,
                RoadmapEvent.roadmap_id == baseline_id,
                RoadmapEvent.event_type == "roadmap_archived",
            )
            == 0
        )
    finally:
        verify.close()

    monkeypatch.setattr(roadmap_engine, "personalise_roadmap_content", real_personalise)
    new_id = _generate_in_session(pg_session_factory, user_id, payload, "ai-exception-key")
    verify = pg_session_factory()
    try:
        new_rm = verify.get(Roadmap, UUID(new_id))
        assert new_rm is not None and new_rm.idempotency_key == "ai-exception-key"
        assert new_rm.status == "active"
        old_rm = verify.get(Roadmap, baseline_id)
        assert old_rm is not None and old_rm.status == "archived"
    finally:
        verify.close()


def test_postgres_generation_guardrail_and_adaptation_regression(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id = _seed_user_and_role(
        pg_seeded_session, "pg_generate_guardrail@careeros.ai"
    )
    payload = RoadmapGenerateRequest(
        career_role_id=role_id,
        weekly_learning_hours=3,
        target_timeline_weeks=6,
        idempotency_key="guardrail-key",
    )
    session = pg_session_factory()
    try:
        user = session.get(User, user_id)
        assert user is not None
        detail = generate_roadmap(
            payload=payload,
            current_user=user,
            db=session,
            idempotency_header="guardrail-key",
        )
        assert detail.stats.remaining_hours <= 3 * 6
        assert detail.stats.weekly_workload_hours <= 3.0
        assert detail.stats.is_overloaded is False
        snapshot = detail.revisions[0].updated_snapshot
        assert snapshot["scheduling_constraint"]["has_constraint"] is True
        assert len(snapshot["deferred_tasks"]) >= 1
        roadmap_id = detail.id
    finally:
        session.close()

    session = pg_session_factory()
    try:
        phases = list(
            session.scalars(
                select(RoadmapPhase)
                .where(RoadmapPhase.roadmap_id == roadmap_id)
                .order_by(RoadmapPhase.sequence_number)
            ).all()
        )
        first_items = list(
            session.scalars(
                select(RoadmapItem)
                .where(RoadmapItem.roadmap_phase_id == phases[0].id)
                .order_by(RoadmapItem.sequence_number)
            ).all()
        )
        completed_id = first_items[0].id
        skipped_id = first_items[1].id
        first_items[0].status = "completed"
        first_items[0].completed_at = datetime.now(timezone.utc)
        first_items[1].status = "skipped"
        first_items[1].skipped_reason = "Already known"
        session.commit()
    finally:
        session.close()

    session = pg_session_factory()
    try:
        adapted, log = adapt_roadmap_to_latest_evidence(
            session,
            roadmap_id=roadmap_id,
            user_id=user_id,
            reason="Regression adaptation",
            trigger_type="manual_adapt",
            new_weekly_learning_hours=2,
            new_target_timeline_weeks=4,
            idempotency_key="guardrail-adapt-key",
        )
        assert adapted.weekly_learning_hours == 2
        assert adapted.duration_weeks == 4
        phases = list(
            session.scalars(
                select(RoadmapPhase).where(RoadmapPhase.roadmap_id == roadmap_id)
            ).all()
        )
        items = list(
            session.scalars(
                select(RoadmapItem).where(
                    RoadmapItem.roadmap_phase_id.in_([p.id for p in phases])
                )
            ).all()
        )
        remaining = sum(
            i.estimated_hours for i in items if i.status in ("pending", "in_progress")
        )
        assert remaining <= 8.0 + 1e-6
        by_id = {i.id: i for i in items}
        assert by_id[completed_id].status == "completed"
        assert by_id[skipped_id].status == "skipped"
        assert log.trigger_type == "manual_adapt"
    finally:
        session.close()
