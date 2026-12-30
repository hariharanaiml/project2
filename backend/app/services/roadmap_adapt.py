"""Self-Adaptive Roadmap Engine (Phase 5A).

Rules:
  - Recalculate affected skill proficiencies, weekly hour budgets, and career gaps deterministically.
  - PRESERVE completed and skipped tasks (completion timestamps, statuses, progress history intact).
  - Modify or add future pending tasks only when justified by evidence, schedule, career, or interview signals.
  - Prevent duplicate tasks across adaptations.
  - Idempotent via (roadmap_id, idempotency_key) and safe under concurrent updates.
  - Store audit records in RoadmapAdaptationLog, RoadmapRevision, and RoadmapEvent.
"""

from datetime import datetime, timezone
import logging
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models.career import CareerRole, RoleSkill, Skill
from app.models.roadmap import (
    Roadmap,
    RoadmapAdaptationLog,
    RoadmapEvent,
    RoadmapItem,
    RoadmapPhase,
    RoadmapResource,
    RoadmapRevision,
)
from app.services.roadmap_engine import (
    is_active_roadmap_role_conflict,
    lock_roadmap_row,
    roadmap_generation_lock,
)
from app.services.roadmap_progress import (
    compute_phase_week_spans,
    enforce_roadmap_workload_budget,
)
from app.services.roadmap_resources import get_resources_for_skill, validate_resource_url
from app.services.skill_gap import calculate_skill_gaps
from app.services.skill_intelligence import get_student_skill_snapshots

logger = logging.getLogger("careeros.roadmap_adapt")


def _load_locked_roadmap(
    db: Session,
    *,
    roadmap_id: UUID,
    user_id: UUID,
) -> Roadmap:
    """Load owned roadmap with row-level lock on PostgreSQL to protect concurrent adaptations.

    The statement uses populate_existing so the locked read replaces any stale
    roadmap or related objects already present in the session identity map.
    """
    base_rm = lock_roadmap_row(db, roadmap_id=roadmap_id)
    if base_rm is None:
        raise ValueError("Roadmap not found or unauthorized")
    if base_rm.user_id != user_id:
        raise ValueError("Roadmap not found or unauthorized")

    roadmap = db.scalar(
        select(Roadmap)
        .where(Roadmap.id == roadmap_id, Roadmap.user_id == user_id)
        .options(
            selectinload(Roadmap.phases)
            .selectinload(RoadmapPhase.items)
            .selectinload(RoadmapItem.related_skill),
            selectinload(Roadmap.career_role)
            .selectinload(CareerRole.role_skills)
            .selectinload(RoleSkill.skill),
        )
        .execution_options(populate_existing=True)
    )
    if roadmap is None:
        raise ValueError("Roadmap not found or unauthorized")
    return roadmap


def _rescale_phase_timelines_and_hours(
    roadmap: Roadmap,
    *,
    new_weekly_hours: int | None,
    new_timeline_weeks: int | None,
    changes: list[str],
) -> None:
    if new_weekly_hours is not None and new_weekly_hours != roadmap.weekly_learning_hours:
        old_hrs = roadmap.weekly_learning_hours
        clamped = max(1, min(80, new_weekly_hours))
        roadmap.weekly_learning_hours = clamped
        changes.append(f"Adjusted weekly learning budget from {old_hrs}h to {clamped}h.")

    if new_timeline_weeks is not None and new_timeline_weeks != roadmap.duration_weeks:
        old_weeks = roadmap.duration_weeks
        w_total = max(2, min(52, new_timeline_weeks))
        roadmap.duration_weeks = w_total
        phases = sorted(roadmap.phases, key=lambda p: p.sequence_number)
        if len(phases) >= 4:
            for ph, (sw, ew) in zip(phases, compute_phase_week_spans(w_total)):
                ph.start_week = sw
                ph.end_week = ew
        changes.append(f"Adjusted roadmap timeline from {old_weeks} weeks to {w_total} weeks.")


