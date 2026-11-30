from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.assessment import (
    Assessment,
    AssessmentAnswer,
    AssessmentAttempt,
    AssessmentQuestion,
)
from app.models.career import CareerRole
from app.models.user import User
from app.schemas.assessment import (
    AssessmentAnswerResult,
    AssessmentAttemptResult,
    AssessmentAttemptSummary,
    AssessmentSubmitRequest,
    AttemptCreateResponse,
)
from app.services.ai_insights import generate_assessment_insights
from app.services.skill_intelligence import (
    calculate_skill_proficiency_from_answers,
    proficiency_label,
    update_student_skills_from_attempt,
)
from app.schemas.assessment import SkillAssessmentBreakdown

router = APIRouter()


def _get_owned_attempt(db: Session, attempt_id: UUID, user_id: UUID) -> AssessmentAttempt:
    attempt = db.scalar(
        select(AssessmentAttempt)
        .where(AssessmentAttempt.id == attempt_id)
        .options(
            selectinload(AssessmentAttempt.answers)
            .selectinload(AssessmentAnswer.question)
            .selectinload(AssessmentQuestion.skill),
            selectinload(AssessmentAttempt.assessment).selectinload(Assessment.career_role),
        )
    )
    if attempt is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assessment attempt not found")
    if attempt.user_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to access this assessment attempt",
        )
    return attempt


def _build_attempt_result(attempt: AssessmentAttempt) -> AssessmentAttemptResult:
    career_title = attempt.assessment.career_role.title if attempt.assessment and attempt.assessment.career_role else "Career"
    items = [(ans.question, ans) for ans in attempt.answers]
    items.sort(key=lambda pair: pair[0].order_index)

    by_skill: dict[UUID, list[tuple[AssessmentQuestion, AssessmentAnswer]]] = {}
    for q, ans in items:
        by_skill.setdefault(q.skill_id, []).append((q, ans))

    breakdowns: list[SkillAssessmentBreakdown] = []
    for skill_id, skill_items in by_skill.items():
        proficiency, correct_c, total_c, acc_pct = calculate_skill_proficiency_from_answers(skill_items)
        skill_name = skill_items[0][0].skill.name
        breakdowns.append(
            SkillAssessmentBreakdown(
                skill_id=skill_id,
                skill_name=skill_name,
                correct_count=correct_c,
                total_count=total_c,
                accuracy_pct=acc_pct,
                calculated_proficiency=proficiency,
                proficiency_label=proficiency_label(proficiency),
            )
        )
    breakdowns.sort(key=lambda b: b.skill_name)

    answer_results = [
        AssessmentAnswerResult(
            question_id=q.id,
            skill_id=q.skill_id,
            skill_name=q.skill.name,
            prompt=q.prompt,
            options=q.options,
            selected_option_index=ans.selected_option_index,
            correct_option_index=q.correct_option_index,
            is_correct=ans.is_correct,
            difficulty=q.difficulty,
            explanation=q.explanation,
        )
        for q, ans in items
    ]

    insights = (
        generate_assessment_insights(
            career_title=career_title,
            score_percentage=attempt.score_percentage or 0.0,
            breakdowns=breakdowns,
        )
        if attempt.status == "submitted"
        else None
    )

    return AssessmentAttemptResult(
        attempt_id=attempt.id,
        assessment_id=attempt.assessment_id,
        career_role_id=attempt.career_role_id,
        career_title=career_title,
        status=attempt.status,
        score_percentage=attempt.score_percentage,
        correct_count=attempt.correct_count,
        total_questions=attempt.total_questions,
        started_at=attempt.started_at,
        submitted_at=attempt.submitted_at,
        skill_breakdown=breakdowns,
        answers=answer_results,
        insights=insights,
    )


