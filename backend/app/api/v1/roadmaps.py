from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.rate_limit import enforce_ai_rate_limit
from app.models.career import CareerRole
from app.models.roadmap import (
    Roadmap,
    RoadmapAdaptationLog,
    RoadmapEvent,
    RoadmapItem,
    RoadmapPhase,
    RoadmapRevision,
)
from app.models.user import User
from app.schemas.roadmap import (
    RoadmapAdaptationLogPublic,
    RoadmapAdaptRequest,
    RoadmapDetail,
    RoadmapEventPage,
    RoadmapEventPublic,
    RoadmapGenerateRequest,
    RoadmapItemPublic,
    RoadmapItemStatusUpdateRequest,
    RoadmapPhasePublic,
    RoadmapResourcePublic,
    RoadmapRevisionPage,
    RoadmapRevisionPublic,
    RoadmapStatusUpdateRequest,
    RoadmapSummary,
)
from app.services.roadmap_adapt import adapt_roadmap_to_latest_evidence
from app.services.roadmap_engine import (
    ROADMAP_ACTIVE_ROLE_CONFLICT_DETAIL,
    MissingRoadmapInputsError,
    RoadmapLockTimeoutError,
    build_deterministic_roadmap,
    is_active_roadmap_role_conflict,
    lock_roadmap_row,
    roadmap_generation_lock,
)
from app.services.roadmap_progress import (
    calculate_phase_stats,
    calculate_roadmap_progress_stats,
)

router = APIRouter()

_DETAIL_HISTORY_LIMIT = 20

_ALLOWED_ROADMAP_TRANSITIONS: dict[str, set[str]] = {
    "draft": {"active", "archived"},
    "active": {"completed", "archived", "draft"},
    "completed": {"archived", "active"},
    "archived": {"active"},
}

_ALLOWED_TASK_TRANSITIONS: dict[str, set[str]] = {
    "pending": {"in_progress", "completed", "skipped", "pending"},
    "in_progress": {"pending", "completed", "skipped", "in_progress"},
    "completed": {"pending", "completed"},  # pending = reopen
    "skipped": {"pending", "skipped"},  # pending = reopen
}


def _get_owned_roadmap(
    db: Session,
    roadmap_id: UUID,
    user_id: UUID,
    *,
    fresh: bool = False,
) -> Roadmap:
    stmt = select(Roadmap).where(Roadmap.id == roadmap_id)
    if fresh:
        # Replace any stale state already loaded in this session with the
        # current committed database row (used after taking the lifecycle lock).
        stmt = stmt.execution_options(populate_existing=True)
    roadmap = db.scalar(
        stmt.options(
            selectinload(Roadmap.career_role),
            selectinload(Roadmap.phases)
            .selectinload(RoadmapPhase.items)
            .selectinload(RoadmapItem.related_skill),
            selectinload(Roadmap.phases)
            .selectinload(RoadmapPhase.items)
            .selectinload(RoadmapItem.resources),
        )
    )
    if roadmap is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Roadmap not found")
    if roadmap.user_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to access this roadmap",
        )
    return roadmap


def _get_owned_roadmap_row(
    db: Session,
    roadmap_id: UUID,
    user_id: UUID,
) -> Roadmap:
    """Load only the roadmap row for lightweight list checks and ownership errors."""
    roadmap = db.scalar(select(Roadmap).where(Roadmap.id == roadmap_id))
    if roadmap is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Roadmap not found")
    if roadmap.user_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to access this roadmap",
        )
    return roadmap


