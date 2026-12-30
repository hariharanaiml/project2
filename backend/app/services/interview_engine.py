"""Adaptive Mock Interview Engine (Phase 6).

Architecture & Security:
  - Generates role-specific questions anchored in the student's actual skill gaps
    and project evidence/milestones.
  - Redacts `expected_key_points` completely until answers are submitted and evaluated.
  - Prevents duplicate submissions cleanly (`409 Conflict`).
  - Computes 6-dimension rubric scores deterministically:
      1. technical_correctness
      2. conceptual_understanding
      3. problem_solving
      4. practical_application
      5. communication_clarity
      6. project_understanding
  - Uses bounded AI provider for qualitative coaching feedback with Pydantic validation
    and deterministic fallback—never allowing LLM to fabricate arbitrary numeric scores.
  - Identifies weak competencies and feeds recommendations back into active Roadmaps.
"""

from datetime import datetime, timezone
import logging
from uuid import UUID

from fastapi import HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.rate_limit import enforce_ai_rate_limit
from app.models.career import CareerRole, RoleSkill
from app.models.interview import (
    MockInterviewAnswer,
    MockInterviewQuestion,
    MockInterviewSession,
)
from app.models.project import StudentProject
from app.schemas.interview import (
    MockInterviewAnswerEvaluation,
    MockInterviewCreateRequest,
    MockInterviewQuestionPublic,
    MockInterviewSessionDetail,
    MockInterviewSessionSummary,
    MockInterviewSubmitRequest,
    RubricBreakdown,
)
from app.services.ai_provider import (
    invoke_structured_ai,
    sanitize_untrusted_text,
    wrap_untrusted_data,
)
from app.services.project_service import get_owned_project
from app.services.skill_gap import calculate_skill_gaps
from app.services.skill_intelligence import get_student_skill_snapshots

logger = logging.getLogger("careeros.interviews")

_SKILL_QUESTION_BANK: dict[str, tuple[str, list[str]]] = {
    "sql-databases": (
        "How do composite B-tree index column ordering, query selectivity, and database transaction isolation affect high-read workloads?",
        ["leftmost", "selectivity", "index", "transaction", "isolation", "explain", "lock"],
    ),
    "rest-apis": (
        "How do you design idempotent REST mutations, clean validation errors, and safe database transaction boundaries in an API service?",
        ["idempotency", "validation", "status", "transaction", "rollback", "pydantic", "schema"],
    ),
    "auth-security": (
        "Compare Argon2 password verification with JWT bearer validation, and explain how you prevent cross-user IDOR vulnerabilities.",
        ["argon2", "jwt", "signature", "expiration", "ownership", "authorization", "403"],
    ),
    "testing-qa": (
        "How do you isolate database state between integration tests and cover negative security or concurrency edge cases reliably?",
        ["fixture", "rollback", "isolation", "mock", "edge", "403", "concurrency"],
    ),
    "docker-containers": (
        "Why do multi-stage Docker builds, non-root users, and database readiness healthchecks improve production deployment safety?",
        ["multi-stage", "non-root", "healthcheck", "image", "compose", "environment"],
    ),
    "python": (
        "Explain how dependency injection, immutable dataclasses, and structured exception boundaries improve maintainability in Python backends.",
        ["dependency", "type", "immutable", "exception", "scope", "async", "context"],
    ),
    "react": (
        "How do you prevent stale closures, redundant effect fetches, and inaccessible dialog states in data-driven React views?",
        ["effect", "cleanup", "state", "memo", "aria", "focus", "abort"],
    ),
    "typescript": (
        "How do discriminated unions and strict API boundary typing catch integration bugs before runtime?",
        ["union", "narrowing", "strict", "type", "contract", "unknown", "generic"],
    ),
    "pandas-numpy": (
        "Why do vectorized Pandas/NumPy operations outperform Python row loops, and how do you guard against silent NaN propagation?",
        ["vectorized", "broadcasting", "dtype", "nan", "memory", "aggregation", "groupby"],
    ),
    "etl-pipelines": (
        "How do you make batch ETL pipelines idempotent across partial failures and schema drift?",
        ["idempotent", "checkpoint", "schema", "partition", "retry", "dead-letter", "validation"],
    ),
    "machine-learning": (
        "How do you prevent data leakage across train/validation splits and choose metrics for imbalanced classification?",
        ["leakage", "pipeline", "cross-validation", "precision", "recall", "f1", "baseline"],
    ),
    "kubernetes": (
        "How do readiness probes, liveness probes, resource requests, and rolling updates protect zero-downtime deployments?",
        ["readiness", "liveness", "pod", "rolling", "limit", "quota", "rollback"],
    ),
}