def adapt_roadmap_to_latest_evidence(
    db: Session,
    roadmap_id: UUID,
    user_id: UUID,
    reason: str = "Recalculated from latest technical assessment results and evidence",
    trigger_type: str = "assessment_result",
    *,
    new_weekly_learning_hours: int | None = None,
    new_target_timeline_weeks: int | None = None,
    new_career_role_id: UUID | None = None,
    focus_skill_slugs: list[str] | None = None,
    idempotency_key: str | None = None,
    commit: bool = True,
) -> tuple[Roadmap, RoadmapAdaptationLog]:
    """Adapt pending tasks in an active roadmap based on latest skill, project, schedule, or interview evidence.

    Only a target career role change can move an active roadmap between career
    roles. That path takes the shared per-user roadmap lifecycle lock so it is
    serialized with initial generation and roadmap activation.
    """
    if new_career_role_id is None:
        try:
            return _adapt_roadmap_evidence_locked(
                db,
                roadmap_id=roadmap_id,
                user_id=user_id,
                reason=reason,
                trigger_type=trigger_type,
                new_weekly_learning_hours=new_weekly_learning_hours,
                new_target_timeline_weeks=new_target_timeline_weeks,
                new_career_role_id=None,
                focus_skill_slugs=focus_skill_slugs,
                idempotency_key=idempotency_key,
                commit=commit,
            )
        except Exception:
            if commit:
                db.rollback()
            raise

    if commit:
        # The request owns the transaction: on any error, rollback releases both
        # the advisory lock and partial writes before the error reaches the API.
        try:
            with roadmap_generation_lock(db, user_id=user_id):
                return _adapt_roadmap_evidence_locked(
                    db,
                    roadmap_id=roadmap_id,
                    user_id=user_id,
                    reason=reason,
                    trigger_type=trigger_type,
                    new_weekly_learning_hours=new_weekly_learning_hours,
                    new_target_timeline_weeks=new_target_timeline_weeks,
                    new_career_role_id=new_career_role_id,
                    focus_skill_slugs=focus_skill_slugs,
                    idempotency_key=idempotency_key,
                    commit=True,
                )
        except IntegrityError as exc:
            db.rollback()
            if is_active_roadmap_role_conflict(exc):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        "Another roadmap is already active for the target career role. "
                        "Archive it before adapting to this role."
                    ),
                ) from exc
            raise
        except Exception:
            db.rollback()
            raise

    # Caller-owned transaction: use a savepoint so a lock timeout or failure
    # does not abort the caller's earlier transactional work. The lock itself is
    # transaction-scoped and stays held until the caller commits or rolls back.
    savepoint = db.begin_nested()
    try:
        with roadmap_generation_lock(
            db, user_id=user_id, rollback_on_timeout=False
        ):
            result = _adapt_roadmap_evidence_locked(
                db,
                roadmap_id=roadmap_id,
                user_id=user_id,
                reason=reason,
                trigger_type=trigger_type,
                new_weekly_learning_hours=new_weekly_learning_hours,
                new_target_timeline_weeks=new_target_timeline_weeks,
                new_career_role_id=new_career_role_id,
                focus_skill_slugs=focus_skill_slugs,
                idempotency_key=idempotency_key,
                commit=False,
            )
    except IntegrityError as exc:
        savepoint.rollback()
        if is_active_roadmap_role_conflict(exc):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Another roadmap is already active for the target career role. "
                    "Archive it before adapting to this role."
                ),
            ) from exc
        raise
    except Exception:
        savepoint.rollback()
        raise
    savepoint.commit()
    return result