def _to_phase_public(phase: RoadmapPhase) -> RoadmapPhasePublic:
    tot_hrs, comp_hrs, comp_cnt, tot_cnt = calculate_phase_stats(phase)
    items_public: list[RoadmapItemPublic] = []

    for item in phase.items:
        res_public = [
            RoadmapResourcePublic.model_validate(r) for r in (item.resources or [])
        ]
        items_public.append(
            RoadmapItemPublic(
                id=item.id,
                roadmap_phase_id=item.roadmap_phase_id,
                title=item.title,
                description=item.description,
                related_skill_id=item.related_skill_id,
                related_skill_name=item.related_skill.name if item.related_skill else None,
                learning_objective=item.learning_objective,
                task_type=item.task_type,
                estimated_hours=item.estimated_hours,
                difficulty=item.difficulty,
                sequence_number=item.sequence_number,
                due_date=item.due_date,
                status=item.status,
                completed_at=item.completed_at,
                skipped_reason=item.skipped_reason,
                resources=res_public,
            )
        )

    return RoadmapPhasePublic(
        id=phase.id,
        roadmap_id=phase.roadmap_id,
        phase_title=phase.phase_title,
        description=phase.description,
        sequence_number=phase.sequence_number,
        start_week=phase.start_week,
        end_week=phase.end_week,
        status=phase.status,
        items=items_public,
        total_hours=round(tot_hrs, 1),
        completed_hours=round(comp_hrs, 1),
        completed_items_count=comp_cnt,
        total_items_count=tot_cnt,
    )


def _build_roadmap_detail(roadmap: Roadmap, db: Session) -> RoadmapDetail:
    stats = calculate_roadmap_progress_stats(roadmap)
    phases_public = [_to_phase_public(phase) for phase in roadmap.phases]

    latest_adapt_row = db.scalar(
        select(RoadmapAdaptationLog)
        .where(RoadmapAdaptationLog.roadmap_id == roadmap.id)
        .order_by(RoadmapAdaptationLog.created_at.desc(), RoadmapAdaptationLog.id.desc())
        .limit(1)
    )
    latest_adapt = (
        RoadmapAdaptationLogPublic.model_validate(latest_adapt_row)
        if latest_adapt_row is not None
        else None
    )
    revisions_total = int(
        db.scalar(
            select(func.count())
            .select_from(RoadmapRevision)
            .where(RoadmapRevision.roadmap_id == roadmap.id)
        )
        or 0
    )
    revision_rows = list(
        db.scalars(
            select(RoadmapRevision)
            .where(RoadmapRevision.roadmap_id == roadmap.id)
            .order_by(
                RoadmapRevision.revision_number.desc(),
                RoadmapRevision.created_at.desc(),
                RoadmapRevision.id.desc(),
            )
            .limit(_DETAIL_HISTORY_LIMIT)
        ).all()
    )
    revisions_public = [
        RoadmapRevisionPublic.model_validate(rev) for rev in revision_rows
    ]
    events_total = int(
        db.scalar(
            select(func.count())
            .select_from(RoadmapEvent)
            .where(RoadmapEvent.roadmap_id == roadmap.id)
        )
        or 0
    )
    event_rows = list(
        db.scalars(
            select(RoadmapEvent)
            .where(RoadmapEvent.roadmap_id == roadmap.id)
            .order_by(RoadmapEvent.created_at.desc(), RoadmapEvent.id.desc())
            .limit(_DETAIL_HISTORY_LIMIT)
        ).all()
    )
    events_public = [RoadmapEventPublic.model_validate(ev) for ev in event_rows]

    return RoadmapDetail(
        id=roadmap.id,
        user_id=roadmap.user_id,
        career_role_id=roadmap.career_role_id,
        career_title=roadmap.career_role.title,
        career_category=roadmap.career_role.category,
        title=roadmap.title,
        description=roadmap.description,
        duration_weeks=roadmap.duration_weeks,
        weekly_learning_hours=roadmap.weekly_learning_hours,
        status=roadmap.status,
        generation_method=roadmap.generation_method,
        generation_version=roadmap.generation_version,
        ai_metadata=roadmap.ai_metadata,
        created_at=roadmap.created_at,
        updated_at=roadmap.updated_at,
        phases=phases_public,
        stats=stats,
        latest_adaptation=latest_adapt,
        revisions=revisions_public,
        recent_events=events_public,
        revisions_total=revisions_total,
        revisions_limit=_DETAIL_HISTORY_LIMIT,
        revisions_has_more=revisions_total > len(revisions_public),
        events_total=events_total,
        events_limit=_DETAIL_HISTORY_LIMIT,
        events_has_more=events_total > len(events_public),
    )


