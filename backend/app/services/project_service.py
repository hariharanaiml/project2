"""Project Lifecycle, Milestone & Evidence Management Service."""

from datetime import datetime, timezone
import logging
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, selectinload

from app.models.career import CareerRole, Skill
from app.models.project import (
    ProjectEvidenceSubmission,
    ProjectMilestone,
    ProjectTemplate,
    StudentProject,
)
from app.models.student_profile import StudentProfile
from app.schemas.project import (
    ProjectCreateRequest,
    ProjectEvidenceSubmitRequest,
    ProjectMilestoneUpdateRequest,
    ProjectStatusUpdateRequest,
)
from app.services.roadmap_engine import RoadmapLockTimeoutError
from app.services.skill_passport import (
    emit_meaningful_evidence_signal,
    project_has_verified_completion_evidence,
    record_project_verified_evidence,
)

logger = logging.getLogger("careeros.projects")

PROJECT_MUTATION_LOCK_TIMEOUT_MS = 5000
PROJECT_BUSY_DETAIL = "Project is busy. Retry the request."


def _pg_sqlstate(exc: OperationalError) -> str | None:
    orig = getattr(exc, "orig", None)
    return getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)

ALLOWED_PROJECT_TRANSITIONS: dict[str, set[str]] = {
    "planned": {"active", "archived", "planned"},
    "active": {"submitted", "archived", "planned", "active"},
    "submitted": {"completed", "active", "archived", "submitted"},
    "completed": {"archived", "completed"},
    "archived": {"active", "archived"},
}

ALLOWED_MILESTONE_TRANSITIONS: dict[str, set[str]] = {
    "pending": {"in_progress", "completed", "skipped", "pending"},
    "in_progress": {"pending", "completed", "skipped", "in_progress"},
    "completed": {"pending", "completed"},
    "skipped": {"pending", "skipped"},
}


def get_owned_project(db: Session, project_id: UUID, user_id: UUID) -> StudentProject:
    project = db.scalar(
        select(StudentProject)
        .where(StudentProject.id == project_id)
        .options(
            selectinload(StudentProject.career_role),
            selectinload(StudentProject.milestones).selectinload(ProjectMilestone.target_skill),
            selectinload(StudentProject.evidence_submissions),
        )
    )
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    if project.user_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to access this project",
        )
    return project


def _get_owned_project_for_update(
    db: Session,
    project_id: UUID,
    user_id: UUID,
    *,
    timeout_ms: int | None = None,
) -> StudentProject:
    """Load an owned project under a row lock with fresh related state."""
    stmt = (
        select(StudentProject)
        .where(StudentProject.id == project_id)
        .options(
            selectinload(StudentProject.career_role),
            selectinload(StudentProject.milestones).selectinload(ProjectMilestone.target_skill),
            selectinload(StudentProject.evidence_submissions),
        )
        .execution_options(populate_existing=True)
    )
    bind = db.get_bind()
    dialect_name = getattr(getattr(bind, "dialect", None), "name", "")
    if dialect_name == "postgresql":
        effective_timeout_ms = (
            PROJECT_MUTATION_LOCK_TIMEOUT_MS if timeout_ms is None else timeout_ms
        )
        previous_timeout = db.execute(
            text("SELECT current_setting('lock_timeout')")
        ).scalar_one()
        db.execute(
            text("SELECT set_config('lock_timeout', :timeout, true)"),
            {"timeout": f"{int(effective_timeout_ms)}ms"},
        )
        try:
            project = db.scalar(stmt.with_for_update())
        except OperationalError as exc:
            db.rollback()
            if _pg_sqlstate(exc) in ("55P03", "57014") or "lock timeout" in str(exc).lower():
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=PROJECT_BUSY_DETAIL,
                ) from exc
            raise
        db.execute(
            text("SELECT set_config('lock_timeout', :previous, true)"),
            {"previous": str(previous_timeout)},
        )
    else:
        project = db.scalar(stmt)
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    if project.user_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to access this project",
        )
    return project


def _recalculate_project_progress(project: StudentProject) -> float:
    milestones = project.milestones or []
    if not milestones:
        return project.progress_pct
    completed = sum(1 for m in milestones if m.status == "completed")
    return round((completed / len(milestones)) * 100.0, 1)