class _AIQualitativeFeedbackSchema(BaseModel):
    overall_feedback: str = Field(min_length=10, max_length=2500)
    per_question_feedback: list[dict[str, object]] = Field(default_factory=list)


def _difficulty_int(label: str) -> int:
    return {"foundational": 2, "standard": 3, "advanced": 4}.get(label, 3)


def _get_owned_session(
    db: Session,
    *,
    session_id: UUID,
    user_id: UUID,
    for_update: bool = False,
) -> MockInterviewSession:
    stmt = (
        select(MockInterviewSession)
        .where(MockInterviewSession.id == session_id)
        .options(
            selectinload(MockInterviewSession.career_role),
            selectinload(MockInterviewSession.project).selectinload(StudentProject.milestones),
            selectinload(MockInterviewSession.questions).selectinload(MockInterviewQuestion.target_skill),
            selectinload(MockInterviewSession.answers).selectinload(MockInterviewAnswer.question),
        )
    )
    if for_update:
        stmt = stmt.execution_options(populate_existing=True)
        if db.bind is not None and db.bind.dialect.name != "sqlite":
            stmt = stmt.with_for_update()
    session = db.scalar(stmt)
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Mock interview session not found",
        )
    if session.user_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to access this interview session",
        )
    return session


def _score_answer_deterministically(
    *,
    prompt_type: str,
    answer_text: str,
    expected_key_points: list[str],
    project_context_terms: list[str],
) -> tuple[RubricBreakdown, float, list[str]]:
    """Deterministically grade answer structure, concept coverage, and project grounding."""
    lower = answer_text.lower()
    words = [w for w in answer_text.split() if w.strip()]
    word_count = len(words)

    # 1. Concept coverage against hidden expected key points
    key_points = [kp.lower() for kp in expected_key_points]
    hits = [kp for kp in expected_key_points if kp.lower() in lower]
    missing = [kp for kp in expected_key_points if kp.lower() not in lower]
    coverage_ratio = (len(hits) / len(key_points)) if key_points else 0.5

    # 2. Engineering depth & problem-solving signals
    reasoning_terms = ("because", "trade-off", "tradeoff", "instead", "prevent", "avoid", "failure", "retry", "index", "test")
    reasoning_hits = sum(1 for t in reasoning_terms if t in lower)

    # 3. Clarity & structured articulation
    clarity_score = 1.5
    if word_count >= 25:
        clarity_score = 3.0
    if word_count >= 50:
        clarity_score = 3.8
    if word_count >= 80 or "\n" in answer_text or ";" in answer_text:
        clarity_score = min(4.8, clarity_score + 0.6)

    tech_corr = round(min(5.0, max(1.0, 1.4 + coverage_ratio * 3.2 + min(0.4, reasoning_hits * 0.1))), 2)
    concept_und = round(min(5.0, max(1.0, 1.5 + coverage_ratio * 3.0 + (0.4 if word_count >= 40 else 0.0))), 2)
    problem_solv = round(min(5.0, max(1.0, 1.5 + min(2.0, reasoning_hits * 0.45) + coverage_ratio * 1.4)), 2)
    practical_app = round(min(5.0, max(1.0, 1.4 + coverage_ratio * 2.4 + (0.8 if word_count >= 45 else 0.2))), 2)

    proj_hits = sum(1 for t in project_context_terms if t and t.lower() in lower)
    if prompt_type == "project_architecture":
        proj_score = round(min(5.0, max(1.2, 1.5 + min(2.2, proj_hits * 0.6) + coverage_ratio * 1.3)), 2)
    else:
        proj_score = round(min(5.0, max(1.8, 2.2 + min(1.5, proj_hits * 0.4) + coverage_ratio * 1.0)), 2)

    rubric = RubricBreakdown(
        technical_correctness=tech_corr,
        conceptual_understanding=concept_und,
        problem_solving=problem_solv,
        practical_application=practical_app,
        communication_clarity=round(clarity_score, 2),
        project_understanding=proj_score,
    )
    overall = round(
        0.25 * rubric.technical_correctness
        + 0.20 * rubric.conceptual_understanding
        + 0.20 * rubric.problem_solving
        + 0.15 * rubric.practical_application
        + 0.10 * rubric.communication_clarity
        + 0.10 * rubric.project_understanding,
        2,
    )
    return rubric, overall, missing[:4]