@router.get("/attempts", response_model=list[AssessmentAttemptSummary])
def list_my_attempts(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[AssessmentAttemptSummary]:
    """Return the authenticated student's own assessment attempt history."""
    attempts = list(
        db.scalars(
            select(AssessmentAttempt)
            .where(AssessmentAttempt.user_id == current_user.id)
            .options(selectinload(AssessmentAttempt.assessment).selectinload(Assessment.career_role))
            .order_by(AssessmentAttempt.started_at.desc())
        ).all()
    )
    return [
        AssessmentAttemptSummary(
            attempt_id=a.id,
            assessment_id=a.assessment_id,
            career_role_id=a.career_role_id,
            career_title=a.assessment.career_role.title if a.assessment and a.assessment.career_role else "Career",
            status=a.status,
            score_percentage=a.score_percentage,
            correct_count=a.correct_count,
            total_questions=a.total_questions,
            started_at=a.started_at,
            submitted_at=a.submitted_at,
        )
        for a in attempts
    ]


@router.post("/{assessment_id}/attempts", response_model=AttemptCreateResponse, status_code=status.HTTP_201_CREATED)
def create_assessment_attempt(
    assessment_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> AttemptCreateResponse:
    """Start a new assessment attempt for the authenticated student."""
    assessment = db.scalar(
        select(Assessment)
        .where(Assessment.id == assessment_id)
        .options(
            selectinload(Assessment.questions),
            selectinload(Assessment.career_role),
        )
    )
    if assessment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assessment not found")

    attempt = AssessmentAttempt(
        user_id=current_user.id,
        assessment_id=assessment.id,
        career_role_id=assessment.career_role_id,
        status="in_progress",
        total_questions=len(assessment.questions),
    )
    db.add(attempt)
    db.commit()
    db.refresh(attempt)

    return AttemptCreateResponse(
        attempt_id=attempt.id,
        assessment_id=attempt.assessment_id,
        career_role_id=attempt.career_role_id,
        career_title=assessment.career_role.title,
        status=attempt.status,
        total_questions=attempt.total_questions,
        started_at=attempt.started_at,
    )


@router.get("/attempts/{attempt_id}", response_model=AssessmentAttemptResult)
def get_assessment_attempt(
    attempt_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> AssessmentAttemptResult:
    """Retrieve a student's own assessment attempt and results."""
    attempt = _get_owned_attempt(db, attempt_id, current_user.id)
    return _build_attempt_result(attempt)


@router.post("/attempts/{attempt_id}/submit", response_model=AssessmentAttemptResult)
def submit_assessment_attempt(
    attempt_id: UUID,
    payload: AssessmentSubmitRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> AssessmentAttemptResult:
    """Validate answers on the backend, record results, and update student skill proficiency."""
    attempt = _get_owned_attempt(db, attempt_id, current_user.id)

    if attempt.status == "submitted":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Assessment attempt has already been submitted",
        )

    questions = list(
        db.scalars(
            select(AssessmentQuestion)
            .where(AssessmentQuestion.assessment_id == attempt.assessment_id)
            .options(selectinload(AssessmentQuestion.skill))
            .order_by(AssessmentQuestion.order_index)
        ).all()
    )
    question_map = {q.id: q for q in questions}

    seen_q_ids: set[UUID] = set()
    recorded_items: list[tuple[AssessmentQuestion, AssessmentAnswer]] = []

    for item in payload.answers:
        if item.question_id in seen_q_ids:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Duplicate question_id in submission",
            )
        question = question_map.get(item.question_id)
        if question is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Submitted question does not belong to this assessment",
            )
        seen_q_ids.add(item.question_id)

        is_correct = item.selected_option_index == question.correct_option_index
        ans = AssessmentAnswer(
            attempt_id=attempt.id,
            question_id=question.id,
            selected_option_index=item.selected_option_index,
            is_correct=is_correct,
        )
        db.add(ans)
        recorded_items.append((question, ans))

    if len(seen_q_ids) != len(questions):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="All assessment questions must be answered before submission",
        )

    correct_count = sum(1 for _, ans in recorded_items if ans.is_correct)
    total_questions = len(questions)
    score_pct = round((correct_count / total_questions) * 100.0, 1) if total_questions > 0 else 0.0

    attempt.status = "submitted"
    attempt.correct_count = correct_count
    attempt.total_questions = total_questions
    attempt.score_percentage = score_pct
    attempt.submitted_at = datetime.now(timezone.utc)

    db.flush()
    update_student_skills_from_attempt(db, current_user.id, attempt, recorded_items)

    # Automatically adapt active roadmap for this career if one exists
    try:
        from app.models.roadmap import Roadmap
        from app.services.roadmap_adapt import adapt_roadmap_to_latest_evidence

        active_roadmap = db.scalar(
            select(Roadmap).where(
                Roadmap.user_id == current_user.id,
                Roadmap.career_role_id == attempt.career_role_id,
                Roadmap.status == "active",
            )
        )
        if active_roadmap is not None:
            adapt_roadmap_to_latest_evidence(
                db=db,
                roadmap_id=active_roadmap.id,
                user_id=current_user.id,
                reason=f"Assessment completed with score {score_pct:.0f}% ({correct_count}/{total_questions} correct)",
                trigger_type="assessment_result",
            )
    except Exception:
        # Non-fatal: do not block assessment completion if adaptation encounters an edge case
        pass

    db.commit()

    refreshed = _get_owned_attempt(db, attempt_id, current_user.id)
    return _build_attempt_result(refreshed)