def _finalize_project_completion(project: StudentProject, *, now: datetime) -> None:
    """Mark remaining milestones completed and align progress with completed status."""
    for milestone in project.milestones or []:
        if milestone.status != "completed":
            milestone.status = "completed"
            if milestone.completed_at is None:
                milestone.completed_at = now
            if not milestone.completion_notes:
                milestone.completion_notes = (
                    "Completed as part of verified project completion."
                )
        elif milestone.completed_at is None:
            milestone.completed_at = now
    project.progress_pct = 100.0


def create_student_project(
    db: Session,
    user_id: UUID,
    payload: ProjectCreateRequest,
    *,
    idempotency_key: str | None = None,
) -> StudentProject:
    """Create a student project from a template or custom definition atomically."""
    effective_idem = idempotency_key or payload.idempotency_key
    if effective_idem:
        existing = db.scalar(
            select(StudentProject).where(
                StudentProject.user_id == user_id,
                StudentProject.idempotency_key == effective_idem,
            )
        )
        if existing is not None:
            return get_owned_project(db, existing.id, user_id)

    template: ProjectTemplate | None = None
    if payload.project_template_id is not None:
        template = db.scalar(
            select(ProjectTemplate).where(ProjectTemplate.id == payload.project_template_id)
        )
        if template is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Project template not found"
            )

    career_id = payload.career_role_id or (template.career_role_id if template else None)
    if career_id is None:
        profile = db.scalar(select(StudentProfile).where(StudentProfile.user_id == user_id))
        careers = list(db.scalars(select(CareerRole)).all())
        if profile and profile.preferred_career:
            pref = profile.preferred_career.lower()
            matched = next((c for c in careers if c.title.lower() == pref), None)
            if matched:
                career_id = matched.id
        if career_id is None and careers:
            career_id = careers[0].id

    if career_id is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="career_role_id or project_template_id is required",
        )

    career = db.scalar(select(CareerRole).where(CareerRole.id == career_id))
    if career is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Career role not found")

    if template is None and (not payload.title or not payload.description):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Custom projects require both title and description",
        )

    now = datetime.now(timezone.utc)
    initial_status = "active" if payload.start_immediately else "planned"

    project = StudentProject(
        user_id=user_id,
        career_role_id=career.id,
        project_template_id=template.id if template else None,
        title=payload.title or (template.title if template else "Untitled Project"),
        description=payload.description or (template.description if template else ""),
        difficulty=payload.difficulty if template is None else template.difficulty,
        status=initial_status,
        progress_pct=0.0,
        estimated_hours=payload.estimated_hours if template is None else template.estimated_hours,
        tech_stack=payload.tech_stack or (list(template.suggested_tech_stack) if template else []),
        target_skill_slugs=payload.target_skill_slugs or (list(template.developed_skill_slugs) if template else []),
        learning_outcomes=payload.learning_outcomes or (list(template.learning_outcomes) if template else []),
        repository_url=payload.repository_url,
        demo_url=payload.demo_url,
        idempotency_key=effective_idem,
        started_at=now if initial_status == "active" else None,
    )
    db.add(project)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        if effective_idem:
            existing = db.scalar(
                select(StudentProject).where(
                    StudentProject.user_id == user_id,
                    StudentProject.idempotency_key == effective_idem,
                )
            )
            if existing is not None:
                return get_owned_project(db, existing.id, user_id)
        raise

    skills_by_slug = {s.slug: s.id for s in db.scalars(select(Skill)).all()}
    if payload.milestones:
        for idx, m in enumerate(payload.milestones, start=1):
            db.add(
                ProjectMilestone(
                    student_project_id=project.id,
                    sequence_number=idx,
                    title=m.title,
                    description=m.description,
                    status="pending",
                    target_skill_id=m.target_skill_id,
                    estimated_hours=m.estimated_hours,
                )
            )
    elif template and template.default_milestones:
        for idx, m in enumerate(template.default_milestones, start=1):
            slug = m.get("target_skill_slug")
            db.add(
                ProjectMilestone(
                    student_project_id=project.id,
                    sequence_number=idx,
                    title=m.get("title", f"Milestone {idx}"),
                    description=m.get("description", ""),
                    status="pending",
                    target_skill_id=skills_by_slug.get(slug) if slug else None,
                    estimated_hours=float(m.get("estimated_hours", 3.0)),
                )
            )

    db.commit()
    return get_owned_project(db, project.id, user_id)