def _to_session_detail(session: MockInterviewSession) -> MockInterviewSessionDetail:
    is_evaluated = session.status == "evaluated"

    questions_pub = [
        MockInterviewQuestionPublic(
            id=q.id,
            sequence_number=q.sequence_number,
            question_type=q.question_type,
            target_skill_id=q.target_skill_id,
            target_skill_name=q.target_skill.name if q.target_skill else None,
            difficulty=q.difficulty,
            prompt=q.prompt,
            max_score=q.max_score,
        )
        for q in (session.questions or [])
    ]

    evaluations: list[MockInterviewAnswerEvaluation] = []
    if is_evaluated:
        ans_by_qid = {a.question_id: a for a in (session.answers or [])}
        for q in session.questions or []:
            ans = ans_by_qid.get(q.id)
            if ans is None:
                continue
            evaluations.append(
                MockInterviewAnswerEvaluation(
                    question_id=q.id,
                    sequence_number=q.sequence_number,
                    question_type=q.question_type,
                    target_skill_name=q.target_skill.name if q.target_skill else None,
                    prompt=q.prompt,
                    expected_key_points=list(q.expected_key_points or []),
                    answer_text=ans.answer_text,
                    rubric_scores=RubricBreakdown.model_validate(ans.rubric_scores),
                    question_score=ans.question_score,
                    feedback=ans.feedback,
                    improvement_suggestions=list(ans.improvement_suggestions or []),
                    evaluated_at=ans.evaluated_at or ans.submitted_at,
                )
            )

    rubric_summary = (
        RubricBreakdown.model_validate(session.rubric_summary)
        if is_evaluated and session.rubric_summary
        else None
    )

    feedback_dict = session.ai_feedback or {}
    return MockInterviewSessionDetail(
        id=session.id,
        user_id=session.user_id,
        career_role_id=session.career_role_id,
        career_title=session.career_role.title if session.career_role else "Career",
        student_project_id=session.student_project_id,
        difficulty=session.difficulty,
        status=session.status,
        question_count=session.question_count,
        overall_score=session.overall_score,
        rubric_summary=rubric_summary,
        weak_competencies=list(feedback_dict.get("weak_competencies", [])) if is_evaluated else [],
        recommended_learning_tasks=list(feedback_dict.get("recommended_learning_tasks", [])) if is_evaluated else [],
        overall_feedback=feedback_dict.get("overall_feedback") if is_evaluated else None,
        ai_metadata=session.ai_metadata or {},
        questions=questions_pub,
        evaluations=evaluations,
        started_at=session.started_at,
        submitted_at=session.submitted_at,
        evaluated_at=session.evaluated_at,
    )


