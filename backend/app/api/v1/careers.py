from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.assessment import Assessment, AssessmentQuestion
from app.models.career import CareerRole, RoleSkill
from app.models.user import User
from app.schemas.assessment import AssessmentPublic, AssessmentQuestionPublic
from app.schemas.career import (
    CareerRoleDetail,
    CareerRoleSummary,
    ExampleProjectSchema,
    RoleSkillPublic,
)
from app.services.skill_intelligence import required_proficiency_label

router = APIRouter()


def _to_role_skill_public(rs: RoleSkill) -> RoleSkillPublic:
    return RoleSkillPublic(
        skill_id=rs.skill_id,
        skill_slug=rs.skill.slug,
        skill_name=rs.skill.name,
        skill_category=rs.skill.category,
        required_proficiency=rs.required_proficiency,
        required_proficiency_label=required_proficiency_label(rs.required_proficiency),
        importance_weight=rs.importance_weight,
        importance_label=rs.importance_label,
    )


@router.get("", response_model=list[CareerRoleSummary])
def list_careers(
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    search: str | None = Query(default=None, max_length=100),
    category: str | None = Query(default=None, max_length=100),
) -> list[CareerRoleSummary]:
    """List career roles with optional search and category filters."""
    careers = list(
        db.scalars(
            select(CareerRole)
            .options(
                selectinload(CareerRole.role_skills).selectinload(RoleSkill.skill),
                selectinload(CareerRole.assessment),
            )
            .order_by(CareerRole.title)
        ).all()
    )

    if category and category.strip() and category.strip().lower() != "all":
        cat_lower = category.strip().lower()
        careers = [c for c in careers if c.category.lower() == cat_lower]

    if search and search.strip():
        q = search.strip().lower()
        filtered: list[CareerRole] = []
        for c in careers:
            skill_names = " ".join(rs.skill.name.lower() for rs in c.role_skills)
            tools = " ".join((c.typical_tools or [])).lower()
            if (
                q in c.title.lower()
                or q in c.description.lower()
                or q in c.category.lower()
                or q in skill_names
                or q in tools
            ):
                filtered.append(c)
        careers = filtered

    result: list[CareerRoleSummary] = []
    for c in careers:
        sorted_skills = sorted(c.role_skills, key=lambda rs: rs.importance_weight, reverse=True)
        result.append(
            CareerRoleSummary(
                id=c.id,
                slug=c.slug,
                title=c.title,
                category=c.category,
                description=c.description,
                typical_tools=c.typical_tools or [],
                top_skills=[_to_role_skill_public(rs) for rs in sorted_skills[:4]],
                has_assessment=c.assessment is not None,
            )
        )
    return result


@router.get("/{career_id}", response_model=CareerRoleDetail)
def get_career_detail(
    career_id: UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> CareerRoleDetail:
    """Return full details for a career role."""
    career = db.scalar(
        select(CareerRole)
        .where(CareerRole.id == career_id)
        .options(
            selectinload(CareerRole.role_skills).selectinload(RoleSkill.skill),
            selectinload(CareerRole.assessment).selectinload(Assessment.questions),
        )
    )
    if career is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Career role not found")

    sorted_skills = sorted(career.role_skills, key=lambda rs: rs.importance_weight, reverse=True)
    return CareerRoleDetail(
        id=career.id,
        slug=career.slug,
        title=career.title,
        category=career.category,
        description=career.description,
        responsibilities=career.responsibilities or [],
        recommended_beginner_knowledge=career.recommended_beginner_knowledge or [],
        typical_tools=career.typical_tools or [],
        example_projects=[ExampleProjectSchema(**proj) for proj in (career.example_projects or [])],
        required_skills=[_to_role_skill_public(rs) for rs in sorted_skills],
        assessment_id=career.assessment.id if career.assessment else None,
        question_count=len(career.assessment.questions) if career.assessment else 0,
    )


@router.get("/{career_id}/skills", response_model=list[RoleSkillPublic])
def get_career_skills(
    career_id: UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[RoleSkillPublic]:
    """Return required skills and proficiency weights for a career role."""
    career = db.scalar(
        select(CareerRole)
        .where(CareerRole.id == career_id)
        .options(selectinload(CareerRole.role_skills).selectinload(RoleSkill.skill))
    )
    if career is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Career role not found")

    sorted_skills = sorted(career.role_skills, key=lambda rs: rs.importance_weight, reverse=True)
    return [_to_role_skill_public(rs) for rs in sorted_skills]


@router.get("/{career_id}/assessment", response_model=AssessmentPublic)
def get_career_assessment(
    career_id: UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> AssessmentPublic:
    """Return assessment questions for a career WITHOUT exposing correct answers or explanations."""
    career = db.scalar(
        select(CareerRole)
        .where(CareerRole.id == career_id)
        .options(
            selectinload(CareerRole.assessment)
            .selectinload(Assessment.questions)
            .selectinload(AssessmentQuestion.skill)
        )
    )
    if career is None or career.assessment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assessment not found")

    assessment = career.assessment
    questions = sorted(assessment.questions, key=lambda q: q.order_index)
    return AssessmentPublic(
        id=assessment.id,
        career_role_id=career.id,
        career_title=career.title,
        title=assessment.title,
        description=assessment.description,
        estimated_minutes=assessment.estimated_minutes,
        question_count=len(questions),
        questions=[
            AssessmentQuestionPublic(
                id=q.id,
                skill_id=q.skill_id,
                skill_name=q.skill.name,
                prompt=q.prompt,
                options=q.options,
                difficulty=q.difficulty,
                order_index=q.order_index,
            )
            for q in questions
        ],
    )