def update_project_status(
    db: Session,
    project_id: UUID,
    user_id: UUID,
    payload: ProjectStatusUpdateRequest,
) -> StudentProject:
    project = _get_owned_project_for_update(db, project_id, user_id)
    allowed = ALLOWED_PROJECT_TRANSITIONS.get(project.status, set())
    if payload.status not in allowed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Invalid project status transition from '{project.status}' to '{payload.status}'",
        )

    old_status = project.status
    now = datetime.now(timezone.utc)
    if payload.status == "completed" and not project_has_verified_completion_evidence(project):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Submit verified project completion evidence before marking a project completed",
        )

    project.status = payload.status
    if payload.repository_url is not None:
        project.repository_url = payload.repository_url
    if payload.demo_url is not None:
        project.demo_url = payload.demo_url
    if payload.status == "active" and project.started_at is None:
        project.started_at = now
    if payload.status == "submitted" and project.submitted_at is None:
        project.submitted_at = now
    if payload.status == "completed":
        if project.completed_at is None:
            project.completed_at = now
        _finalize_project_completion(project, now=now)

    if old_status != payload.status and "completed" in (old_status, payload.status):
        from app.services.portfolio_service import sync_portfolio_if_exists

        try:
            sync_portfolio_if_exists(db, user_id=user_id)
        except Exception:
            db.rollback()
            raise

    db.commit()
    return get_owned_project(db, project.id, user_id)


def update_project_milestone(
    db: Session,
    milestone_id: UUID,
    user_id: UUID,
    payload: ProjectMilestoneUpdateRequest,
) -> tuple[ProjectMilestone, StudentProject]:
    project_ref = db.execute(
        select(ProjectMilestone.student_project_id, StudentProject.user_id)
        .join(StudentProject, ProjectMilestone.student_project_id == StudentProject.id)
        .where(ProjectMilestone.id == milestone_id)
    ).first()
    if project_ref is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Milestone not found")
    project_id, owner_id = project_ref
    if owner_id != user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized")

    project = _get_owned_project_for_update(db, project_id, user_id)
    milestone = next(
        (item for item in (project.milestones or []) if item.id == milestone_id),
        None,
    )
    if milestone is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Milestone not found")

    if project.status == "archived":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot modify milestones on an archived project",
        )

    allowed = ALLOWED_MILESTONE_TRANSITIONS.get(milestone.status, set())
    if payload.status not in allowed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Invalid milestone status transition from '{milestone.status}' to '{payload.status}'",
        )

    now = datetime.now(timezone.utc)
    old_status = milestone.status
    milestone.status = payload.status
    if payload.completion_notes is not None:
        milestone.completion_notes = payload.completion_notes
    if payload.status == "completed":
        if old_status != "completed" or milestone.completed_at is None:
            milestone.completed_at = now
    else:
        milestone.completed_at = None

    if project.status == "planned" and payload.status in ("in_progress", "completed"):
        project.status = "active"
        project.started_at = project.started_at or now

    project.progress_pct = _recalculate_project_progress(project)
    if project.status == "completed":
        from app.services.portfolio_service import sync_portfolio_if_exists

        try:
            sync_portfolio_if_exists(db, user_id=user_id)
        except Exception:
            db.rollback()
            raise
    db.commit()
    db.refresh(milestone)
    return milestone, get_owned_project(db, project.id, user_id)


