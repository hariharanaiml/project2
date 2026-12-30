from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.project import ProjectTemplate, StudentProject
from app.models.user import User
from app.schemas.project import (
    DefaultMilestoneSpec,
    ProjectCreateRequest,
    ProjectEvidenceSubmissionPublic,
    ProjectEvidenceSubmitRequest,
    ProjectMentorLogPublic,
    ProjectMentorRequest,
    ProjectMilestonePublic,
    ProjectMilestoneUpdateRequest,
    ProjectRecommendationsResponse,
    ProjectStatusUpdateRequest,
    ProjectTemplatePublic,
    StudentProjectDetail,
    StudentProjectSummary,
)
from app.services.project_mentor import ask_project_mentor, list_project_mentor_history
from app.services.project_recommender import recommend_projects_for_student
from app.services.project_service import (
    create_student_project,
    get_owned_project,
    submit_project_evidence,
    update_project_milestone,
    update_project_status,
)

router = APIRouter()
milestones_router = APIRouter()


def _to_project_detail(project: StudentProject) -> StudentProjectDetail:
    milestones = [
        ProjectMilestonePublic(
            id=m.id,
            student_project_id=m.student_project_id,
            sequence_number=m.sequence_number,
            title=m.title,
            description=m.description,
            status=m.status,
            target_skill_id=m.target_skill_id,
            target_skill_name=m.target_skill.name if m.target_skill else None,
            estimated_hours=m.estimated_hours,
            completion_notes=m.completion_notes,
            completed_at=m.completed_at,
        )
        for m in (project.milestones or [])
    ]
    submissions = [
        ProjectEvidenceSubmissionPublic.model_validate(s)
        for s in (project.evidence_submissions or [])
    ]

    return StudentProjectDetail(
        id=project.id,
        user_id=project.user_id,
        career_role_id=project.career_role_id,
        career_title=project.career_role.title,
        career_category=project.career_role.category,
        project_template_id=project.project_template_id,
        title=project.title,
        description=project.description,
        difficulty=project.difficulty,
        status=project.status,
        progress_pct=project.progress_pct,
        estimated_hours=project.estimated_hours,
        tech_stack=list(project.tech_stack or []),
        target_skill_slugs=list(project.target_skill_slugs or []),
        learning_outcomes=list(project.learning_outcomes or []),
        repository_url=project.repository_url,
        demo_url=project.demo_url,
        started_at=project.started_at,
        submitted_at=project.submitted_at,
        completed_at=project.completed_at,
        created_at=project.created_at,
        updated_at=project.updated_at,
        milestones=milestones,
        evidence_submissions=submissions,
    )


