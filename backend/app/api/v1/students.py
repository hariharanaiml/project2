from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.career import Skill
from app.models.student_profile import StudentProfile
from app.models.user import User
from app.schemas.student import (
    OnboardingCompleteRequest,
    OnboardingStatusResponse,
    StudentProfilePublic,
    StudentProfileUpdate,
)
from app.services.skill_intelligence import match_self_reported_skills
from app.services.skill_passport import sync_self_reported_passport_records

router = APIRouter()


@router.get("/me", response_model=StudentProfilePublic)
def get_my_profile(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db),
) -> StudentProfile:
    profile = db.scalar(select(StudentProfile).where(StudentProfile.user_id == current_user.id))
    if not profile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Student profile not found",
        )
    return profile


@router.put("/me", response_model=StudentProfilePublic)
def update_my_profile(
    payload: StudentProfileUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db),
) -> StudentProfile:
    profile = db.scalar(select(StudentProfile).where(StudentProfile.user_id == current_user.id))
    if not profile:
        profile = StudentProfile(user_id=current_user.id)
        db.add(profile)

    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(profile, field, value)

    if payload.full_name:
        current_user.full_name = payload.full_name

    if "self_reported_skills" in update_data and profile.self_reported_skills:
        all_skills = list(db.scalars(select(Skill)).all())
        matched_ids = match_self_reported_skills(profile.self_reported_skills, all_skills)
        sync_self_reported_passport_records(db, user_id=current_user.id, skill_ids=matched_ids)

    if any(k in update_data for k in ("weekly_learning_hours", "target_timeline")):
        from app.services.roadmap_adapt import adapt_active_roadmaps_for_user
        from app.services.roadmap_engine import parse_timeline_to_weeks

        new_weeks = (
            parse_timeline_to_weeks(profile.target_timeline)
            if "target_timeline" in update_data
            else None
        )
        adapt_active_roadmaps_for_user(
            db,
            user_id=current_user.id,
            reason="Student profile schedule preferences updated",
            trigger_type="profile_change",
            new_weekly_learning_hours=profile.weekly_learning_hours if "weekly_learning_hours" in update_data else None,
            new_target_timeline_weeks=new_weeks,
            commit=False,
        )

    db.commit()
    db.refresh(profile)
    return profile


@router.get("/me/onboarding-status", response_model=OnboardingStatusResponse)
def get_onboarding_status(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db),
) -> OnboardingStatusResponse:
    profile = db.scalar(select(StudentProfile).where(StudentProfile.user_id == current_user.id))
    if not profile:
        return OnboardingStatusResponse(has_profile=False, onboarding_completed=False)

    return OnboardingStatusResponse(
        has_profile=True,
        onboarding_completed=profile.onboarding_completed,
    )


@router.post("/me/complete-onboarding", response_model=StudentProfilePublic)
def complete_onboarding(
    payload: OnboardingCompleteRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db),
) -> StudentProfile:
    profile = db.scalar(select(StudentProfile).where(StudentProfile.user_id == current_user.id))
    if not profile:
        profile = StudentProfile(user_id=current_user.id)
        db.add(profile)

    profile.full_name = payload.full_name
    profile.education_level = payload.education_level
    profile.degree = payload.degree
    profile.specialization = payload.specialization
    profile.institution = payload.institution
    profile.graduation_year = payload.graduation_year
    profile.current_year_of_study = payload.current_year_of_study
    profile.interests = payload.interests
    profile.self_reported_skills = payload.self_reported_skills
    profile.preferred_career = payload.preferred_career
    profile.weekly_learning_hours = payload.weekly_learning_hours
    profile.target_timeline = payload.target_timeline
    profile.onboarding_completed = True

    current_user.full_name = payload.full_name

    if payload.self_reported_skills:
        all_skills = list(db.scalars(select(Skill)).all())
        matched_ids = match_self_reported_skills(payload.self_reported_skills, all_skills)
        sync_self_reported_passport_records(db, user_id=current_user.id, skill_ids=matched_ids)

    db.commit()
    db.refresh(profile)
    return profile