def submit_project_evidence(
    db: Session,
    project_id: UUID,
    user_id: UUID,
    payload: ProjectEvidenceSubmitRequest,
    *,
    idempotency_key: str | None = None,
) -> ProjectEvidenceSubmission:
    """Validate and record project evidence atomically, updating Skill Passport on completion."""
    project = _get_owned_project_for_update(db, project_id, user_id)

    if project.status == "archived":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot submit evidence for an archived project",
        )

    effective_idem = idempotency_key or payload.idempotency_key
    if effective_idem:
        existing_idem = db.scalar(
            select(ProjectEvidenceSubmission).where(
                ProjectEvidenceSubmission.student_project_id == project.id,
                ProjectEvidenceSubmission.idempotency_key == effective_idem,
            )
        )
        if existing_idem is not None:
            return existing_idem

    # Prevent duplicate completion submissions
    if payload.submission_type == "completion":
        existing_completion = db.scalar(
            select(ProjectEvidenceSubmission).where(
                ProjectEvidenceSubmission.student_project_id == project.id,
                ProjectEvidenceSubmission.submission_type == "completion",
                ProjectEvidenceSubmission.verification_status.in_(("verified", "pending")),
            )
        )
        if existing_completion is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Completion evidence has already been submitted for this project",
            )

        # Require concrete verifiable link/artifact AND milestone progress if milestones exist
        if not payload.repository_url and not payload.demo_url and not payload.artifacts:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Completion evidence requires at least a repository URL, demo URL, or artifact reference",
            )

        if project.milestones:
            completed_ms = sum(1 for m in project.milestones if m.status == "completed")
            required_ms = max(1, (len(project.milestones) + 1) // 2)
            if completed_ms < required_ms:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"Complete at least {required_ms} of {len(project.milestones)} milestones before submitting completion evidence",
                )

    now = datetime.now(timezone.utc)
    is_completion = payload.submission_type == "completion"
    verification_status = "verified" if is_completion else "pending"

    submission = ProjectEvidenceSubmission(
        student_project_id=project.id,
        user_id=user_id,
        submission_type=payload.submission_type,
        repository_url=payload.repository_url or project.repository_url,
        demo_url=payload.demo_url or project.demo_url,
        summary=payload.summary.strip(),
        artifacts=payload.artifacts,
        verification_status=verification_status,
        idempotency_key=effective_idem,
        reviewer_notes=(
            "Verified against completed milestones and submitted project artifacts."
            if is_completion
            else "Recorded milestone/snapshot artifact for review."
        ),
        submitted_at=now,
        verified_at=now if is_completion else None,
    )
    db.add(submission)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        if effective_idem:
            existing_idem = db.scalar(
                select(ProjectEvidenceSubmission).where(
                    ProjectEvidenceSubmission.student_project_id == project_id,
                    ProjectEvidenceSubmission.idempotency_key == effective_idem,
                )
            )
            if existing_idem is not None:
                return existing_idem
        if payload.submission_type == "completion":
            existing_completion = db.scalar(
                select(ProjectEvidenceSubmission).where(
                    ProjectEvidenceSubmission.student_project_id == project_id,
                    ProjectEvidenceSubmission.submission_type == "completion",
                    ProjectEvidenceSubmission.verification_status.in_(("verified", "pending")),
                )
            )
            if existing_completion is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Completion evidence has already been submitted for this project",
                )
        raise

    if payload.repository_url:
        project.repository_url = payload.repository_url
    if payload.demo_url:
        project.demo_url = payload.demo_url

    if is_completion:
        project.status = "completed"
        project.started_at = project.started_at or now
        project.submitted_at = now
        project.completed_at = now
        _finalize_project_completion(project, now=now)

        # Resolve target skill IDs from project target_skill_slugs + milestone skills
        skill_ids: list[UUID] = []
        if project.target_skill_slugs:
            matched_skills = list(
                db.scalars(select(Skill).where(Skill.slug.in_(project.target_skill_slugs))).all()
            )
            skill_ids.extend(s.id for s in matched_skills)
        for m in project.milestones:
            if m.target_skill_id and m.status == "completed":
                skill_ids.append(m.target_skill_id)

        if skill_ids:
            _, changed_ids = record_project_verified_evidence(
                db,
                user_id=user_id,
                skill_ids=skill_ids,
                project_id=project.id,
                project_title=project.title,
                project_difficulty=project.difficulty,
                evidence_reference=submission.repository_url or submission.demo_url or f"project:{project.id}",
            )
            emit_meaningful_evidence_signal(
                db,
                user_id=user_id,
                skill_ids=changed_ids,
                trigger_source="project_verified",
                reference_id=str(project.id),
            )
            if changed_ids:
                from app.services.roadmap_adapt import adapt_active_roadmaps_for_user

                try:
                    adapt_active_roadmaps_for_user(
                        db,
                        user_id=user_id,
                        reason=f"Verified project evidence recorded for '{project.title}'",
                        trigger_type="project_verified",
                        commit=False,
                    )
                except RoadmapLockTimeoutError as exc:
                    db.rollback()
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail=PROJECT_BUSY_DETAIL,
                    ) from exc

        # Ensure the flushed submission is visible to the portfolio snapshot.
        db.expire(project, ["evidence_submissions"])

        from app.services.portfolio_service import sync_portfolio_if_exists

        try:
            sync_portfolio_if_exists(db, user_id=user_id)
        except Exception:
            db.rollback()
            raise

    db.commit()
    db.refresh(submission)
    return submission