@router.get("/recommendations", response_model=ProjectRecommendationsResponse)
def get_project_recommendations(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    career_role_id: UUID | None = Query(default=None),
    limit: int = Query(default=10, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
) -> ProjectRecommendationsResponse:
    """Recommend career-aligned projects ranked deterministically by student skill gaps."""
    # AI quota is consumed per real provider attempt inside the recommender, with
    # an explicit bounded provider-call budget per request.
    try:
        return recommend_projects_for_student(
            db,
            current_user.id,
            career_role_id=career_role_id,
            limit=limit,
            offset=offset,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/templates/{template_id}", response_model=ProjectTemplatePublic)
def get_project_template_detail(
    template_id: UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ProjectTemplatePublic:
    """Retrieve a structured project template definition from the catalogue."""
    tpl = db.scalar(
        select(ProjectTemplate)
        .where(ProjectTemplate.id == template_id)
        .options(selectinload(ProjectTemplate.career_role))
    )
    if tpl is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project template not found")

    return ProjectTemplatePublic(
        id=tpl.id,
        career_role_id=tpl.career_role_id,
        career_title=tpl.career_role.title if tpl.career_role else "",
        slug=tpl.slug,
        title=tpl.title,
        description=tpl.description,
        difficulty=tpl.difficulty,
        estimated_hours=tpl.estimated_hours,
        suggested_tech_stack=list(tpl.suggested_tech_stack or []),
        required_skill_slugs=list(tpl.required_skill_slugs or []),
        developed_skill_slugs=list(tpl.developed_skill_slugs or []),
        learning_outcomes=list(tpl.learning_outcomes or []),
        default_milestones=[DefaultMilestoneSpec.model_validate(m) for m in (tpl.default_milestones or [])],
    )


@router.get("", response_model=list[StudentProjectSummary])
def list_my_projects(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[StudentProjectSummary]:
    """List the authenticated student's projects with pagination and optional status filter."""
    stmt = (
        select(StudentProject)
        .where(StudentProject.user_id == current_user.id)
        .options(
            joinedload(StudentProject.career_role),
            selectinload(StudentProject.milestones),
        )
        .order_by(StudentProject.updated_at.desc(), StudentProject.id.desc())
    )
    if status_filter:
        stmt = stmt.where(StudentProject.status == status_filter)

    rows = list(db.scalars(stmt.offset(offset).limit(limit)).all())
    return [
        StudentProjectSummary(
            id=p.id,
            career_role_id=p.career_role_id,
            career_title=p.career_role.title if p.career_role else "Career",
            project_template_id=p.project_template_id,
            title=p.title,
            description=p.description,
            difficulty=p.difficulty,
            status=p.status,
            progress_pct=p.progress_pct,
            estimated_hours=p.estimated_hours,
            tech_stack=list(p.tech_stack or []),
            repository_url=p.repository_url,
            demo_url=p.demo_url,
            milestone_count=len(p.milestones or []),
            completed_milestone_count=sum(1 for m in (p.milestones or []) if m.status == "completed"),
            created_at=p.created_at,
            updated_at=p.updated_at,
        )
        for p in rows
    ]


@router.post("", response_model=StudentProjectDetail, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    idempotency_header: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> StudentProjectDetail:
    """Select a recommended project or create a custom project for the authenticated student."""
    project = create_student_project(
        db,
        current_user.id,
        payload,
        idempotency_key=idempotency_header,
    )
    return _to_project_detail(project)


@router.get("/{project_id}", response_model=StudentProjectDetail)
def get_project(
    project_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> StudentProjectDetail:
    """Get detailed information, milestones, and submissions for an owned project."""
    project = get_owned_project(db, project_id, current_user.id)
    return _to_project_detail(project)


@router.patch("/{project_id}/status", response_model=StudentProjectDetail)
def patch_project_status(
    project_id: UUID,
    payload: ProjectStatusUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> StudentProjectDetail:
    """Transition a student project through valid lifecycle statuses."""
    project = update_project_status(db, project_id, current_user.id, payload)
    return _to_project_detail(project)


@router.post("/{project_id}/evidence", response_model=ProjectEvidenceSubmissionPublic, status_code=status.HTTP_201_CREATED)
def post_project_evidence(
    project_id: UUID,
    payload: ProjectEvidenceSubmitRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    idempotency_header: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> ProjectEvidenceSubmissionPublic:
    """Submit completion or milestone evidence for a student project."""
    sub = submit_project_evidence(
        db,
        project_id,
        current_user.id,
        payload,
        idempotency_key=idempotency_header,
    )
    return ProjectEvidenceSubmissionPublic.model_validate(sub)


@router.post("/{project_id}/mentor", response_model=ProjectMentorLogPublic, status_code=status.HTTP_201_CREATED)
def post_project_mentor(
    project_id: UUID,
    payload: ProjectMentorRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ProjectMentorLogPublic:
    """Request structured AI Project Mentor guidance grounded in project state and career gaps."""
    return ask_project_mentor(
        db,
        project_id=project_id,
        user_id=current_user.id,
        payload=payload,
    )


@router.get("/{project_id}/mentor/history", response_model=list[ProjectMentorLogPublic])
def get_project_mentor_history(
    project_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[ProjectMentorLogPublic]:
    """List paginated AI Project Mentor interactions for an owned project."""
    return list_project_mentor_history(
        db,
        project_id=project_id,
        user_id=current_user.id,
        limit=limit,
        offset=offset,
    )


@milestones_router.patch("/{milestone_id}", response_model=ProjectMilestonePublic)
def patch_milestone_status(
    milestone_id: UUID,
    payload: ProjectMilestoneUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ProjectMilestonePublic:
    """Update a milestone status and completion notes, recomputing project progress."""
    milestone, _ = update_project_milestone(db, milestone_id, current_user.id, payload)
    return ProjectMilestonePublic(
        id=milestone.id,
        student_project_id=milestone.student_project_id,
        sequence_number=milestone.sequence_number,
        title=milestone.title,
        description=milestone.description,
        status=milestone.status,
        target_skill_id=milestone.target_skill_id,
        target_skill_name=milestone.target_skill.name if milestone.target_skill else None,
        estimated_hours=milestone.estimated_hours,
        completion_notes=milestone.completion_notes,
        completed_at=milestone.completed_at,
    )