def _adapt_roadmap_evidence_locked(
    db: Session,
    roadmap_id: UUID,
    user_id: UUID,
    reason: str = "Recalculated from latest technical assessment results and evidence",
    trigger_type: str = "assessment_result",
    *,
    new_weekly_learning_hours: int | None = None,
    new_target_timeline_weeks: int | None = None,
    new_career_role_id: UUID | None = None,
    focus_skill_slugs: list[str] | None = None,
    idempotency_key: str | None = None,
    commit: bool = True,
) -> tuple[Roadmap, RoadmapAdaptationLog]:
    """Apply one adaptation. Role changes must run under the lifecycle lock."""
    if idempotency_key:
        existing_log = db.scalar(
            select(RoadmapAdaptationLog).where(
                RoadmapAdaptationLog.roadmap_id == roadmap_id,
                RoadmapAdaptationLog.idempotency_key == idempotency_key,
            )
        )
        if existing_log is not None:
            existing_rm = db.scalar(
                select(Roadmap)
                .where(Roadmap.id == roadmap_id, Roadmap.user_id == user_id)
                .execution_options(populate_existing=True)
            )
            if existing_rm is None:
                raise ValueError("Roadmap not found or unauthorized")
            # Drop any preloaded related state so callers see the committed adaptation.
            db.expire(existing_rm)
            return existing_rm, existing_log

    roadmap = _load_locked_roadmap(db, roadmap_id=roadmap_id, user_id=user_id)

    # Re-check after acquiring the row lock so concurrent retries return the first result.
    if idempotency_key:
        existing_log = db.scalar(
            select(RoadmapAdaptationLog).where(
                RoadmapAdaptationLog.roadmap_id == roadmap_id,
                RoadmapAdaptationLog.idempotency_key == idempotency_key,
            )
        )
        if existing_log is not None:
            return roadmap, existing_log

    if roadmap.status == "archived":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot adapt an archived roadmap",
        )

    changes: list[str] = []
    affected_skill_names: set[str] = set()

    # Optional target career switch (preserving completed & skipped tasks)
    if new_career_role_id is not None and new_career_role_id != roadmap.career_role_id:
        if roadmap.status == "active":
            conflicting_active = db.scalar(
                select(Roadmap.id).where(
                    Roadmap.user_id == user_id,
                    Roadmap.career_role_id == new_career_role_id,
                    Roadmap.status == "active",
                    Roadmap.id != roadmap.id,
                )
            )
            if conflicting_active is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        "Another roadmap is already active for the target career role. "
                        "Archive it before adapting to this role."
                    ),
                )
        new_career = db.scalar(
            select(CareerRole)
            .where(CareerRole.id == new_career_role_id)
            .options(selectinload(CareerRole.role_skills).selectinload(RoleSkill.skill))
        )
        if new_career is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="New target career role not found",
            )
        old_title = roadmap.career_role.title
        roadmap.career_role_id = new_career.id
        roadmap.career_role = new_career
        roadmap.title = f"Personalized {new_career.title} Learning Roadmap"
        changes.append(f"Switched target career from '{old_title}' to '{new_career.title}' while preserving completed tasks.")

    # Optional schedule / timeline adjustments
    _rescale_phase_timelines_and_hours(
        roadmap,
        new_weekly_hours=new_weekly_learning_hours,
        new_timeline_weeks=new_target_timeline_weeks,
        changes=changes,
    )

    # 1. Fetch latest snapshots & skill gaps for effective career role
    career = roadmap.career_role
    snapshots = get_student_skill_snapshots(db, user_id)
    overall_gap, readiness_pct, coverage_pct, all_skills, priority_skills = calculate_skill_gaps(
        career, snapshots
    )
    gaps_by_skill_id = {s.skill_id: s for s in all_skills}
    gaps_by_slug = {s.skill_slug: s for s in all_skills}

    # Capture pre-adaptation snapshot
    previous_snapshot = {
        "overall_gap_score": overall_gap,
        "readiness_alignment_pct": readiness_pct,
        "weekly_learning_hours": roadmap.weekly_learning_hours,
        "duration_weeks": roadmap.duration_weeks,
        "pending_hours": round(
            sum(
                i.estimated_hours
                for p in roadmap.phases
                for i in p.items
                if i.status in ("pending", "in_progress")
            ),
            1,
        ),
        "completed_items": sum(
            1 for p in roadmap.phases for i in p.items if i.status == "completed"
        ),
        "skipped_items": sum(
            1 for p in roadmap.phases for i in p.items if i.status == "skipped"
        ),
    }

    existing_active_titles: set[str] = {
        item.title.strip().lower()
        for phase in roadmap.phases
        for item in phase.items
        if item.status in ("pending", "in_progress", "completed")
    }
    existing_pending_skill_ids: set[UUID] = {
        item.related_skill_id
        for phase in roadmap.phases
        for item in phase.items
        if item.related_skill_id is not None and item.status in ("pending", "in_progress")
    }

    # 2. Iterate through phases and pending items
    for phase in roadmap.phases:
        phase_items = phase.items
        all_completed = len(phase_items) > 0 and all(
            item.status in ("completed", "skipped") for item in phase_items
        )
        if all_completed and phase.status != "completed":
            phase.status = "completed"
            changes.append(f"Marked '{phase.phase_title}' as completed.")

        for item in phase_items:
            # RULE: NEVER modify completed or skipped items
            if item.status in ("completed", "skipped"):
                continue

            if item.related_skill_id and item.related_skill_id in gaps_by_skill_id:
                gap_item = gaps_by_skill_id[item.related_skill_id]
                skill_name = gap_item.skill_name

                # Case A: Skill target met with verified evidence (assessment or project)
                if gap_item.status == "met" and gap_item.is_verified:
                    if item.estimated_hours > 1.5 and item.task_type == "concept":
                        old_hours = item.estimated_hours
                        item.estimated_hours = 1.0
                        item.description = (
                            f"[Accelerated] Verified competency achieved ({gap_item.current_proficiency}/5, "
                            f"source={gap_item.evidence_source}). Review advanced patterns or proceed to integration."
                        )
                        changes.append(
                            f"Accelerated '{item.title}' (reduced from {old_hours}h to 1.0h due to verified mastery of {skill_name})."
                        )
                        affected_skill_names.add(skill_name)

                # Case B: Assessed or project-verified skill still below target -> targeted booster
                elif gap_item.is_verified and gap_item.gap > 0:
                    if "Targeted Booster" not in item.title and item.task_type == "practice":
                        item.title = f"Targeted Booster: {skill_name} Practice Lab"
                        item.description = (
                            f"Customized practice addressing specific weak points identified in evidence "
                            f"(current level: {gap_item.current_proficiency}/5, target: {gap_item.required_proficiency}/5)."
                        )
                        changes.append(f"Updated '{skill_name}' practice to targeted booster mode.")
                        affected_skill_names.add(skill_name)

    # 3. Add deduplicated tasks for explicit focus skills or newly introduced target career gaps
    target_slugs_to_add: list[str] = list(focus_skill_slugs or [])
    if new_career_role_id is not None:
        for gap_item in priority_skills[:4]:
            if gap_item.skill_slug not in target_slugs_to_add:
                target_slugs_to_add.append(gap_item.skill_slug)

    newly_added_ids: set[UUID] = set()
    all_skills_by_slug = {s.slug: s for s in db.scalars(select(Skill)).all()}
    protected_focus_skill_ids: set[UUID] = {
        all_skills_by_slug[slug].id
        for slug in target_slugs_to_add
        if slug in all_skills_by_slug
    }

    if target_slugs_to_add and roadmap.phases:
        target_phase = next(
            (p for p in roadmap.phases if p.status != "completed"),
            roadmap.phases[-1],
        )
        next_seq = max((i.sequence_number for i in target_phase.items), default=0) + 1
        max_new_hours = float(roadmap.weekly_learning_hours)

        for slug in dict.fromkeys(target_slugs_to_add):
            skill = all_skills_by_slug.get(slug)
            if skill is None:
                continue
            gap_obj = gaps_by_slug.get(slug)
            if gap_obj and gap_obj.status == "met" and gap_obj.is_verified:
                continue
            remediation_title = f"Targeted Remediation: {skill.name}"
            if (
                remediation_title.lower() in existing_active_titles
                or skill.id in existing_pending_skill_ids
            ):
                continue

            hours = min(3.0, max(1.0, round(max_new_hours * 0.25, 1)))
            new_item = RoadmapItem(
                roadmap_phase_id=target_phase.id,
                title=remediation_title,
                description=(
                    f"Adaptive task triggered by {trigger_type} to address priority competency "
                    f"in {skill.name} without exceeding weekly capacity."
                ),
                related_skill_id=skill.id,
                learning_objective=f"Resolve documented competency gap in {skill.name} via hands-on drills.",
                task_type="practice",
                estimated_hours=round(hours, 1),
                difficulty=3,
                sequence_number=next_seq,
                status="pending",
            )
            new_item.related_skill = skill
            target_phase.items.append(new_item)
            db.flush()
            newly_added_ids.add(new_item.id)
            for res in get_resources_for_skill(skill.slug, remediation_title)[:2]:
                url, is_ver, ver_status = validate_resource_url(res.get("url")) if callable(globals().get("validate_resource_url")) else (res.get("url"), bool(res.get("is_verified", False)), "verified" if res.get("is_verified") else "suggested")
                db.add(
                    RoadmapResource(
                        roadmap_item_id=new_item.id,
                        title=res["title"],
                        resource_type=res["resource_type"],
                        url=url,
                        description=res["description"],
                        is_verified=is_ver,
                        verification_status=ver_status,
                    )
                )
            existing_active_titles.add(remediation_title.lower())
            existing_pending_skill_ids.add(skill.id)
            next_seq += 1
            if target_phase.status == "completed":
                target_phase.status = "in_progress"
            changes.append(f"Added '{remediation_title}' ({hours:.1f}h) to '{target_phase.phase_title}'.")
            affected_skill_names.add(skill.name)

    # 4. Enforce weekly workload-budget limits deterministically after all additions/updates
    deferred_tasks, scheduling_constraint = enforce_roadmap_workload_budget(
        db,
        roadmap,
        gaps_by_skill_id=gaps_by_skill_id,
        newly_added_ids=newly_added_ids,
        protected_focus_skill_ids=protected_focus_skill_ids,
        changes=changes,
    )

    if not changes:
        summary_text = "No pending task adjustments required; existing plan is well-aligned with latest evidence."
    else:
        summary_text = f"Adapted {len(changes)} item(s): " + " ".join(changes)

    # 5. Create adaptation audit record, revision snapshot, and lifecycle event
    log = RoadmapAdaptationLog(
        roadmap_id=roadmap.id,
        reason=reason,
        trigger_type=trigger_type,
        changes_summary=summary_text,
        affected_skills=sorted(affected_skill_names),
        idempotency_key=idempotency_key,
        created_at=datetime.now(timezone.utc),
    )
    db.add(log)

    latest_rev = db.scalar(
        select(RoadmapRevision)
        .where(RoadmapRevision.roadmap_id == roadmap.id)
        .order_by(RoadmapRevision.revision_number.desc())
    )
    next_rev_num = (latest_rev.revision_number + 1) if latest_rev else 1

    updated_snapshot = {
        "overall_gap_score": overall_gap,
        "readiness_alignment_pct": readiness_pct,
        "weekly_learning_hours": roadmap.weekly_learning_hours,
        "duration_weeks": roadmap.duration_weeks,
        "pending_hours": round(
            sum(
                i.estimated_hours
                for p in roadmap.phases
                for i in p.items
                if i.status in ("pending", "in_progress")
            ),
            1,
        ),
        "completed_items": sum(
            1 for p in roadmap.phases for i in p.items if i.status == "completed"
        ),
        "skipped_items": sum(
            1 for p in roadmap.phases for i in p.items if i.status == "skipped"
        ),
        "affected_skills": sorted(affected_skill_names),
        "deferred_tasks": deferred_tasks,
        "scheduling_constraint": scheduling_constraint or {"has_constraint": False},
    }

    db.add(
        RoadmapRevision(
            roadmap_id=roadmap.id,
            revision_number=next_rev_num,
            change_reason=reason,
            previous_snapshot=previous_snapshot,
            updated_snapshot=updated_snapshot,
        )
    )
    db.add(
        RoadmapEvent(
            roadmap_id=roadmap.id,
            event_type="roadmap_adapted",
            event_metadata={
                "trigger_type": trigger_type,
                "revision_number": next_rev_num,
                "affected_skills": sorted(affected_skill_names),
            },
        )
    )

    roadmap.generation_version = (roadmap.generation_version or 1) + 1
    roadmap.updated_at = datetime.now(timezone.utc)

    if commit:
        db.commit()
        db.refresh(roadmap)
        db.refresh(log)
    else:
        db.flush()
    return roadmap, log


def adapt_active_roadmaps_for_user(
    db: Session,
    *,
    user_id: UUID,
    reason: str,
    trigger_type: str,
    new_weekly_learning_hours: int | None = None,
    new_target_timeline_weeks: int | None = None,
    focus_skill_slugs: list[str] | None = None,
    commit: bool = False,
) -> int:
    """Safely adapt all active roadmaps owned by a user after meaningful evidence or schedule changes."""
    active_ids = list(
        db.scalars(
            select(Roadmap.id)
            .where(
                Roadmap.user_id == user_id,
                Roadmap.status == "active",
            )
            .order_by(Roadmap.id)
        ).all()
    )
    adapted = 0
    for rm_id in active_ids:
        adapt_roadmap_to_latest_evidence(
            db,
            roadmap_id=rm_id,
            user_id=user_id,
            reason=reason,
            trigger_type=trigger_type,
            new_weekly_learning_hours=new_weekly_learning_hours,
            new_target_timeline_weeks=new_target_timeline_weeks,
            focus_skill_slugs=focus_skill_slugs,
            commit=commit,
        )
        adapted += 1
    return adapted