@router.post("/generate", response_model=RoadmapDetail, status_code=status.HTTP_201_CREATED)
def generate_roadmap(
    payload: RoadmapGenerateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    idempotency_header: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> RoadmapDetail:
    """Generate a personalized learning roadmap based on career skill gap analysis and available time."""
    effective_idem_key = idempotency_header or payload.idempotency_key

    # Serialize initial generation per user. On PostgreSQL this is a transaction-
    # scoped advisory lock, released on commit/rollback, so separate workers cannot
    # race past the idempotency or active-roadmap checks or duplicate the AI call.
    # Different users use independent lock keys and do not block each other.
    try:
        with roadmap_generation_lock(db, user_id=current_user.id):
            try:
                if effective_idem_key:
                    existing_idem = db.scalar(
                        select(Roadmap).where(
                            Roadmap.user_id == current_user.id,
                            Roadmap.idempotency_key == effective_idem_key,
                        )
                    )
                    if existing_idem is not None:
                        loaded_existing = _get_owned_roadmap(
                            db, existing_idem.id, current_user.id
                        )
                        return _build_roadmap_detail(loaded_existing, db)

                career = db.scalar(
                    select(CareerRole)
                    .where(CareerRole.id == payload.career_role_id)
                    .options(selectinload(CareerRole.role_skills))
                )
                if career is None:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="Target career role not found",
                    )

                enforce_ai_rate_limit(
                    "roadmap_generate",
                    user_id=current_user.id,
                    db=db,
                    require_provider=True,
                )

                # Archive previous active roadmaps for this exact role to prevent
                # duplicate active plans. The per-user lock keeps this check-and-archive
                # atomic with the new insert and commit below.
                existing_actives = list(
                    db.scalars(
                        select(Roadmap).where(
                            Roadmap.user_id == current_user.id,
                            Roadmap.career_role_id == career.id,
                            Roadmap.status == "active",
                        )
                    ).all()
                )
                for existing_active in existing_actives:
                    existing_active.status = "archived"
                    db.add(
                        RoadmapEvent(
                            roadmap_id=existing_active.id,
                            event_type="roadmap_archived",
                            event_metadata={
                                "reason": "Superseded by new roadmap generation"
                            },
                        )
                    )
                if existing_actives:
                    db.flush()

                try:
                    roadmap = build_deterministic_roadmap(
                        db=db,
                        user_id=current_user.id,
                        career=career,
                        weekly_learning_hours=payload.weekly_learning_hours,
                        target_timeline_weeks=payload.target_timeline_weeks,
                        idempotency_key=effective_idem_key,
                    )
                except MissingRoadmapInputsError as exc:
                    db.rollback()
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail={
                            "message": str(exc),
                            "missing_fields": exc.missing_fields,
                        },
                    ) from exc
                except IntegrityError as exc:
                    db.rollback()
                    if effective_idem_key:
                        existing_idem = db.scalar(
                            select(Roadmap).where(
                                Roadmap.user_id == current_user.id,
                                Roadmap.idempotency_key == effective_idem_key,
                            )
                        )
                        if existing_idem is not None:
                            loaded_existing = _get_owned_roadmap(
                                db, existing_idem.id, current_user.id
                            )
                            return _build_roadmap_detail(loaded_existing, db)
                    if is_active_roadmap_role_conflict(exc):
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail=ROADMAP_ACTIVE_ROLE_CONFLICT_DETAIL,
                        ) from exc
                    raise

                from app.services.portfolio_service import sync_portfolio_if_exists

                if sync_portfolio_if_exists(db, user_id=current_user.id):
                    db.commit()
                loaded = _get_owned_roadmap(db, roadmap.id, current_user.id)
                return _build_roadmap_detail(loaded, db)
            except Exception:
                # Ensure partial writes (including the supersede archive) are rolled
                # back and the transaction-scoped lock is released on any failure.
                db.rollback()
                raise
    except RoadmapLockTimeoutError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Roadmap generation is busy. Please try again shortly.",
        ) from exc


