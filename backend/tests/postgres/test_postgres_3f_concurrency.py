"""Subphase 3F PostgreSQL concurrency, idempotency, and migration tests."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Lock
from uuid import UUID

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

import app.services.interview_engine as interview_engine
import app.services.project_service as project_service
from app.models.career import CareerRole, Skill
from app.models.interview import (
    MockInterviewAnswer,
    MockInterviewQuestion,
    MockInterviewSession,
)
from app.models.project import (
    ProjectEvidenceSubmission,
    SkillEvidenceRecord,
    StudentProject,
)
from app.models.roadmap import Roadmap, RoadmapAdaptationLog
from app.models.student_skill import StudentSkill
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
from app.services.interview_engine import (
    create_mock_interview_session,
    submit_and_evaluate_mock_interview,
)
from app.services.project_service import create_student_project, submit_project_evidence

pytestmark = pytest.mark.postgres

INDEX_NAME = "uq_project_evidence_completion_active"
COMPLETION_CONFLICT = "Completion evidence has already been submitted for this project"
INTERVIEW_CONFLICT = "Mock interview session has already been submitted and evaluated"


def _create_user(db: Session, email: str) -> UUID:
    user = User(email=email, hashed_password="test-hash", full_name="PostgreSQL Test User")
    db.add(user)
    db.commit()
    return user.id


def _seed_user_and_role(db: Session, email: str) -> tuple[UUID, UUID]:
    role = db.scalar(select(CareerRole).where(CareerRole.slug == "backend-developer"))
    assert role is not None
    return _create_user(db, email), role.id


def _first_skill(db: Session) -> Skill:
    skill = db.scalar(select(Skill).order_by(Skill.slug))
    assert skill is not None
    return skill


def _create_completion_project(
    db: Session,
    user_id: UUID,
    role_id: UUID,
    *,
    target_skill_slugs: list[str] | None = None,
    title: str = "Concurrency Completion Project",
) -> StudentProject:
    project = create_student_project(
        db,
        user_id,
        ProjectCreateRequest(
            career_role_id=role_id,
            title=title,
            description="Project used to test completion evidence concurrency.",
            target_skill_slugs=target_skill_slugs or [],
            start_immediately=True,
        ),
    )
    return project


def _completion_payload(key: str | None = None) -> ProjectEvidenceSubmitRequest:
    return ProjectEvidenceSubmitRequest(
        submission_type="completion",
        repository_url="https://github.com/example/concurrency-project",
        summary="Completed project with repository evidence for concurrency testing.",
        idempotency_key=key,
    )


def test_completion_evidence_partial_unique_index_definition(pg_engine: Engine) -> None:
    with pg_engine.connect() as conn:
        indexdef = conn.execute(
            text(
                "SELECT indexdef FROM pg_indexes "
                "WHERE tablename = 'project_evidence_submissions' AND indexname = :name"
            ),
            {"name": INDEX_NAME},
        ).scalar_one_or_none()

    assert indexdef is not None
    assert indexdef.startswith("CREATE UNIQUE INDEX")
    assert "WHERE" in indexdef
    assert "submission_type" in indexdef
    assert "'completion'" in indexdef
    assert "verification_status" in indexdef
    assert "'verified'" in indexdef
    assert "'pending'" in indexdef


def test_concurrent_completion_evidence_different_keys_one_wins(
    pg_seeded_session: Session,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, role_id = _seed_user_and_role(pg_seeded_session, "pg_3f_completion@careeros.ai")

    high_skill = _first_skill(pg_seeded_session)
    missing_skill = pg_seeded_session.scalar(
        select(Skill).where(Skill.id != high_skill.id).order_by(Skill.slug)
    )
    assert missing_skill is not None

    # Existing higher verified proficiency must never be downgraded.
    pg_seeded_session.add(
        StudentSkill(
            user_id=user_id,
            skill_id=high_skill.id,
            proficiency_level=4.8,
            evidence_source="assessment",
            is_verified=True,
        )
    )
    pg_seeded_session.add(
        Roadmap(
            user_id=user_id,
            career_role_id=role_id,
            title="Completion Concurrency Roadmap",
            description="Roadmap for completion evidence concurrency testing.",
            duration_weeks=12,
            weekly_learning_hours=10,
            status="active",
            generation_version=1,
        )
    )
    pg_seeded_session.commit()

    project = _create_completion_project(
        pg_seeded_session,
        user_id,
        role_id,
        target_skill_slugs=[high_skill.slug, missing_skill.slug],
    )
    project_id = project.id

    evidence_calls = 0
    adapt_calls = 0
    counter_lock = Lock()
    real_record = project_service.record_project_verified_evidence
    import app.services.roadmap_adapt as roadmap_adapt_module

    real_adapt = roadmap_adapt_module.adapt_active_roadmaps_for_user

    def counted_record(*args, **kwargs):
        nonlocal evidence_calls
        with counter_lock:
            evidence_calls += 1
        return real_record(*args, **kwargs)

    def counted_adapt(*args, **kwargs):
        nonlocal adapt_calls
        with counter_lock:
            adapt_calls += 1
        return real_adapt(*args, **kwargs)

    monkeypatch.setattr(project_service, "record_project_verified_evidence", counted_record)
    monkeypatch.setattr(roadmap_adapt_module, "adapt_active_roadmaps_for_user", counted_adapt)

    barrier = Barrier(2)

    def worker(index: int) -> tuple[str, object]:
        session = pg_session_factory()
        try:
            barrier.wait(timeout=10)
            try:
                submission = submit_project_evidence(
                    session,
                    project_id,
                    user_id,
                    _completion_payload(),
                    idempotency_key=f"completion-race-key-{index}",
                )
                return ("ok", str(submission.id))
            except HTTPException as exc:
                return ("http", exc.status_code)
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker, index) for index in range(2)]
        results = [future.result(timeout=30) for future in futures]

    assert sorted(kind for kind, _ in results) == ["http", "ok"]
    assert [value for kind, value in results if kind == "http"] == [409]
    assert evidence_calls == 1
    assert adapt_calls == 1

    verify = pg_session_factory()
    try:
        completions = list(
            verify.scalars(
                select(ProjectEvidenceSubmission).where(
                    ProjectEvidenceSubmission.student_project_id == project_id,
                    ProjectEvidenceSubmission.submission_type == "completion",
                    ProjectEvidenceSubmission.verification_status.in_(("verified", "pending")),
                )
            ).all()
        )
        assert len(completions) == 1

        project_row = verify.get(StudentProject, project_id)
        assert project_row is not None
        assert project_row.status == "completed"
        assert project_row.completed_at is not None

        project_evidence = list(
            verify.scalars(
                select(SkillEvidenceRecord).where(
                    SkillEvidenceRecord.related_project_id == project_id,
                    SkillEvidenceRecord.evidence_source == "project_verified",
                )
            ).all()
        )
        evidence_skill_ids = [record.skill_id for record in project_evidence]
        assert len(evidence_skill_ids) == 2
        assert set(evidence_skill_ids) == {high_skill.id, missing_skill.id}
        assert len(set(evidence_skill_ids)) == 2

        high_snapshot = verify.scalar(
            select(StudentSkill).where(
                StudentSkill.user_id == user_id,
                StudentSkill.skill_id == high_skill.id,
            )
        )
        assert high_snapshot is not None
        assert high_snapshot.proficiency_level == 4.8
        assert high_snapshot.is_verified is True

        adaptations = list(
            verify.scalars(
                select(RoadmapAdaptationLog).where(
                    RoadmapAdaptationLog.trigger_type == "project_verified"
                )
            ).all()
        )
        assert len(adaptations) == 1
    finally:
        verify.close()


def test_concurrent_completion_evidence_same_key_returns_one_record(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id = _seed_user_and_role(pg_seeded_session, "pg_3f_completion_idem@careeros.ai")
    project = _create_completion_project(pg_seeded_session, user_id, role_id)
    project_id = project.id
    barrier = Barrier(2)

    def worker(_: int) -> str:
        session = pg_session_factory()
        try:
            barrier.wait(timeout=10)
            submission = submit_project_evidence(
                session,
                project_id,
                user_id,
                _completion_payload("same-completion-key"),
                idempotency_key="same-completion-key",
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
        completions = list(
            verify.scalars(
                select(ProjectEvidenceSubmission).where(
                    ProjectEvidenceSubmission.student_project_id == project_id,
                    ProjectEvidenceSubmission.submission_type == "completion",
                )
            ).all()
        )
        assert len(completions) == 1
        assert str(completions[0].id) == submission_ids[0]
    finally:
        verify.close()


def test_concurrent_milestone_evidence_different_keys_both_succeed(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id = _seed_user_and_role(pg_seeded_session, "pg_3f_milestones@careeros.ai")
    project = _create_completion_project(pg_seeded_session, user_id, role_id)
    project_id = project.id
    barrier = Barrier(2)

    def worker(index: int) -> tuple[str, str]:
        session = pg_session_factory()
        try:
            barrier.wait(timeout=10)
            submission = submit_project_evidence(
                session,
                project_id,
                user_id,
                ProjectEvidenceSubmitRequest(
                    submission_type="milestone",
                    summary=f"Milestone evidence submission number {index} for concurrency testing.",
                ),
                idempotency_key=f"milestone-race-key-{index}",
            )
            return "ok", str(submission.id)
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker, index) for index in range(2)]
        results = [future.result(timeout=30) for future in futures]

    assert [kind for kind, _ in results] == ["ok", "ok"]
    assert len({submission_id for _, submission_id in results}) == 2

    verify = pg_session_factory()
    try:
        submissions = list(
            verify.scalars(
                select(ProjectEvidenceSubmission).where(
                    ProjectEvidenceSubmission.student_project_id == project_id,
                    ProjectEvidenceSubmission.submission_type == "milestone",
                )
            ).all()
        )
        assert len(submissions) == 2
        assert {str(row.id) for row in submissions} == {sid for _, sid in results}
    finally:
        verify.close()


def test_rejected_completion_can_be_resubmitted(
    pg_seeded_session: Session,
    pg_session_factory,
) -> None:
    user_id, role_id = _seed_user_and_role(pg_seeded_session, "pg_3f_rejected@careeros.ai")
    project = _create_completion_project(pg_seeded_session, user_id, role_id)
    project_id = project.id

    first = submit_project_evidence(
        pg_seeded_session,
        project_id,
        user_id,
        _completion_payload(),
        idempotency_key="rejected-completion-key",
    )
    first_id = first.id
    first_row = pg_seeded_session.get(ProjectEvidenceSubmission, first_id)
    assert first_row is not None
    first_row.verification_status = "rejected"
    pg_seeded_session.commit()

    session = pg_session_factory()
    try:
        second = submit_project_evidence(
            session,
            project_id,
            user_id,
            _completion_payload(),
            idempotency_key="valid-resubmission-key",
        )
        second_id = second.id
        assert second.verification_status == "verified"
        assert second_id != first_id
    finally:
        session.close()

    verify = pg_session_factory()
    try:
        rows = list(
            verify.scalars(
                select(ProjectEvidenceSubmission)
                .where(
                    ProjectEvidenceSubmission.student_project_id == project_id,
                    ProjectEvidenceSubmission.submission_type == "completion",
                )
                .order_by(ProjectEvidenceSubmission.submitted_at)
            ).all()
        )
        assert len(rows) == 2
        assert {row.verification_status for row in rows} == {"rejected", "verified"}
        project_row = verify.get(StudentProject, project_id)
        assert project_row is not None
        assert project_row.status == "completed"
    finally:
        verify.close()


def test_concurrent_interview_submission_one_succeeds_one_conflicts(
    pg_seeded_session: Session,
    pg_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, role_id = _seed_user_and_role(pg_seeded_session, "pg_3f_interview@careeros.ai")
    detail = create_mock_interview_session(
        pg_seeded_session,
        user_id=user_id,
        payload=MockInterviewCreateRequest(
            career_role_id=role_id,
            difficulty="standard",
            question_count=3,
        ),
    )
    session_id = detail.id
    questions = detail.model_dump()["questions"]
    assert len(questions) == 3
    answers = [
        MockInterviewAnswerInput(
            question_id=q["id"],
            answer_text=(
                "I would validate input, use database transactions, and test retry and rollback behavior."
            ),
        )
        for q in questions
    ]
    payload = MockInterviewSubmitRequest(answers=answers)

    ai_calls = 0
    counter_lock = Lock()

    class FakeMeta:
        def to_dict(self) -> dict:
            return {"provider": "test", "fallback_used": True}

    def counted_ai(*, fallback_factory, **kwargs):
        nonlocal ai_calls
        with counter_lock:
            ai_calls += 1
        return fallback_factory(), FakeMeta()

    monkeypatch.setattr(interview_engine, "invoke_structured_ai", counted_ai)

    barrier = Barrier(2)

    def worker(_: int) -> tuple[str, object]:
        session = pg_session_factory()
        try:
            barrier.wait(timeout=10)
            try:
                evaluated = submit_and_evaluate_mock_interview(
                    session,
                    session_id=session_id,
                    user_id=user_id,
                    payload=payload,
                )
                return ("ok", evaluated.status)
            except HTTPException as exc:
                return ("http", exc.status_code)
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker, index) for index in range(2)]
        results = [future.result(timeout=30) for future in futures]

    assert sorted(kind for kind, _ in results) == ["http", "ok"]
    assert [value for kind, value in results if kind == "ok"] == ["evaluated"]
    assert [value for kind, value in results if kind == "http"] == [409]
    assert ai_calls == 1

    verify = pg_session_factory()
    try:
        session_row = verify.get(MockInterviewSession, session_id)
        assert session_row is not None
        assert session_row.status == "evaluated"
        assert session_row.overall_score is not None
        assert session_row.submitted_at is not None
        assert session_row.evaluated_at is not None

        answer_rows = list(
            verify.scalars(
                select(MockInterviewAnswer).where(MockInterviewAnswer.session_id == session_id)
            ).all()
        )
        assert len(answer_rows) == len(questions)
        assert len({row.question_id for row in answer_rows}) == len(questions)

        question_count = verify.scalar(
            select(func.count())
            .select_from(MockInterviewQuestion)
            .where(MockInterviewQuestion.session_id == session_id)
        )
        assert question_count == len(questions)
    finally:
        verify.close()