def create_mock_interview_session(
    db: Session,
    *,
    user_id: UUID,
    payload: MockInterviewCreateRequest,
    idempotency_key: str | None = None,
) -> MockInterviewSessionDetail:
    """Create a role-, skill-gap-, and project-grounded adaptive mock interview session."""
    eff_idem = idempotency_key or payload.idempotency_key
    if eff_idem:
        existing = db.scalar(
            select(MockInterviewSession).where(
                MockInterviewSession.user_id == user_id,
                MockInterviewSession.idempotency_key == eff_idem,
            )
        )
        if existing is not None:
            return _to_session_detail(_get_owned_session(db, session_id=existing.id, user_id=user_id))

    career = db.scalar(
        select(CareerRole)
        .where(CareerRole.id == payload.career_role_id)
        .options(selectinload(CareerRole.role_skills).selectinload(RoleSkill.skill))
    )
    if career is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Career role not found")

    project: StudentProject | None = None
    if payload.student_project_id is not None:
        project = get_owned_project(db, payload.student_project_id, user_id)
    else:
        project = db.scalar(
            select(StudentProject)
            .where(
                StudentProject.user_id == user_id,
                StudentProject.status.in_(("completed", "active", "submitted")),
            )
            .order_by(StudentProject.updated_at.desc())
        )

    snapshots = get_student_skill_snapshots(db, user_id)
    _, _, _, all_gap_items, priority_gaps = calculate_skill_gaps(career, snapshots)
    gap_pool = priority_gaps or all_gap_items

    base_diff = _difficulty_int(payload.difficulty)
    now = datetime.now(timezone.utc)

    session = MockInterviewSession(
        user_id=user_id,
        career_role_id=career.id,
        student_project_id=project.id if project else None,
        difficulty=payload.difficulty,
        status="in_progress",
        question_count=payload.question_count,
        idempotency_key=eff_idem,
        started_at=now,
    )
    db.add(session)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        if eff_idem:
            existing = db.scalar(
                select(MockInterviewSession).where(
                    MockInterviewSession.user_id == user_id,
                    MockInterviewSession.idempotency_key == eff_idem,
                )
            )
            if existing is not None:
                return _to_session_detail(
                    _get_owned_session(db, session_id=existing.id, user_id=user_id)
                )
        raise

    questions_spec: list[tuple[str, UUID | None, int, str, list[str]]] = []

    # Include 1-2 project architecture & trade-off questions if a project exists
    if project is not None:
        stack_desc = ", ".join(project.tech_stack[:4]) if project.tech_stack else career.title
        questions_spec.append(
            (
                "project_architecture",
                None,
                min(5, base_diff + 1),
                (
                    f"Walk through the architecture and key trade-offs of your project '{project.title}' "
                    f"built with {stack_desc}. What failure mode or concurrency risk did you design against?"
                ),
                ["architecture", "boundary", "database", "validation", "failure", "transaction"],
            )
        )

    # Fill remaining slots cleanly from prioritized career skill gaps
    idx = 0
    while len(questions_spec) < payload.question_count and gap_pool:
        g = gap_pool[idx % len(gap_pool)]
        idx += 1
        bank_entry = _SKILL_QUESTION_BANK.get(g.skill_slug)
        if bank_entry:
            prompt, expected = bank_entry
        else:
            prompt = (
                f"In a production {career.title} system, how would you apply {g.skill_name} "
                f"to meet reliability and maintainability standards at proficiency level {g.required_proficiency}/5?"
            )
            expected = [g.skill_name.lower(), "validation", "testing", "trade-off", "monitoring"]

        q_type = "technical_gap" if idx % 2 == 1 else "problem_solving"
        questions_spec.append(
            (
                q_type,
                g.skill_id,
                base_diff,
                prompt,
                expected,
            )
        )

    for seq, (q_type, skill_id, q_diff, prompt, expected_pts) in enumerate(
        questions_spec[: payload.question_count], start=1
    ):
        db.add(
            MockInterviewQuestion(
                session_id=session.id,
                sequence_number=seq,
                question_type=q_type,
                target_skill_id=skill_id,
                difficulty=q_diff,
                prompt=prompt,
                expected_key_points=expected_pts,
                max_score=5.0,
            )
        )

    db.commit()
    return _to_session_detail(_get_owned_session(db, session_id=session.id, user_id=user_id))


def list_mock_interview_sessions(
    db: Session,
    *,
    user_id: UUID,
    limit: int = 20,
    offset: int = 0,
) -> list[MockInterviewSessionSummary]:
    rows = list(
        db.scalars(
            select(MockInterviewSession)
            .where(MockInterviewSession.user_id == user_id)
            .options(selectinload(MockInterviewSession.career_role))
            .order_by(MockInterviewSession.created_at.desc(), MockInterviewSession.id.desc())
            .offset(offset)
            .limit(limit)
        ).all()
    )
    return [
        MockInterviewSessionSummary(
            id=r.id,
            career_role_id=r.career_role_id,
            career_title=r.career_role.title if r.career_role else "Career",
            student_project_id=r.student_project_id,
            difficulty=r.difficulty,
            status=r.status,
            question_count=r.question_count,
            overall_score=r.overall_score,
            started_at=r.started_at,
            submitted_at=r.submitted_at,
            evaluated_at=r.evaluated_at,
        )
        for r in rows
    ]