@router.get("", response_model=list[RoadmapSummary])
def list_my_roadmaps(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[RoadmapSummary]:
    """List roadmaps for the authenticated student with pagination."""
    roadmaps = list(
        db.scalars(
            select(Roadmap)
            .where(Roadmap.user_id == current_user.id)
            .options(
                selectinload(Roadmap.career_role),
                selectinload(Roadmap.phases).selectinload(RoadmapPhase.items),
            )
            .order_by(Roadmap.created_at.desc(), Roadmap.id.desc())
            .offset(offset)
            .limit(limit)
        ).all()
    )

    summaries: list[RoadmapSummary] = []
    for r in roadmaps:
        all_items = [item for p in r.phases for item in p.items]
        completed = sum(1 for i in all_items if i.status == "completed")
        total = len(all_items)
        pct = round((completed / total) * 100.0, 1) if total > 0 else 0.0

        summaries.append(
            RoadmapSummary(
                id=r.id,
                career_role_id=r.career_role_id,
                career_title=r.career_role.title,
                career_category=r.career_role.category,
                title=r.title,
                status=r.status,
                duration_weeks=r.duration_weeks,
                weekly_learning_hours=r.weekly_learning_hours,
                completion_percentage=pct,
                completed_items=completed,
                total_items=total,
                created_at=r.created_at,
            )
        )
    return summaries


@router.get("/active", response_model=RoadmapDetail)
def get_my_active_roadmap(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> RoadmapDetail:
    """Retrieve the student's currently active roadmap."""
    active_rm = db.scalar(
        select(Roadmap)
        .where(Roadmap.user_id == current_user.id, Roadmap.status == "active")
        .order_by(Roadmap.created_at.desc(), Roadmap.id.desc())
    )
    if active_rm is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active roadmap found. Please generate one first.",
        )

    loaded = _get_owned_roadmap(db, active_rm.id, current_user.id)
    return _build_roadmap_detail(loaded, db)


@router.get("/{roadmap_id}", response_model=RoadmapDetail)
def get_roadmap_detail(
    roadmap_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> RoadmapDetail:
    """Retrieve full roadmap details, phases, tasks, resources, and progress."""
    roadmap = _get_owned_roadmap(db, roadmap_id, current_user.id)
    return _build_roadmap_detail(roadmap, db)


@router.get("/{roadmap_id}/revisions", response_model=RoadmapRevisionPage)
def list_roadmap_revisions(
    roadmap_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> RoadmapRevisionPage:
    """Retrieve paginated roadmap revisions with deterministic ordering."""
    roadmap = _get_owned_roadmap_row(db, roadmap_id, current_user.id)
    total = int(
        db.scalar(
            select(func.count())
            .select_from(RoadmapRevision)
            .where(RoadmapRevision.roadmap_id == roadmap.id)
        )
        or 0
    )
    rows = list(
        db.scalars(
            select(RoadmapRevision)
            .where(RoadmapRevision.roadmap_id == roadmap.id)
            .order_by(
                RoadmapRevision.revision_number.desc(),
                RoadmapRevision.created_at.desc(),
                RoadmapRevision.id.desc(),
            )
            .offset(offset)
            .limit(limit)
        ).all()
    )
    return RoadmapRevisionPage(
        items=[RoadmapRevisionPublic.model_validate(rev) for rev in rows],
        total=total,
        limit=limit,
        offset=offset,
        has_more=offset + len(rows) < total,
    )


@router.get("/{roadmap_id}/events", response_model=RoadmapEventPage)
def list_roadmap_events(
    roadmap_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> RoadmapEventPage:
    """Retrieve paginated roadmap lifecycle events with deterministic ordering."""
    roadmap = _get_owned_roadmap_row(db, roadmap_id, current_user.id)
    total = int(
        db.scalar(
            select(func.count())
            .select_from(RoadmapEvent)
            .where(RoadmapEvent.roadmap_id == roadmap.id)
        )
        or 0
    )
    rows = list(
        db.scalars(
            select(RoadmapEvent)
            .where(RoadmapEvent.roadmap_id == roadmap.id)
            .order_by(RoadmapEvent.created_at.desc(), RoadmapEvent.id.desc())
            .offset(offset)
            .limit(limit)
        ).all()
    )
    return RoadmapEventPage(
        items=[RoadmapEventPublic.model_validate(ev) for ev in rows],
        total=total,
        limit=limit,
        offset=offset,
        has_more=offset + len(rows) < total,
    )


@router.get("/{roadmap_id}/phases", response_model=list[RoadmapPhasePublic])
def list_roadmap_phases(
    roadmap_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[RoadmapPhasePublic]:
    """Retrieve ordered learning phases for a roadmap."""
    roadmap = _get_owned_roadmap(db, roadmap_id, current_user.id)
    return [_to_phase_public(phase) for phase in roadmap.phases]


@router.patch("/{roadmap_id}/status", response_model=RoadmapDetail)
def update_roadmap_status(
    roadmap_id: UUID,
    payload: RoadmapStatusUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> RoadmapDetail:
    """Update roadmap status (draft, active, completed, archived) with lifecycle validation."""
    # Authenticate (dependency) and verify ownership before taking the shared lock.
    _get_owned_roadmap(db, roadmap_id, current_user.id)

    try:
        # Use the same per-user lifecycle lock as initial roadmap generation so
        # generation and activation cannot race on active-roadmap state.
        with roadmap_generation_lock(db, user_id=current_user.id):
            try:
                # Lock the roadmap row before deciding on lifecycle state, then
                # reload fresh committed state while holding both locks.
                lock_roadmap_row(db, roadmap_id=roadmap_id)
                roadmap = _get_owned_roadmap(
                    db, roadmap_id, current_user.id, fresh=True
                )
                allowed = _ALLOWED_ROADMAP_TRANSITIONS.get(roadmap.status, set())
                if payload.status != roadmap.status and payload.status not in allowed:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"Invalid roadmap status transition from '{roadmap.status}' to '{payload.status}'",
                    )

                if payload.status == "active" and roadmap.status != "active":
                    other_active = db.scalar(
                        select(Roadmap.id).where(
                            Roadmap.user_id == current_user.id,
                            Roadmap.career_role_id == roadmap.career_role_id,
                            Roadmap.status == "active",
                            Roadmap.id != roadmap.id,
                        )
                    )
                    if other_active is not None:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail=(
                                "Another roadmap is already active for this career role. "
                                "Archive it before activating this roadmap."
                            ),
                        )

                old_status = roadmap.status
                roadmap.status = payload.status
                roadmap.updated_at = datetime.now(timezone.utc)
                db.add(
                    RoadmapEvent(
                        roadmap_id=roadmap.id,
                        event_type="roadmap_status_changed",
                        event_metadata={"from": old_status, "to": payload.status},
                    )
                )
                from app.services.portfolio_service import sync_portfolio_if_exists

                sync_portfolio_if_exists(db, user_id=current_user.id)
                db.commit()
                loaded = _get_owned_roadmap(db, roadmap.id, current_user.id)
                return _build_roadmap_detail(loaded, db)
            except IntegrityError as exc:
                db.rollback()
                if is_active_roadmap_role_conflict(exc):
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=(
                            "Another roadmap is already active for this career role. "
                            "Archive it before activating this roadmap."
                        ),
                    ) from exc
                raise
            except Exception:
                db.rollback()
                raise
    except RoadmapLockTimeoutError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Roadmap update is busy. Please try again shortly.",
        ) from exc


@router.post("/{roadmap_id}/archive", response_model=RoadmapDetail)
def archive_roadmap(
    roadmap_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> RoadmapDetail:
    """Archive an existing roadmap."""
    return update_roadmap_status(
        roadmap_id=roadmap_id,
        payload=RoadmapStatusUpdateRequest(status="archived"),
        current_user=current_user,
        db=db,
    )


@router.get("/{roadmap_id}/tasks", response_model=list[RoadmapItemPublic])
def list_roadmap_tasks(
    roadmap_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    status_filter: str | None = Query(default=None, alias="status"),
    phase_id: UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[RoadmapItemPublic]:
    """List tasks in a roadmap with SQL filtering, stable ordering, and pagination."""
    roadmap = _get_owned_roadmap_row(db, roadmap_id, current_user.id)
    stmt = (
        select(RoadmapItem)
        .join(RoadmapPhase, RoadmapItem.roadmap_phase_id == RoadmapPhase.id)
        .where(RoadmapPhase.roadmap_id == roadmap.id)
        .options(
            joinedload(RoadmapItem.related_skill),
            selectinload(RoadmapItem.resources),
        )
        .order_by(
            RoadmapPhase.sequence_number.asc(),
            RoadmapItem.sequence_number.asc(),
            RoadmapItem.id.asc(),
        )
    )
    if phase_id is not None:
        stmt = stmt.where(RoadmapItem.roadmap_phase_id == phase_id)
    if status_filter:
        stmt = stmt.where(RoadmapItem.status == status_filter)
    paged_items = list(db.scalars(stmt.offset(offset).limit(limit)).all())
    return [
        RoadmapItemPublic(
            id=item.id,
            roadmap_phase_id=item.roadmap_phase_id,
            title=item.title,
            description=item.description,
            related_skill_id=item.related_skill_id,
            related_skill_name=item.related_skill.name if item.related_skill else None,
            learning_objective=item.learning_objective,
            task_type=item.task_type,
            estimated_hours=item.estimated_hours,
            difficulty=item.difficulty,
            sequence_number=item.sequence_number,
            due_date=item.due_date,
            status=item.status,
            completed_at=item.completed_at,
            skipped_reason=item.skipped_reason,
            resources=[
                RoadmapResourcePublic.model_validate(r) for r in (item.resources or [])
            ],
        )
        for item in paged_items
    ]


@router.post("/{roadmap_id}/adapt", response_model=RoadmapDetail)
def adapt_roadmap(
    roadmap_id: UUID,
    payload: RoadmapAdaptRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    idempotency_header: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> RoadmapDetail:
    """Adapt the roadmap based on latest evidence, schedule, or target career changes."""
    roadmap = _get_owned_roadmap(db, roadmap_id, current_user.id)
    if roadmap.status == "archived":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot adapt an archived roadmap",
        )

    effective_idem = idempotency_header or payload.idempotency_key
    try:
        updated_rm, _ = adapt_roadmap_to_latest_evidence(
            db=db,
            roadmap_id=roadmap_id,
            user_id=current_user.id,
            reason=payload.reason or "Manual adaptation trigger",
            trigger_type="manual_adapt",
            new_weekly_learning_hours=payload.new_weekly_learning_hours,
            new_target_timeline_weeks=payload.new_target_timeline_weeks,
            new_career_role_id=payload.new_career_role_id,
            focus_skill_slugs=payload.focus_skill_slugs,
            idempotency_key=effective_idem,
        )
    except RoadmapLockTimeoutError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Roadmap adaptation is busy. Please try again shortly.",
        ) from exc
    except Exception:
        db.rollback()
        raise

    from app.services.portfolio_service import sync_portfolio_if_exists

    try:
        if sync_portfolio_if_exists(db, user_id=current_user.id):
            db.commit()
    except Exception:
        db.rollback()
        raise

    loaded = _get_owned_roadmap(db, updated_rm.id, current_user.id)
    return _build_roadmap_detail(loaded, db)


@router.get("/{roadmap_id}/history", response_model=list[RoadmapAdaptationLogPublic])
def get_roadmap_history(
    roadmap_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[RoadmapAdaptationLogPublic]:
    """Retrieve audit history of adaptations and revisions for this roadmap."""
    roadmap = _get_owned_roadmap_row(db, roadmap_id, current_user.id)
    logs = db.scalars(
        select(RoadmapAdaptationLog)
        .where(RoadmapAdaptationLog.roadmap_id == roadmap.id)
        .order_by(RoadmapAdaptationLog.created_at.desc(), RoadmapAdaptationLog.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return [RoadmapAdaptationLogPublic.model_validate(log) for log in logs]


# Task Item Management Endpoints
tasks_router = APIRouter()


@tasks_router.patch("/{item_id}/status", response_model=RoadmapItemPublic)
def update_task_status(
    item_id: UUID,
    payload: RoadmapItemStatusUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> RoadmapItemPublic:
    """Update task item status (pending, in_progress, completed, skipped) with transition validation."""
    # Resolve ownership and roadmap id without loading mutable task state.
    task_ref = db.execute(
        select(RoadmapPhase.roadmap_id, Roadmap.user_id)
        .join(RoadmapItem, RoadmapItem.roadmap_phase_id == RoadmapPhase.id)
        .join(Roadmap, Roadmap.id == RoadmapPhase.roadmap_id)
        .where(RoadmapItem.id == item_id)
    ).first()
    if task_ref is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    roadmap_id, owner_id = task_ref
    if owner_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized")

    try:
        # Serialize all task mutations on this roadmap with each other and with
        # adaptation by locking the roadmap row before loading decision state.
        lock_roadmap_row(db, roadmap_id=roadmap_id)
        roadmap = _get_owned_roadmap(db, roadmap_id, current_user.id, fresh=True)
        item = next(
            (
                candidate
                for phase in roadmap.phases
                for candidate in phase.items
                if candidate.id == item_id
            ),
            None,
        )
        if item is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")

        if roadmap.status == "archived":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot modify tasks on an archived roadmap",
            )

        allowed = _ALLOWED_TASK_TRANSITIONS.get(item.status, set())
        if payload.status not in allowed:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Invalid task transition from '{item.status}' to '{payload.status}'",
            )

        old_status = item.status
        idempotent_completion = old_status == "completed" and payload.status == "completed"
        if not idempotent_completion:
            item.status = payload.status
            if payload.status == "completed":
                item.completed_at = datetime.now(timezone.utc)
                item.skipped_reason = None
                event_type = "task_completed"
            elif payload.status == "skipped":
                item.completed_at = None
                item.skipped_reason = payload.skipped_reason
                event_type = "task_skipped"
            elif payload.status == "pending" and old_status in ("completed", "skipped"):
                item.completed_at = None
                item.skipped_reason = None
                event_type = "task_reopened"
            elif payload.status == "in_progress":
                item.completed_at = None
                event_type = "task_started"
            else:
                event_type = "task_status_updated"

            db.add(
                RoadmapEvent(
                    roadmap_id=roadmap_id,
                    roadmap_item_id=item.id,
                    event_type=event_type,
                    event_metadata={"title": item.title, "from": old_status, "to": payload.status},
                )
            )

            # Check phase completion using flushed sibling state under the lock.
            db.flush()
            sibling_items = list(
                db.scalars(
                    select(RoadmapItem).where(RoadmapItem.roadmap_phase_id == item.roadmap_phase_id)
                ).all()
            )
            if all(i.status in ("completed", "skipped") for i in sibling_items):
                item.phase.status = "completed"
            elif any(i.status in ("in_progress", "completed") for i in sibling_items):
                item.phase.status = "in_progress"
            else:
                item.phase.status = "pending"

        from app.services.portfolio_service import sync_portfolio_if_exists

        sync_portfolio_if_exists(db, user_id=current_user.id)
        db.commit()
        db.refresh(item)

        return RoadmapItemPublic(
            id=item.id,
            roadmap_phase_id=item.roadmap_phase_id,
            title=item.title,
            description=item.description,
            related_skill_id=item.related_skill_id,
            related_skill_name=item.related_skill.name if item.related_skill else None,
            learning_objective=item.learning_objective,
            task_type=item.task_type,
            estimated_hours=item.estimated_hours,
            difficulty=item.difficulty,
            sequence_number=item.sequence_number,
            due_date=item.due_date,
            status=item.status,
            completed_at=item.completed_at,
            skipped_reason=item.skipped_reason,
            resources=[
                RoadmapResourcePublic.model_validate(r) for r in (item.resources or [])
            ],
        )
    except RoadmapLockTimeoutError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Roadmap mutation is busy. Please try again shortly.",
        ) from exc
    except Exception:
        db.rollback()
        raise


@tasks_router.post("/{item_id}/complete", response_model=RoadmapItemPublic)
def complete_task(
    item_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> RoadmapItemPublic:
    """Mark a task item as completed.

    Note: Completing a task updates roadmap progress, but does NOT automatically
    award verified skill proficiency (objective assessments or validated project evidence required).
    """
    return update_task_status(
        item_id=item_id,
        payload=RoadmapItemStatusUpdateRequest(status="completed"),
        current_user=current_user,
        db=db,
    )
