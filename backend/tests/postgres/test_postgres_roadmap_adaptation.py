"""PostgreSQL roadmap adaptation lifecycle concurrency and transaction tests."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

import app.api.v1.assessments as assessments_api
import app.services.roadmap_adapt as roadmap_adapt_module
import app.services.roadmap_engine as roadmap_engine
from app.api.v1.roadmaps import adapt_roadmap, generate_roadmap, update_roadmap_status
from app.models.assessment import Assessment, AssessmentAttempt, AssessmentQuestion
from app.models.career import CareerRole, Skill
from app.models.project import ProjectEvidenceSubmission, StudentProject
from app.models.roadmap import (
    Roadmap,
    RoadmapAdaptationLog,
    RoadmapEvent,
    RoadmapItem,
    RoadmapPhase,
    RoadmapRevision,
)
from app.models.user import User
from app.schemas.assessment import AnswerSubmissionItem, AssessmentSubmitRequest
from app.schemas.interview import (
    MockInterviewAnswerInput,
    MockInterviewCreateRequest,
    MockInterviewSubmitRequest,
)
from app.schemas.project import ProjectCreateRequest, ProjectEvidenceSubmitRequest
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
from app.services.roadmap_adapt import adapt_roadmap_to_latest_evidence
from app.services.roadmap_engine import RoadmapLockTimeoutError

pytestmark = pytest.mark.postgres


def _create_user(db: Session, email: str) -> UUID:
    user = User(email=email, hashed_password="test-hash", full_name="PostgreSQL Adapt User")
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
) -> dict:
    roadmap = Roadmap(
        user_id=user_id,
        career_role_id=role_id,
        title=f"{key_prefix} PostgreSQL Roadmap",
        description="Roadmap for PostgreSQL adaptation lifecycle tests.",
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


def _count(db: Session, model, *criteria) -> int:
    stmt = select(func.count()).select_from(model)
    if criteria:
        stmt = stmt.where(*criteria)
    return int(db.scalar(stmt) or 0)


def _adapt_payload(
    *,
    role_id: UUID | None = None,
    hours: int | None = None,
    focus_skill_slugs: list[str] | None = None,
) -> RoadmapAdaptRequest:
    return RoadmapAdaptRequest(
        reason="PostgreSQL adaptation lifecycle test",
        new_career_role_id=role_id,
        new_weekly_learning_hours=hours,
        focus_skill_slugs=focus_skill_slugs or [],
    )


def _adapt_in_session(
    pg_session_factory,
    user_id: UUID,
    roadmap_id: UUID,
    payload: RoadmapAdaptRequest,
    idempotency_key: str | None = None,
):
    session = pg_session_factory()
    try:
        user = session.get(User, user_id)
        assert user is not None
        return adapt_roadmap(
            roadmap_id=roadmap_id,
            payload=payload,
            current_user=user,
            db=session,
            idempotency_header=idempotency_key,
        )
    finally:
        session.close()


def _adapt_outcome(
    pg_session_factory,
    user_id: UUID,
    roadmap_id: UUID,
    payload: RoadmapAdaptRequest,
    idempotency_key: str | None = None,
) -> tuple[str, object]:
    try:
        detail = _adapt_in_session(
            pg_session_factory, user_id, roadmap_id, payload, idempotency_key
        )
        return ("ok", detail.career_role_id)
    except HTTPException as exc:
        return ("error", exc.status_code)


def _activate_outcome(
    pg_session_factory, user_id: UUID, roadmap_id: UUID
) -> tuple[str, object]:
    session = pg_session_factory()
    try:
        user = session.get(User, user_id)
        assert user is not None
        try:
            detail = update_roadmap_status(
                roadmap_id=roadmap_id,
                payload=RoadmapStatusUpdateRequest(status="active"),
                current_user=user,
                db=session,
            )
            return ("ok", detail.status)
        except HTTPException as exc:
            return ("error", exc.status_code)
    finally:
        session.close()


def _generate_in_session(
    pg_session_factory, user_id: UUID, role_id: UUID, key: str
) -> UUID:
    session = pg_session_factory()
    try:
        user = session.get(User, user_id)
        assert user is not None
        detail = generate_roadmap(
            payload=RoadmapGenerateRequest(
                career_role_id=role_id,
                weekly_learning_hours=10,
                target_timeline_weeks=12,
                idempotency_key=key,
            ),
            current_user=user,
            db=session,
            idempotency_header=key,
        )
        return detail.id
    finally:
        session.close()


def test_active_roadmap_adapts_to_role_without_conflict(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id = _create_user(pg_seeded_session, "pg_adapt_ok@careeros.ai")
    backend_id = _role_id(pg_seeded_session, "backend-developer")
    analyst_id = _role_id(pg_seeded_session, "data-analyst")
    created = _create_roadmap(pg_seeded_session, user_id, backend_id)

    detail = _adapt_in_session(
        pg_session_factory,
        user_id,
        created["roadmap_id"],
        _adapt_payload(role_id=analyst_id, hours=9),
    )

    assert detail.career_role_id == analyst_id
    assert "Data Analyst" in detail.title
    assert detail.weekly_learning_hours == 9

    verify = pg_session_factory()
    try:
        completed = verify.get(RoadmapItem, created["completed_item_id"])
        skipped = verify.get(RoadmapItem, created["skipped_item_id"])
        assert completed is not None and completed.status == "completed"
        assert skipped is not None and skipped.status == "skipped"
        assert skipped.skipped_reason == "Already known"
        assert (
            _count(
                verify,
                RoadmapAdaptationLog,
                RoadmapAdaptationLog.roadmap_id == created["roadmap_id"],
                RoadmapAdaptationLog.trigger_type == "manual_adapt",
            )
            == 1
        )
        assert (
            _count(
                verify,
                RoadmapRevision,
                RoadmapRevision.roadmap_id == created["roadmap_id"],
            )
            == 1
        )
        assert (
            _count(
                verify,
                RoadmapEvent,
                RoadmapEvent.roadmap_id == created["roadmap_id"],
                RoadmapEvent.event_type == "roadmap_adapted",
            )
            == 1
        )
        roadmap = verify.get(Roadmap, created["roadmap_id"])
        assert roadmap is not None and roadmap.generation_version == 2
    finally:
        verify.close()


def test_adaptation_rejected_when_target_role_has_active_roadmap(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id = _create_user(pg_seeded_session, "pg_adapt_conflict@careeros.ai")
    backend_id = _role_id(pg_seeded_session, "backend-developer")
    analyst_id = _role_id(pg_seeded_session, "data-analyst")
    created = _create_roadmap(pg_seeded_session, user_id, backend_id)
    roadmap_id = created["roadmap_id"]
    target_active_id = _create_roadmap(
        pg_seeded_session, user_id, analyst_id, key_prefix="target"
    )["roadmap_id"]

    verify = pg_session_factory()
    try:
        before = verify.get(Roadmap, roadmap_id)
        assert before is not None
        before_title = before.title
        before_updated_at = before.updated_at
        before_logs = _count(
            verify,
            RoadmapAdaptationLog,
            RoadmapAdaptationLog.roadmap_id == roadmap_id,
        )
        before_revisions = _count(
            verify,
            RoadmapRevision,
            RoadmapRevision.roadmap_id == roadmap_id,
        )
        before_events = _count(
            verify,
            RoadmapEvent,
            RoadmapEvent.roadmap_id == roadmap_id,
        )
    finally:
        verify.close()

    outcome = _adapt_outcome(
        pg_session_factory, user_id, roadmap_id, _adapt_payload(role_id=analyst_id)
    )
    assert outcome == ("error", 409)

    verify = pg_session_factory()
    try:
        roadmap = verify.get(Roadmap, roadmap_id)
        target_active = verify.get(Roadmap, target_active_id)
        assert roadmap is not None
        assert roadmap.career_role_id == backend_id
        assert roadmap.title == before_title
        assert roadmap.updated_at == before_updated_at
        assert target_active is not None and target_active.status == "active"
        assert (
            _count(
                verify,
                RoadmapAdaptationLog,
                RoadmapAdaptationLog.roadmap_id == roadmap_id,
            )
            == before_logs
        )
        assert (
            _count(
                verify,
                RoadmapRevision,
                RoadmapRevision.roadmap_id == roadmap_id,
            )
            == before_revisions
        )
        assert (
            _count(
                verify,
                RoadmapEvent,
                RoadmapEvent.roadmap_id == roadmap_id,
            )
            == before_events
        )
    finally:
        verify.close()


def test_concurrent_adaptation_of_two_roadmaps_to_same_target_role(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id = _create_user(pg_seeded_session, "pg_adapt_race_target@careeros.ai")
    backend_id = _role_id(pg_seeded_session, "backend-developer")
    fullstack_id = _role_id(pg_seeded_session, "full-stack-developer")
    analyst_id = _role_id(pg_seeded_session, "data-analyst")
    first = _create_roadmap(pg_seeded_session, user_id, backend_id, key_prefix="first")
    second = _create_roadmap(
        pg_seeded_session, user_id, fullstack_id, key_prefix="second"
    )
    roadmap_ids = [first["roadmap_id"], second["roadmap_id"]]
    barrier = Barrier(2)

    def worker(roadmap_id: UUID) -> tuple[str, object]:
        barrier.wait(timeout=10)
        return _adapt_outcome(
            pg_session_factory, user_id, roadmap_id, _adapt_payload(role_id=analyst_id)
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker, roadmap_id) for roadmap_id in roadmap_ids]
        outcomes = [future.result(timeout=30) for future in futures]

    statuses = sorted(kind for kind, _ in outcomes)
    assert statuses == ["error", "ok"]
    assert [value for kind, value in outcomes if kind == "error"] == [409]

    verify = pg_session_factory()
    try:
        active_analyst = list(
            verify.scalars(
                select(Roadmap).where(
                    Roadmap.user_id == user_id,
                    Roadmap.career_role_id == analyst_id,
                    Roadmap.status == "active",
                )
            ).all()
        )
        assert len(active_analyst) == 1
        winner_id = active_analyst[0].id
        winner_index = roadmap_ids.index(winner_id)
        loser_id = roadmap_ids[1 - winner_index]
        loser = verify.get(Roadmap, loser_id)
        assert loser is not None
        assert loser.career_role_id in (backend_id, fullstack_id)
        assert (
            _count(
                verify,
                RoadmapAdaptationLog,
                RoadmapAdaptationLog.roadmap_id == loser_id,
            )
            == 0
        )
        assert (
            _count(
                verify,
                RoadmapRevision,
                RoadmapRevision.roadmap_id == loser_id,
            )
            == 0
        )
        assert (
            _count(
                verify,
                RoadmapAdaptationLog,
                RoadmapAdaptationLog.roadmap_id == winner_id,
            )
            == 1
        )
    finally:
        verify.close()


def test_concurrent_adaptation_versus_initial_generation(
    pg_seeded_session: Session,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id = _create_user(pg_seeded_session, "pg_adapt_vs_generate@careeros.ai")
    backend_id = _role_id(pg_seeded_session, "backend-developer")
    analyst_id = _role_id(pg_seeded_session, "data-analyst")
    created = _create_roadmap(pg_seeded_session, user_id, backend_id)
    roadmap_id = created["roadmap_id"]

    def fallback_personalise(**kwargs):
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

    def adapt_worker() -> tuple[str, object]:
        barrier.wait(timeout=10)
        return _adapt_outcome(
            pg_session_factory, user_id, roadmap_id, _adapt_payload(role_id=analyst_id)
        )

    def generate_worker() -> UUID:
        barrier.wait(timeout=10)
        return _generate_in_session(
            pg_session_factory, user_id, analyst_id, "pg-adapt-vs-generate"
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        adapt_future = pool.submit(adapt_worker)
        generate_future = pool.submit(generate_worker)
        adapt_outcome = adapt_future.result(timeout=30)
        generated_id = generate_future.result(timeout=30)

    assert adapt_outcome[0] in ("ok", "error")
    if adapt_outcome[0] == "error":
        assert adapt_outcome[1] == 409

    verify = pg_session_factory()
    try:
        generated = verify.get(Roadmap, generated_id)
        assert generated is not None
        assert generated.status == "active"
        assert generated.career_role_id == analyst_id
        active_analyst = list(
            verify.scalars(
                select(Roadmap).where(
                    Roadmap.user_id == user_id,
                    Roadmap.career_role_id == analyst_id,
                    Roadmap.status == "active",
                )
            ).all()
        )
        assert [row.id for row in active_analyst] == [generated_id]
        old = verify.get(Roadmap, roadmap_id)
        assert old is not None
        if adapt_outcome[0] == "ok":
            # Generation ran after adaptation and superseded it.
            assert old.career_role_id == analyst_id
            assert old.status == "archived"
            assert (
                _count(
                    verify,
                    RoadmapEvent,
                    RoadmapEvent.roadmap_id == roadmap_id,
                    RoadmapEvent.event_type == "roadmap_archived",
                )
                == 1
            )
        else:
            # Generation ran first, so adaptation saw the active conflict.
            assert old.career_role_id == backend_id
            assert old.status == "active"
        active_roles = [
            row.career_role_id
            for row in verify.scalars(
                select(Roadmap).where(
                    Roadmap.user_id == user_id, Roadmap.status == "active"
                )
            ).all()
        ]
        assert len(active_roles) == len(set(active_roles))
    finally:
        verify.close()


def test_concurrent_adaptation_versus_activation(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id = _create_user(pg_seeded_session, "pg_adapt_vs_activate@careeros.ai")
    backend_id = _role_id(pg_seeded_session, "backend-developer")
    analyst_id = _role_id(pg_seeded_session, "data-analyst")
    active_roadmap_id = _create_roadmap(
        pg_seeded_session, user_id, backend_id, key_prefix="active"
    )["roadmap_id"]
    draft_roadmap_id = _create_roadmap(
        pg_seeded_session, user_id, analyst_id, key_prefix="draft", status="draft"
    )["roadmap_id"]
    barrier = Barrier(2)

    def adapt_worker() -> tuple[str, object]:
        barrier.wait(timeout=10)
        return _adapt_outcome(
            pg_session_factory,
            user_id,
            active_roadmap_id,
            _adapt_payload(role_id=analyst_id),
        )

    def activate_worker() -> tuple[str, object]:
        barrier.wait(timeout=10)
        return _activate_outcome(pg_session_factory, user_id, draft_roadmap_id)

    with ThreadPoolExecutor(max_workers=2) as pool:
        adapt_future = pool.submit(adapt_worker)
        activate_future = pool.submit(activate_worker)
        adapt_outcome = adapt_future.result(timeout=30)
        activate_outcome = activate_future.result(timeout=30)

    outcomes = [adapt_outcome, activate_outcome]
    assert sorted(kind for kind, _ in outcomes) == ["error", "ok"]
    assert [value for kind, value in outcomes if kind == "error"] == [409]

    verify = pg_session_factory()
    try:
        active_analyst = list(
            verify.scalars(
                select(Roadmap).where(
                    Roadmap.user_id == user_id,
                    Roadmap.career_role_id == analyst_id,
                    Roadmap.status == "active",
                )
            ).all()
        )
        assert len(active_analyst) == 1
        active_row = verify.get(Roadmap, active_roadmap_id)
        draft_row = verify.get(Roadmap, draft_roadmap_id)
        assert active_row is not None and draft_row is not None
        if adapt_outcome[0] == "ok":
            assert active_row.career_role_id == analyst_id
            assert active_row.status == "active"
            assert draft_row.status == "draft"
            assert draft_row.career_role_id == analyst_id
        else:
            assert active_row.career_role_id == backend_id
            assert active_row.status == "active"
            assert draft_row.status == "active"
            assert draft_row.career_role_id == analyst_id
    finally:
        verify.close()


def test_adaptation_for_different_users_does_not_block(
    pg_seeded_session: Session,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_a = _create_user(pg_seeded_session, "pg_adapt_user_a@careeros.ai")
    user_b = _create_user(pg_seeded_session, "pg_adapt_user_b@careeros.ai")
    backend_id = _role_id(pg_seeded_session, "backend-developer")
    analyst_id = _role_id(pg_seeded_session, "data-analyst")
    roadmap_b = _create_roadmap(
        pg_seeded_session, user_b, backend_id, key_prefix="user-b"
    )["roadmap_id"]

    monkeypatch.setattr(roadmap_engine, "ROADMAP_LOCK_TIMEOUT_MS", 250)
    holder = pg_session_factory()
    lock_cm = roadmap_engine.roadmap_generation_lock(holder, user_id=user_a)
    lock_cm.__enter__()
    try:
        detail = _adapt_in_session(
            pg_session_factory,
            user_b,
            roadmap_b,
            _adapt_payload(role_id=analyst_id),
        )
        assert detail.career_role_id == analyst_id
    finally:
        holder.rollback()
        lock_cm.__exit__(None, None, None)
        holder.close()


def test_automatic_adaptation_after_assessment_submission(
    pg_seeded_session: Session,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _FallbackMeta:
        fallback_used = True

    monkeypatch.setattr(
        "app.services.ai_insights.invoke_structured_ai",
        lambda **kwargs: (kwargs["fallback_factory"](), _FallbackMeta()),
    )
    role_id = _role_id(pg_seeded_session, "backend-developer")
    assessment = pg_seeded_session.scalar(
        select(Assessment).where(Assessment.career_role_id == role_id)
    )
    assert assessment is not None
    questions = list(
        pg_seeded_session.scalars(
            select(AssessmentQuestion)
            .where(AssessmentQuestion.assessment_id == assessment.id)
            .order_by(AssessmentQuestion.order_index)
        ).all()
    )
    user_id = _create_user(pg_seeded_session, "pg_adapt_assess@careeros.ai")
    attempt = AssessmentAttempt(
        user_id=user_id,
        assessment_id=assessment.id,
        career_role_id=role_id,
        status="in_progress",
        total_questions=len(questions),
    )
    pg_seeded_session.add(attempt)
    pg_seeded_session.commit()
    created = _create_roadmap(pg_seeded_session, user_id, role_id)

    payload = AssessmentSubmitRequest(
        answers=[
            AnswerSubmissionItem(
                question_id=q.id,
                selected_option_index=q.correct_option_index,
            )
            for q in questions
        ]
    )
    session = pg_session_factory()
    try:
        user = session.get(User, user_id)
        assert user is not None
        result = assessments_api.submit_assessment_attempt(
            attempt_id=attempt.id,
            payload=payload,
            current_user=user,
            db=session,
        )
        assert result.status == "submitted"
    finally:
        session.close()

    verify = pg_session_factory()
    try:
        roadmap = verify.get(Roadmap, created["roadmap_id"])
        assert roadmap is not None
        assert roadmap.career_role_id == role_id
        assert roadmap.generation_version == 2
        assert (
            _count(
                verify,
                RoadmapAdaptationLog,
                RoadmapAdaptationLog.roadmap_id == created["roadmap_id"],
                RoadmapAdaptationLog.trigger_type == "assessment_result",
            )
            == 1
        )
        assert (
            _count(
                verify,
                RoadmapRevision,
                RoadmapRevision.roadmap_id == created["roadmap_id"],
            )
            == 1
        )
        completed = verify.get(RoadmapItem, created["completed_item_id"])
        skipped = verify.get(RoadmapItem, created["skipped_item_id"])
        assert completed is not None and completed.status == "completed"
        assert skipped is not None and skipped.status == "skipped"
    finally:
        verify.close()


def test_automatic_adaptation_after_project_evidence(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id = _create_user(pg_seeded_session, "pg_adapt_project@careeros.ai")
    backend_id = _role_id(pg_seeded_session, "backend-developer")
    skills = list(
        pg_seeded_session.scalars(select(Skill).order_by(Skill.slug).limit(2)).all()
    )
    assert len(skills) == 2
    created = _create_roadmap(pg_seeded_session, user_id, backend_id)
    project = create_student_project(
        pg_seeded_session,
        user_id,
        ProjectCreateRequest(
            career_role_id=backend_id,
            title="PG Adaptation Evidence Project",
            description="Project used to test automatic roadmap adaptation.",
            target_skill_slugs=[skill.slug for skill in skills],
            start_immediately=True,
        ),
    )
    project_id = project.id

    session = pg_session_factory()
    try:
        submission = submit_project_evidence(
            session,
            project_id,
            user_id,
            ProjectEvidenceSubmitRequest(
                submission_type="completion",
                repository_url="https://github.com/example/pg-adaptation-project",
                summary="Completed project evidence for automatic adaptation.",
                idempotency_key="pg-project-adapt-key",
            ),
            idempotency_key="pg-project-adapt-key",
        )
        assert submission.id is not None
    finally:
        session.close()

    verify = pg_session_factory()
    try:
        stored_project = verify.get(StudentProject, project_id)
        assert stored_project is not None and stored_project.status == "completed"
        assert (
            _count(
                verify,
                ProjectEvidenceSubmission,
                ProjectEvidenceSubmission.student_project_id == project_id,
            )
            == 1
        )
        roadmap = verify.get(Roadmap, created["roadmap_id"])
        assert roadmap is not None
        assert roadmap.career_role_id == backend_id
        assert roadmap.generation_version == 2
        assert (
            _count(
                verify,
                RoadmapAdaptationLog,
                RoadmapAdaptationLog.roadmap_id == created["roadmap_id"],
                RoadmapAdaptationLog.trigger_type == "project_verified",
            )
            == 1
        )
        completed = verify.get(RoadmapItem, created["completed_item_id"])
        skipped = verify.get(RoadmapItem, created["skipped_item_id"])
        assert completed is not None and completed.status == "completed"
        assert skipped is not None and skipped.status == "skipped"
    finally:
        verify.close()


def test_automatic_adaptation_after_mock_interview_evaluation(
    pg_seeded_session: Session,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id = _create_user(pg_seeded_session, "pg_adapt_interview@careeros.ai")
    backend_id = _role_id(pg_seeded_session, "backend-developer")
    created = _create_roadmap(pg_seeded_session, user_id, backend_id)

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

    monkeypatch.setattr(
        "app.services.interview_engine.invoke_structured_ai",
        fake_invoke_structured_ai,
    )

    session = pg_session_factory()
    try:
        detail = create_mock_interview_session(
            session,
            user_id=user_id,
            payload=MockInterviewCreateRequest(
                career_role_id=backend_id,
                difficulty="standard",
                question_count=3,
            ),
        )
        answers = [
            MockInterviewAnswerInput(
                question_id=question["id"],
                answer_text="I do not know the answer to this question yet."
            )
            for question in detail.model_dump()["questions"]
        ]
        evaluated = submit_and_evaluate_mock_interview(
            session,
            session_id=detail.id,
            user_id=user_id,
            payload=MockInterviewSubmitRequest(answers=answers),
        )
        assert evaluated.status == "evaluated"
    finally:
        session.close()

    verify = pg_session_factory()
    try:
        roadmap = verify.get(Roadmap, created["roadmap_id"])
        assert roadmap is not None
        assert roadmap.career_role_id == backend_id
        assert roadmap.generation_version == 2
        assert (
            _count(
                verify,
                RoadmapAdaptationLog,
                RoadmapAdaptationLog.roadmap_id == created["roadmap_id"],
                RoadmapAdaptationLog.trigger_type == "interview_feedback",
            )
            == 1
        )
        completed = verify.get(RoadmapItem, created["completed_item_id"])
        skipped = verify.get(RoadmapItem, created["skipped_item_id"])
        assert completed is not None and completed.status == "completed"
        assert skipped is not None and skipped.status == "skipped"
    finally:
        verify.close()


def test_adaptation_lock_timeout_preserves_outer_transaction_and_retry(
    pg_seeded_session: Session,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id = _create_user(pg_seeded_session, "pg_adapt_timeout@careeros.ai")
    backend_id = _role_id(pg_seeded_session, "backend-developer")
    analyst_id = _role_id(pg_seeded_session, "data-analyst")
    created = _create_roadmap(pg_seeded_session, user_id, backend_id)
    roadmap_id = created["roadmap_id"]

    monkeypatch.setattr(roadmap_engine, "ROADMAP_LOCK_TIMEOUT_MS", 200)
    holder = pg_session_factory()
    lock_cm = roadmap_engine.roadmap_generation_lock(holder, user_id=user_id)
    lock_cm.__enter__()
    try:
        # Request-owned transaction: timeout maps to a controlled 503.
        session_b = pg_session_factory()
        try:
            user = session_b.get(User, user_id)
            assert user is not None
            with pytest.raises(HTTPException) as exc_info:
                adapt_roadmap(
                    roadmap_id=roadmap_id,
                    payload=_adapt_payload(role_id=analyst_id),
                    current_user=user,
                    db=session_b,
                )
            assert exc_info.value.status_code == 503
            detail_text = str(exc_info.value.detail)
            assert "pg_" not in detail_text
            assert "SQL" not in detail_text
            assert session_b.execute(text("SELECT 1")).scalar_one() == 1
        finally:
            session_b.close()

        # Caller-owned transaction: timeout keeps earlier caller work intact.
        session_c = pg_session_factory()
        try:
            user = session_c.get(User, user_id)
            assert user is not None
            assert user is not None and session_c.in_transaction()
            user.full_name = "Pending Caller Change"
            session_c.flush()
            with pytest.raises(RoadmapLockTimeoutError):
                adapt_roadmap_to_latest_evidence(
                    session_c,
                    roadmap_id=roadmap_id,
                    user_id=user_id,
                    reason="Caller transaction adaptation",
                    trigger_type="manual_adapt",
                    new_career_role_id=analyst_id,
                    commit=False,
                )
            assert session_c.execute(text("SELECT 1")).scalar_one() == 1
            assert user.full_name == "Pending Caller Change"
            session_c.commit()
        finally:
            session_c.close()
    finally:
        holder.rollback()
        lock_cm.__exit__(None, None, None)
        holder.close()

    verify = pg_session_factory()
    try:
        stored_user = verify.get(User, user_id)
        assert stored_user is not None
        assert stored_user.full_name == "Pending Caller Change"
        roadmap = verify.get(Roadmap, roadmap_id)
        assert roadmap is not None
        assert roadmap.career_role_id == backend_id
        assert roadmap.generation_version == 1
        assert (
            _count(
                verify,
                RoadmapAdaptationLog,
                RoadmapAdaptationLog.roadmap_id == roadmap_id,
            )
            == 0
        )
        assert (
            _count(
                verify,
                RoadmapRevision,
                RoadmapRevision.roadmap_id == roadmap_id,
            )
            == 0
        )
    finally:
        verify.close()

    detail = _adapt_in_session(
        pg_session_factory,
        user_id,
        roadmap_id,
        _adapt_payload(role_id=analyst_id),
    )
    assert detail.career_role_id == analyst_id
    assert detail.generation_version == 2


def test_failed_adaptation_leaves_no_partial_role_revisions_or_events(
    pg_seeded_session: Session,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id = _create_user(pg_seeded_session, "pg_adapt_failure@careeros.ai")
    backend_id = _role_id(pg_seeded_session, "backend-developer")
    analyst_id = _role_id(pg_seeded_session, "data-analyst")
    created = _create_roadmap(pg_seeded_session, user_id, backend_id)
    roadmap_id = created["roadmap_id"]

    verify = pg_session_factory()
    try:
        before = verify.get(Roadmap, roadmap_id)
        assert before is not None
        before_title = before.title
        before_version = before.generation_version
        before_updated_at = before.updated_at
        before_logs = _count(
            verify,
            RoadmapAdaptationLog,
            RoadmapAdaptationLog.roadmap_id == roadmap_id,
        )
        before_revisions = _count(
            verify,
            RoadmapRevision,
            RoadmapRevision.roadmap_id == roadmap_id,
        )
        before_events = _count(
            verify,
            RoadmapEvent,
            RoadmapEvent.roadmap_id == roadmap_id,
        )
    finally:
        verify.close()

    real_event = roadmap_adapt_module.RoadmapEvent

    class FailingEvent:
        def __init__(self, *args, **kwargs):
            raise RuntimeError("simulated adaptation event failure")

    monkeypatch.setattr(roadmap_adapt_module, "RoadmapEvent", FailingEvent)
    with pytest.raises(RuntimeError):
        _adapt_in_session(
            pg_session_factory,
            user_id,
            roadmap_id,
            _adapt_payload(role_id=analyst_id),
        )

    verify = pg_session_factory()
    try:
        roadmap = verify.get(Roadmap, roadmap_id)
        assert roadmap is not None
        assert roadmap.career_role_id == backend_id
        assert roadmap.title == before_title
        assert roadmap.generation_version == before_version
        assert roadmap.updated_at == before_updated_at
        assert (
            _count(
                verify,
                RoadmapAdaptationLog,
                RoadmapAdaptationLog.roadmap_id == roadmap_id,
            )
            == before_logs
        )
        assert (
            _count(
                verify,
                RoadmapRevision,
                RoadmapRevision.roadmap_id == roadmap_id,
            )
            == before_revisions
        )
        assert (
            _count(
                verify,
                RoadmapEvent,
                RoadmapEvent.roadmap_id == roadmap_id,
            )
            == before_events
        )
        completed = verify.get(RoadmapItem, created["completed_item_id"])
        skipped = verify.get(RoadmapItem, created["skipped_item_id"])
        assert completed is not None and completed.status == "completed"
        assert skipped is not None and skipped.status == "skipped"
    finally:
        verify.close()

    monkeypatch.setattr(roadmap_adapt_module, "RoadmapEvent", real_event)
    detail = _adapt_in_session(
        pg_session_factory,
        user_id,
        roadmap_id,
        _adapt_payload(role_id=analyst_id),
    )
    assert detail.career_role_id == analyst_id
    assert detail.generation_version == before_version + 1


def test_adaptation_idempotency_and_completed_skipped_preservation(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id = _create_user(pg_seeded_session, "pg_adapt_idem@careeros.ai")
    backend_id = _role_id(pg_seeded_session, "backend-developer")
    analyst_id = _role_id(pg_seeded_session, "data-analyst")
    created = _create_roadmap(pg_seeded_session, user_id, backend_id)
    roadmap_id = created["roadmap_id"]

    payload = _adapt_payload(
        role_id=analyst_id,
        focus_skill_slugs=["statistics-probability", "pandas-numpy"],
    )
    first = _adapt_in_session(
        pg_session_factory, user_id, roadmap_id, payload, "pg-adapt-idem-key"
    )
    assert first.career_role_id == analyst_id
    assert first.generation_version == 2
    assert len(first.revisions) == 1
    assert first.latest_adaptation is not None

    verify = pg_session_factory()
    try:
        completed = verify.get(RoadmapItem, created["completed_item_id"])
        skipped = verify.get(RoadmapItem, created["skipped_item_id"])
        assert completed is not None and completed.status == "completed"
        assert skipped is not None and skipped.status == "skipped"
        assert completed.estimated_hours == 2.0
        assert skipped.estimated_hours == 2.0
        titles = [
            item.title
            for item in verify.scalars(
                select(RoadmapItem)
                .join(RoadmapPhase, RoadmapItem.roadmap_phase_id == RoadmapPhase.id)
                .where(RoadmapPhase.roadmap_id == roadmap_id)
            ).all()
        ]
        assert (
            titles.count("Targeted Remediation: Statistics & Probability") <= 1
        )
        assert titles.count("Targeted Remediation: Pandas & NumPy") <= 1
    finally:
        verify.close()

    replay = _adapt_in_session(
        pg_session_factory, user_id, roadmap_id, payload, "pg-adapt-idem-key"
    )
    assert replay.career_role_id == analyst_id
    assert replay.generation_version == 2
    assert len(replay.revisions) == 1
    assert replay.latest_adaptation is not None

    verify = pg_session_factory()
    try:
        assert (
            _count(
                verify,
                RoadmapAdaptationLog,
                RoadmapAdaptationLog.roadmap_id == roadmap_id,
            )
            == 1
        )
        assert (
            _count(
                verify,
                RoadmapRevision,
                RoadmapRevision.roadmap_id == roadmap_id,
            )
            == 1
        )
        completed = verify.get(RoadmapItem, created["completed_item_id"])
        skipped = verify.get(RoadmapItem, created["skipped_item_id"])
        assert completed is not None and completed.status == "completed"
        assert skipped is not None and skipped.status == "skipped"
    finally:
        verify.close()