def submit_and_evaluate_mock_interview(
    db: Session,
    *,
    session_id: UUID,
    user_id: UUID,
    payload: MockInterviewSubmitRequest,
) -> MockInterviewSessionDetail:
    """Submit answers once, compute deterministic rubric scores, and attach AI coaching feedback."""
    enforce_ai_rate_limit("interview_evaluate", user_id=user_id, db=db)

    session = _get_owned_session(
        db,
        session_id=session_id,
        user_id=user_id,
        for_update=True,
    )
    # Re-check under the row lock so only one request evaluates this session.
    if session.status in ("submitted", "evaluated"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Mock interview session has already been submitted and evaluated",
        )
    if session.status == "abandoned":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot submit answers to an abandoned interview session",
        )

    question_map = {q.id: q for q in session.questions}
    seen_q_ids: set[UUID] = set()
    clean_answers: dict[UUID, str] = {}
    injection_warnings: list[str] = []

    for item in payload.answers:
        if item.question_id in seen_q_ids:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Duplicate question_id in interview submission",
            )
        if item.question_id not in question_map:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Submitted question does not belong to this interview session",
            )
        seen_q_ids.add(item.question_id)
        sanitized, warns = sanitize_untrusted_text(item.answer_text, max_chars=5000)
        injection_warnings.extend(warns)
        clean_answers[item.question_id] = sanitized

    if len(seen_q_ids) != len(question_map):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="All interview questions must be answered before submission",
        )

    project_terms: list[str] = []
    if session.project is not None:
        project_terms.append(session.project.title)
        project_terms.extend(session.project.tech_stack or [])

    now = datetime.now(timezone.utc)
    per_question_evals: list[tuple[MockInterviewQuestion, RubricBreakdown, float, list[str], str]] = []
    weak_skill_names: list[str] = []
    weak_skill_slugs: list[str] = []

    for q in session.questions:
        ans_text = clean_answers[q.id]
        rubric, q_score, missing_concepts = _score_answer_deterministically(
            prompt_type=q.question_type,
            answer_text=ans_text,
            expected_key_points=list(q.expected_key_points or []),
            project_context_terms=project_terms,
        )
        skill_label = q.target_skill.name if q.target_skill else q.question_type.replace("_", " ").title()
        if q_score < 3.5:
            weak_skill_names.append(skill_label)
            if q.target_skill and q.target_skill.slug not in weak_skill_slugs:
                weak_skill_slugs.append(q.target_skill.slug)

        suggestions = [
            f"Explicitly cover '{pt}' when discussing {skill_label}." for pt in missing_concepts[:3]
        ] or [f"Add concrete trade-offs or failure scenarios to strengthen your {skill_label} answer."]

        fb = (
            f"Scored {q_score:.2f}/5.0 on {skill_label}. "
            + (
                f"Review key concepts: {', '.join(missing_concepts[:3])}."
                if missing_concepts
                else "Strong alignment with core rubric expectations."
            )
        )
        per_question_evals.append((q, rubric, q_score, suggestions, fb))

    n = len(per_question_evals)
    agg_rubric = RubricBreakdown(
        technical_correctness=round(sum(r.technical_correctness for _, r, _, _, _ in per_question_evals) / n, 2),
        conceptual_understanding=round(sum(r.conceptual_understanding for _, r, _, _, _ in per_question_evals) / n, 2),
        problem_solving=round(sum(r.problem_solving for _, r, _, _, _ in per_question_evals) / n, 2),
        practical_application=round(sum(r.practical_application for _, r, _, _, _ in per_question_evals) / n, 2),
        communication_clarity=round(sum(r.communication_clarity for _, r, _, _, _ in per_question_evals) / n, 2),
        project_understanding=round(sum(r.project_understanding for _, r, _, _, _ in per_question_evals) / n, 2),
    )
    overall_score = round(sum(score for _, _, score, _, _ in per_question_evals) / n, 2)

    recommended_tasks = [
        f"Practice {name} concepts and architecture trade-offs in your active learning roadmap."
        for name in dict.fromkeys(weak_skill_names)
    ] or [f"Proceed to advanced capstone verification for {session.career_role.title}."]

    fallback_overall = (
        f"Completed {session.career_role.title} mock interview ({session.difficulty}) with an overall rubric score "
        f"of {overall_score:.2f}/5.0. "
        + (
            f"Focus follow-up preparation on: {', '.join(dict.fromkeys(weak_skill_names))}."
            if weak_skill_names
            else "All evaluated competencies met solid intermediate standards."
        )
    )

    ai_context = {
        "career_role": session.career_role.title,
        "difficulty": session.difficulty,
        "overall_score": overall_score,
        "rubric_summary": agg_rubric.model_dump(),
        "weak_competencies": list(dict.fromkeys(weak_skill_names)),
        "items": [
            {
                "seq": q.sequence_number,
                "prompt": q.prompt,
                "score": q_score,
                "answer_excerpt": wrap_untrusted_data(f"answer_{q.sequence_number}", clean_answers[q.id][:500]),
            }
            for q, _, q_score, _, _ in per_question_evals
        ],
    }

    ai_feedback_obj, ai_meta = invoke_structured_ai(
        system_prompt=(
            "You are a senior technical interviewer giving constructive coaching feedback. "
            "Do NOT alter numeric scores. Return JSON with 'overall_feedback' (string) "
            "and 'per_question_feedback' (list of {sequence_number, feedback})."
        ),
        user_payload=ai_context,
        response_schema=_AIQualitativeFeedbackSchema,
        fallback_factory=lambda: _AIQualitativeFeedbackSchema(
            overall_feedback=fallback_overall,
            per_question_feedback=[],
        ),
    )

    ai_per_q = {
        int(item["sequence_number"]): str(item["feedback"]).strip()
        for item in ai_feedback_obj.per_question_feedback
        if isinstance(item, dict)
        and isinstance(item.get("sequence_number"), int)
        and not isinstance(item.get("sequence_number"), bool)
        and isinstance(item.get("feedback"), str)
        and item.get("feedback", "").strip()
    }

    for q, rubric, q_score, suggestions, det_fb in per_question_evals:
        db.add(
            MockInterviewAnswer(
                session_id=session.id,
                question_id=q.id,
                answer_text=clean_answers[q.id],
                rubric_scores=rubric.model_dump(),
                question_score=q_score,
                feedback=ai_per_q.get(q.sequence_number) or det_fb,
                improvement_suggestions=suggestions,
                submitted_at=now,
                evaluated_at=now,
            )
        )

    session.status = "evaluated"
    session.submitted_at = now
    session.evaluated_at = now
    session.overall_score = overall_score
    session.rubric_summary = agg_rubric.model_dump()
    session.recommended_skill_slugs = weak_skill_slugs
    session.ai_feedback = {
        "overall_feedback": ai_feedback_obj.overall_feedback,
        "weak_competencies": list(dict.fromkeys(weak_skill_names)),
        "recommended_learning_tasks": recommended_tasks,
    }
    meta_dict = ai_meta.to_dict()
    if injection_warnings:
        meta_dict["warnings"] = list(dict.fromkeys([*meta_dict.get("warnings", []), *injection_warnings]))
    session.ai_metadata = meta_dict

    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        session_status = db.scalar(
            select(MockInterviewSession.status).where(MockInterviewSession.id == session_id)
        )
        answer_count = db.scalar(
            select(func.count())
            .select_from(MockInterviewAnswer)
            .where(MockInterviewAnswer.session_id == session_id)
        )
        if session_status in ("submitted", "evaluated") or (answer_count or 0) > 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Mock interview session has already been submitted and evaluated",
            )
        raise

    # Flow E: Mock Interview -> Adaptive Roadmap remediation hook (isolated savepoint so failure never corrupts interview)
    if weak_skill_slugs:
        try:
            from app.services.roadmap_adapt import adapt_active_roadmaps_for_user

            with db.begin_nested():
                adapt_active_roadmaps_for_user(
                    db,
                    user_id=user_id,
                    reason=f"Mock interview evaluation identified gaps in {', '.join(weak_skill_slugs)}",
                    trigger_type="interview_feedback",
                    focus_skill_slugs=weak_skill_slugs,
                    commit=False,
                )
        except Exception as exc:
            logger.warning(
                "Roadmap adaptation skipped after mock interview session_id=%s err=%s",
                session.id,
                type(exc).__name__,
            )

    db.commit()
    return _to_session_detail(_get_owned_session(db, session_id=session.id, user_id=user_id))
