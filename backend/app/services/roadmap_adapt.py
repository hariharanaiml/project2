"""Adaptive Roadmap Update Service.

Rules:
  - Recalculate affected skill proficiencies and career skill gaps.
  - PRESERVE completed tasks (completion timestamps, statuses, progress history intact).
  - Modify future pending tasks only when justified by evidence.
  - Explain what changed and why.
  - Store revision log in RoadmapAdaptationLog.
"""

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.career import CareerRole, Skill
from app.models.roadmap import (
    Roadmap,
    RoadmapAdaptationLog,
    RoadmapEvent,
    RoadmapItem,
    RoadmapPhase,
    RoadmapRevision,
)
from app.services.skill_gap import calculate_skill_gaps
from app.services.skill_intelligence import get_student_skill_snapshots


def adapt_roadmap_to_latest_evidence(
    db: Session,
    roadmap_id: UUID,
    user_id: UUID,
    reason: str = "Recalculated from latest technical assessment results and evidence",
    trigger_type: str = "assessment_result",
) -> tuple[Roadmap, RoadmapAdaptationLog]:
    """Adapt pending tasks in an active roadmap based on the student's latest skill evidence."""
    roadmap = db.scalar(
        select(Roadmap)
        .where(Roadmap.id == roadmap_id, Roadmap.user_id == user_id)
        .options(
            selectinload(Roadmap.phases)
            .selectinload(RoadmapPhase.items)
            .selectinload(RoadmapItem.related_skill),
            selectinload(Roadmap.career_role),
        )
    )
    if roadmap is None:
        raise ValueError("Roadmap not found or unauthorized")

    # 1. Fetch latest snapshots & skill gaps
    career = roadmap.career_role
    snapshots = get_student_skill_snapshots(db, user_id)
    overall_gap, readiness_pct, coverage_pct, all_skills, priority_skills = calculate_skill_gaps(
        career, snapshots
    )
    gaps_by_skill_id = {s.skill_id: s for s in all_skills}

    # Capture pre-adaptation snapshot
    previous_snapshot = {
        "overall_gap_score": overall_gap,
        "readiness_alignment_pct": readiness_pct,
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
    }

    # 2. Iterate through phases and pending items
    changes: list[str] = []
    affected_skill_names: set[str] = set()

    for phase in roadmap.phases:
        # Check phase status
        phase_items = phase.items
        all_completed = len(phase_items) > 0 and all(
            item.status in ("completed", "skipped") for item in phase_items
        )
        if all_completed and phase.status != "completed":
            phase.status = "completed"
            changes.append(f"Marked '{phase.phase_title}' as completed.")

        for item in phase_items:
            # RULE: NEVER modify completed items
            if item.status in ("completed", "skipped"):
                continue

            # If item has a related skill, evaluate latest evidence
            if item.related_skill_id and item.related_skill_id in gaps_by_skill_id:
                gap_item = gaps_by_skill_id[item.related_skill_id]
                skill_name = gap_item.skill_name

                # Case A: Skill target was met via recent assessment (gap == 0)
                if gap_item.status == "met" and gap_item.is_verified:
                    if item.estimated_hours > 1.5 and item.task_type == "concept":
                        old_hours = item.estimated_hours
                        item.estimated_hours = 1.0
                        item.description = (
                            f"[Accelerated] Verified competency achieved in assessment ({gap_item.current_proficiency}/5). "
                            "Review advanced patterns or proceed directly to milestone integration."
                        )
                        changes.append(
                            f"Accelerated '{item.title}' (reduced from {old_hours}h to 1.0h due to verified mastery of {skill_name})."
                        )
                        affected_skill_names.add(skill_name)

                # Case B: Skill was assessed with remaining gap
                elif gap_item.is_verified and gap_item.gap > 0:
                    if "Targeted Booster" not in item.title and item.task_type == "practice":
                        item.title = f"Targeted Booster: {skill_name} Practice Lab"
                        item.description = (
                            f"Customized practice addressing specific weak points identified in assessment "
                            f"(current level: {gap_item.current_proficiency}/5, target: {gap_item.required_proficiency}/5)."
                        )
                        changes.append(f"Updated '{skill_name}' practice to targeted booster mode.")
                        affected_skill_names.add(skill_name)

    if not changes:
        summary_text = "No pending task adjustments required; existing plan is well-aligned with latest evidence."
    else:
        summary_text = f"Adapted {len(changes)} task(s): " + " ".join(changes)

    # 3. Create adaptation audit record, revision snapshot, and lifecycle event
    log = RoadmapAdaptationLog(
        roadmap_id=roadmap.id,
        reason=reason,
        trigger_type=trigger_type,
        changes_summary=summary_text,
        affected_skills=list(affected_skill_names),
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
        "affected_skills": sorted(affected_skill_names),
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

    db.commit()
    db.refresh(roadmap)
    db.refresh(log)
    return roadmap, log
