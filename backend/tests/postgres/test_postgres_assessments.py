"""PostgreSQL concurrency and transaction reliability tests for assessment submission."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Lock
from uuid import UUID

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

import app.api.v1.assessments as assessments_api
from app.models.assessment import Assessment, AssessmentAnswer, AssessmentAttempt, AssessmentQuestion
from app.models.career import CareerRole
from app.models.portfolio import CareerPortfolio
from app.models.project import SkillEvidenceRecord
from app.models.roadmap import Roadmap, RoadmapAdaptationLog, RoadmapRevision
from app.models.user import User
from app.schemas.assessment import AnswerSubmissionItem, AssessmentSubmitRequest

pytestmark = pytest.mark.postgres


def _seed_user_with_attempt(
    db: Session,
    email: str,
) -> tuple[UUID, UUID, UUID, AssessmentSubmitRequest, int]:
    role = db.scalar(select(CareerRole).where(CareerRole.slug == "backend-developer"))
    assert role is not None
    assessment = db.scalar(select(Assessment).where(Assessment.career_role_id == role.id))
    assert assessment is not None
    questions = list(
        db.scalars(
            select(AssessmentQuestion)
            .where(AssessmentQuestion.assessment_id == assessment.id)
            .order_by(AssessmentQuestion.order_index)
        ).all()
    )

    user = User(email=email, hashed_password="test-hash", full_name="PG Assessment User")
    db.add(user)
    db.flush()

    attempt = AssessmentAttempt(
        user_id=user.id,
        assessment_id=assessment.id,
        career_role_id=role.id,
        status="in_progress",
        total_questions=len(questions),
    )
    db.add(attempt)
    db.commit()

    payload = AssessmentSubmitRequest(
        answers=[
            AnswerSubmissionItem(
                question_id=q.id,
                selected_option_index=q.correct_option_index,
            )
            for q in questions
        ]
    )
    return user.id, role.id, attempt.id, payload, len(questions)


def _create_active_roadmap(db: Session, user_id: UUID, role_id: UUID) -> UUID:
    roadmap = Roadmap(
        user_id=user_id,
        career_role_id=role_id,
        title="Assessment Concurrency Roadmap",
        description="Roadmap for assessment submission tests.",
        duration_weeks=12,
        weekly_learning_hours=10,
        status="active",
        generation_version=1,
    )
    db.add(roadmap)
    db.commit()
    return roadmap.id


def test_concurrent_assessment_submission_serializes(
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

    user_id, role_id, attempt_id, payload, question_count = _seed_user_with_attempt(
        pg_seeded_session, "pg_assess_race@careeros.ai"
    )
    roadmap_id = _create_active_roadmap(pg_seeded_session, user_id, role_id)

    grading_calls: list[UUID] = []
    adapt_calls: list[UUID] = []
    counter_lock = Lock()
    real_update_skills = assessments_api.update_student_skills_from_attempt

    def counting_update_skills(db, uid, attempt, items):
        with counter_lock:
            grading_calls.append(attempt.id)
        return real_update_skills(db, uid, attempt, items)

    def counting_adapt(db, *, roadmap_id, user_id, **kwargs):
        assert kwargs.get("commit") is False
        with counter_lock:
            adapt_calls.append(roadmap_id)
        return None, None

    monkeypatch.setattr(
        assessments_api,
        "update_student_skills_from_attempt",
        counting_update_skills,
    )
    monkeypatch.setattr(
        "app.services.roadmap_adapt.adapt_roadmap_to_latest_evidence",
        counting_adapt,
    )

    barrier = Barrier(2)

    def worker(_: int):
        session = pg_session_factory()
        try:
            user = session.get(User, user_id)
            assert user is not None
            barrier.wait(timeout=10)
            try:
                result = assessments_api.submit_assessment_attempt(
                    attempt_id=attempt_id,
                    payload=payload,
                    current_user=user,
                    db=session,
                )
                return ("ok", result.status)
            except HTTPException as exc:
                return ("error", exc.status_code)
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker, index) for index in range(2)]
        outcomes = [future.result(timeout=30) for future in futures]

    assert sorted(outcomes, key=lambda item: item[0]) == [("error", 409), ("ok", "submitted")]
    assert len(grading_calls) == 1
    assert len(adapt_calls) == 1
    assert adapt_calls[0] == roadmap_id

    verify = pg_session_factory()
    try:
        attempt = verify.get(AssessmentAttempt, attempt_id)
        assert attempt is not None
        assert attempt.status == "submitted"
        assert attempt.correct_count == question_count
        assert attempt.score_percentage == 100.0

        answer_count = verify.scalar(
            select(func.count())
            .select_from(AssessmentAnswer)
            .where(AssessmentAnswer.attempt_id == attempt_id)
        )
        assert answer_count == question_count

        evidence_rows = list(
            verify.scalars(
                select(SkillEvidenceRecord).where(
                    SkillEvidenceRecord.related_assessment_attempt_id == attempt_id,
                    SkillEvidenceRecord.evidence_source == "assessment_verified",
                )
            ).all()
        )
        assert len(evidence_rows) == len({row.skill_id for row in evidence_rows})
        assert len(evidence_rows) > 0

        adapt_logs = verify.scalar(
            select(func.count())
            .select_from(RoadmapAdaptationLog)
            .where(RoadmapAdaptationLog.roadmap_id == roadmap_id)
        )
        assert adapt_logs == 0
    finally:
        verify.close()


def test_assessment_savepoint_survives_roadmap_sql_failure(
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

    user_id, role_id, attempt_id, payload, question_count = _seed_user_with_attempt(
        pg_seeded_session, "pg_assess_savepoint@careeros.ai"
    )
    roadmap_id = _create_active_roadmap(pg_seeded_session, user_id, role_id)

    # Seed a private portfolio so automatic sync participates in the same transaction.
    portfolio = CareerPortfolio(
        user_id=user_id,
        headline="Before Submission",
        is_public=False,
        visibility_settings={},
        cached_snapshot={},
    )
    pg_seeded_session.add(portfolio)
    pg_seeded_session.commit()

    def broken_adapt(db, *, roadmap_id, user_id, **kwargs):
        roadmap = db.get(Roadmap, roadmap_id)
        assert roadmap is not None
        roadmap.generation_version = 99
        db.flush()
        # Database-level SQL error after a partial roadmap change inside the savepoint.
        db.execute(text("SELECT * FROM table_that_does_not_exist_for_savepoint_test"))

    monkeypatch.setattr(
        "app.services.roadmap_adapt.adapt_roadmap_to_latest_evidence",
        broken_adapt,
    )

    user = pg_seeded_session.get(User, user_id)
    assert user is not None
    result = assessments_api.submit_assessment_attempt(
        attempt_id=attempt_id,
        payload=payload,
        current_user=user,
        db=pg_seeded_session,
    )

    assert result.status == "submitted"
    assert result.correct_count == question_count
    assert result.score_percentage == 100.0

    # The session must stay usable after the savepoint rollback.
    assert pg_seeded_session.execute(text("SELECT 1")).scalar_one() == 1

    pg_seeded_session.expire_all()
    verify = pg_session_factory()
    try:
        attempt = verify.get(AssessmentAttempt, attempt_id)
        assert attempt is not None
        assert attempt.status == "submitted"
        assert attempt.score_percentage == 100.0

        answer_count = verify.scalar(
            select(func.count())
            .select_from(AssessmentAnswer)
            .where(AssessmentAnswer.attempt_id == attempt_id)
        )
        assert answer_count == question_count

        evidence_rows = list(
            verify.scalars(
                select(SkillEvidenceRecord).where(
                    SkillEvidenceRecord.related_assessment_attempt_id == attempt_id
                )
            ).all()
        )
        assert len(evidence_rows) > 0

        # Roadmap changes from the failed adaptation must be fully rolled back.
        roadmap = verify.get(Roadmap, roadmap_id)
        assert roadmap is not None
        assert roadmap.generation_version == 1
        assert verify.scalar(
            select(func.count())
            .select_from(RoadmapAdaptationLog)
            .where(RoadmapAdaptationLog.roadmap_id == roadmap_id)
        ) == 0
        assert verify.scalar(
            select(func.count())
            .select_from(RoadmapRevision)
            .where(RoadmapRevision.roadmap_id == roadmap_id)
        ) == 0

        # Portfolio sync is committed together with the assessment.
        synced = verify.get(CareerPortfolio, portfolio.id)
        assert synced is not None
        assert synced.last_synced_at is not None
        assert len((synced.cached_snapshot or {}).get("assessments", [])) == 1
    finally:
        verify.close()

    # A second submission is rejected with 409 and adds no duplicate rows.
    second = pg_session_factory()
    try:
        user_row = second.get(User, user_id)
        assert user_row is not None
        with pytest.raises(HTTPException) as exc_info:
            assessments_api.submit_assessment_attempt(
                attempt_id=attempt_id,
                payload=payload,
                current_user=user_row,
                db=second,
            )
        assert exc_info.value.status_code == 409
    finally:
        second.close()
