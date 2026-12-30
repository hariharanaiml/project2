from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.rate_limit import enforce_ai_rate_limit
from app.models.career import CareerRole, RoleSkill
from app.models.user import User
from app.schemas.intelligence import (
    CareerMatchesResponse,
    SkillGapAnalysisResponse,
    StudentSkillPublic,
)
from app.schemas.project import (
    EvidenceRejectRequest,
    EvidenceVerifyRequest,
    SkillEvidenceHistoryResponse,
    SkillEvidenceRecordPublic,
    SkillPassportSummary,
)
from app.services.ai_insights import enrich_career_match_insight, generate_skill_gap_insights
from app.services.career_matching import compute_career_matches
from app.services.skill_gap import calculate_skill_gaps
from app.services.skill_intelligence import get_student_skill_snapshots, proficiency_label
from app.services.skill_passport import (
    get_skill_evidence_history,
    get_student_skill_passport,
    reject_candidate_evidence_record,
    verify_candidate_evidence_record,
)

router = APIRouter()


@router.get("/me/skills", response_model=list[StudentSkillPublic])
def get_my_skills(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[StudentSkillPublic]:
    """Return the authenticated student's tracked skills with explicit evidence sources."""
    snapshots = get_student_skill_snapshots(db, current_user.id)
    items = [
        StudentSkillPublic(
            skill_id=snap.skill_id,
            skill_slug=snap.skill_slug,
            skill_name=snap.skill_name,
            skill_category=snap.skill_category,
            proficiency_level=snap.proficiency_level,
            proficiency_label=proficiency_label(snap.proficiency_level),
            evidence_source=snap.evidence_source,
            is_verified=snap.is_verified,
            assessment_score_pct=snap.assessment_score_pct,
            last_assessed_at=snap.last_assessed_at,
        )
        for snap in snapshots.values()
    ]
    items.sort(
        key=lambda i: (
            not i.is_verified,
            -(i.proficiency_level or 0.0),
            i.skill_name,
            i.skill_slug,
        )
    )
    return items


@router.get("/me/career-matches", response_model=CareerMatchesResponse)
def get_my_career_matches(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> CareerMatchesResponse:
    """Return deterministic ranked career matches for the authenticated student."""
    enforce_ai_rate_limit(
        "career_matches",
        user_id=current_user.id,
        db=db,
        require_provider=True,
    )
    raw_matches = compute_career_matches(db, current_user.id)
    enriched = [
        enrich_career_match_insight(m, db=db, user_id=current_user.id)
        for m in raw_matches
    ]
    return CareerMatchesResponse(
        disclaimer=(
            "Match scores reflect your current skill evidence, declared interests, and career preference "
            "alignment—not employment probability."
        ),
        matches=enriched,
    )


@router.get("/me/career-matches/{career_id}/skill-gaps", response_model=SkillGapAnalysisResponse)
def get_my_career_skill_gaps(
    career_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> SkillGapAnalysisResponse:
    """Return deterministic skill gap analysis for the authenticated student against a career role."""
    career = db.scalar(
        select(CareerRole)
        .where(CareerRole.id == career_id)
        .options(selectinload(CareerRole.role_skills).selectinload(RoleSkill.skill))
    )
    if career is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Career role not found")

    enforce_ai_rate_limit(
        "skill_gap_insights",
        user_id=current_user.id,
        db=db,
        require_provider=True,
    )
    snapshots = get_student_skill_snapshots(db, current_user.id)
    overall_gap, readiness_pct, coverage_pct, skills, priority_skills = calculate_skill_gaps(
        career, snapshots
    )
    insights = generate_skill_gap_insights(
        career_title=career.title,
        overall_gap_score=overall_gap,
        evidence_coverage_pct=coverage_pct,
        skills=skills,
        priority_skills=priority_skills,
        db=db,
        user_id=current_user.id,
    )

    return SkillGapAnalysisResponse(
        career_role_id=career.id,
        career_title=career.title,
        career_category=career.category,
        overall_gap_score=overall_gap,
        readiness_alignment_pct=readiness_pct,
        evidence_coverage_pct=coverage_pct,
        skills=skills,
        priority_skills=priority_skills,
        insights=insights,
    )


@router.get("/me/skill-passport", response_model=SkillPassportSummary)
def get_my_skill_passport(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> SkillPassportSummary:
    """Return the authenticated student's auditable Evidence-Based Skill Passport."""
    return get_student_skill_passport(db, current_user.id, limit=limit, offset=offset)


@router.get("/me/skill-passport/skills/{skill_id}", response_model=SkillEvidenceHistoryResponse)
def get_my_skill_evidence_history(
    skill_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> SkillEvidenceHistoryResponse:
    """Return a paginated auditable evidence timeline for a single skill."""
    return get_skill_evidence_history(
        db,
        user_id=current_user.id,
        skill_id=skill_id,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/me/skill-passport/records/{record_id}/verify",
    response_model=SkillEvidenceRecordPublic,
)
def verify_my_skill_evidence_record(
    record_id: UUID,
    payload: EvidenceVerifyRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> SkillEvidenceRecordPublic:
    """Promote candidate evidence to verified when corroborated by a completed project or assessment."""
    return verify_candidate_evidence_record(
        db,
        record_id=record_id,
        user_id=current_user.id,
        payload=payload,
    )


@router.post(
    "/me/skill-passport/records/{record_id}/reject",
    response_model=SkillEvidenceRecordPublic,
)
def reject_my_skill_evidence_record(
    record_id: UUID,
    payload: EvidenceRejectRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> SkillEvidenceRecordPublic:
    """Dismiss a candidate or unverified evidence record without altering verified skills."""
    return reject_candidate_evidence_record(
        db,
        record_id=record_id,
        user_id=current_user.id,
        payload=payload,
    )
