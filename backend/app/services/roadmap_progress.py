"""Deterministic calculations for roadmap progress, workloads, and metrics.

Formulas:
  - completed_items: count of items with status == "completed"
  - total_items: total count of items in the roadmap
  - completion_percentage = round((completed_items / total_items) * 100.0, 1) if total_items > 0 else 0.0
  - completed_hours: sum of estimated_hours for completed items
  - remaining_hours: sum of estimated_hours for pending and in_progress items
  - weekly_workload_hours: round(remaining_hours / duration_weeks, 1) (unclamped actual pace)

Strict rule:
  - Skipped items are NEVER counted as completed.
  - Completion percentage reflects roadmap task progress, NOT overall career readiness.
  - Overloaded schedules are NEVER hidden by clamping weekly_workload_hours to weekly capacity.
"""

from uuid import UUID

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models.roadmap import Roadmap, RoadmapEvent, RoadmapItem, RoadmapPhase
from app.schemas.roadmap import RoadmapProgressStats


def calculate_phase_stats(phase: RoadmapPhase) -> tuple[float, float, int, int]:
    """Calculate (total_hours, completed_hours, completed_count, total_count) for a phase."""
    total_hours = sum(float(item.estimated_hours or 0.0) for item in phase.items)
    completed_hours = sum(
        float(item.estimated_hours or 0.0) for item in phase.items if item.status == "completed"
    )
    completed_count = sum(1 for item in phase.items if item.status == "completed")
    total_count = len(phase.items)
    return total_hours, completed_hours, completed_count, total_count


def calculate_roadmap_progress_stats(roadmap: Roadmap) -> RoadmapProgressStats:
    """Calculate holistic progress and transparent weekly workload metrics for a roadmap."""
    all_items = [item for phase in roadmap.phases for item in phase.items]

    total_items = len(all_items)
    completed_items = sum(1 for item in all_items if item.status == "completed")
    in_progress_items = sum(1 for item in all_items if item.status == "in_progress")
    pending_items = sum(1 for item in all_items if item.status == "pending")
    skipped_items = sum(1 for item in all_items if item.status == "skipped")

    completion_percentage = (
        round((completed_items / total_items) * 100.0, 1) if total_items > 0 else 0.0
    )

    total_estimated_hours = sum(float(item.estimated_hours or 0.0) for item in all_items)
    completed_hours = sum(
        float(item.estimated_hours or 0.0) for item in all_items if item.status == "completed"
    )
    remaining_hours = sum(
        float(item.estimated_hours or 0.0)
        for item in all_items
        if item.status in ("pending", "in_progress")
    )

    # Active phase is the first phase with pending or in-progress items
    active_phase_index = 0
    for idx, phase in enumerate(roadmap.phases):
        has_active_items = any(
            item.status in ("pending", "in_progress") for item in phase.items
        )
        if has_active_items:
            active_phase_index = idx
            break

    available_weekly_hours = round(max(0.0, float(roadmap.weekly_learning_hours or 0.0)), 1)
    raw_duration = roadmap.duration_weeks
    if raw_duration is None or raw_duration <= 0:
        weekly_workload_hours = round(max(0.0, remaining_hours), 1)
        is_overloaded = remaining_hours > 0.0
        overload_hours_per_week = round(
            max(0.0, weekly_workload_hours - available_weekly_hours), 1
        ) if is_overloaded else 0.0
        workload_status = "invalid_duration"
    else:
        weekly_workload_hours = round(max(0.0, remaining_hours / raw_duration), 1)
        is_overloaded = weekly_workload_hours > available_weekly_hours
        overload_hours_per_week = (
            round(max(0.0, weekly_workload_hours - available_weekly_hours), 1)
            if is_overloaded
            else 0.0
        )
        workload_status = "overloaded" if is_overloaded else "within_budget"

    return RoadmapProgressStats(
        total_items=total_items,
        completed_items=completed_items,
        in_progress_items=in_progress_items,
        pending_items=pending_items,
        skipped_items=skipped_items,
        completion_percentage=completion_percentage,
        total_estimated_hours=round(total_estimated_hours, 1),
        completed_hours=round(completed_hours, 1),
        remaining_hours=round(remaining_hours, 1),
        weekly_workload_hours=weekly_workload_hours,
        available_weekly_hours=available_weekly_hours,
        is_overloaded=is_overloaded,
        overload_hours_per_week=overload_hours_per_week,
        workload_status=workload_status,
        active_phase_index=active_phase_index,
    )


def compute_phase_week_spans(total_weeks: int) -> list[tuple[int, int]]:
    """Distribute week ranges across 4 sequential phases strictly within [1, total_weeks]."""
    w_total = max(2, min(52, total_weeks))
    if w_total == 2:
        return [(1, 1), (1, 1), (2, 2), (2, 2)]
    if w_total == 3:
        return [(1, 1), (2, 2), (2, 2), (3, 3)]
    w1 = max(1, round(w_total * 0.25))
    w2 = max(1, round(w_total * 0.30))
    w3 = max(1, round(w_total * 0.25))
    while w1 + w2 + w3 >= w_total:
        if w2 >= w1 and w2 >= w3 and w2 > 1:
            w2 -= 1
        elif w1 > 1:
            w1 -= 1
        elif w3 > 1:
            w3 -= 1
        else:
            break
    return [
        (1, w1),
        (w1 + 1, w1 + w2),
        (w1 + w2 + 1, w1 + w2 + w3),
        (w1 + w2 + w3 + 1, w_total),
    ]


def min_realistic_hours(
    item: RoadmapItem,
    *,
    concept_floor: float = 1.0,
    practice_floor: float = 1.0,
    assessment_floor: float = 1.0,
    project_floor: float = 4.0,
) -> float:
    """Return realistic minimum effort floor for a task without faking tiny durations."""
    current = float(item.estimated_hours or 1.0)
    if item.task_type == "project":
        floor = project_floor
    elif item.task_type == "assessment":
        floor = assessment_floor
    elif item.task_type == "practice":
        floor = practice_floor
    else:
        floor = concept_floor
    return min(current, max(floor, round(current * 0.5, 1)))


def _defer_pending_item(
    db: Session,
    *,
    phase: RoadmapPhase,
    item: RoadmapItem,
    reason_label: str,
    deferred_tasks: list[dict],
    changes: list[str],
) -> float:
    """Remove an unstarted pending task from the active horizon with explicit audit logging."""
    removed_hours = float(item.estimated_hours or 0.0)
    skill_name = item.related_skill.name if item.related_skill else None
    deferred_tasks.append(
        {
            "title": item.title,
            "skill_name": skill_name,
            "task_type": item.task_type,
            "estimated_hours": round(removed_hours, 1),
            "phase_title": phase.phase_title,
            "reason": reason_label,
        }
    )
    changes.append(
        f"Deferred '{item.title}' ({removed_hours:.1f}h) from '{phase.phase_title}' ({reason_label})."
    )
    if item.id is not None:
        db.execute(
            update(RoadmapEvent)
            .where(RoadmapEvent.roadmap_item_id == item.id)
            .values(roadmap_item_id=None)
        )
    if item in phase.items:
        phase.items.remove(item)
    return removed_hours


def enforce_roadmap_workload_budget(
    db: Session,
    roadmap: Roadmap,
    *,
    gaps_by_skill_id: dict,
    changes: list[str],
    newly_added_ids: set[UUID] | None = None,
    protected_focus_skill_ids: set[UUID] | None = None,
    skill_priority_scores: dict[UUID, float] | None = None,
    concept_floor: float = 1.0,
    practice_floor: float = 1.0,
    assessment_floor: float = 1.0,
    project_floor: float = 4.0,
    prune_orphan_phase_assessments: bool = False,
) -> tuple[list[dict], dict | None]:
    """Ensure active pending workload fits weekly capacity, deferring and reporting overflow."""
    added_ids = newly_added_ids or set()
    focus_ids = protected_focus_skill_ids or set()
    prio_map = skill_priority_scores or {}

    effective_weeks = max(1, roadmap.duration_weeks or 1)
    effective_weekly = max(1, roadmap.weekly_learning_hours or 1)
    max_total_hours = round(float(effective_weekly) * float(effective_weeks), 1)

    def _active_pairs() -> list[tuple[RoadmapPhase, RoadmapItem]]:
        return [
            (phase, item)
            for phase in sorted(roadmap.phases, key=lambda p: p.sequence_number)
            for item in phase.items
            if item.status in ("pending", "in_progress")
        ]

    pending_hours = round(
        sum(float(item.estimated_hours or 0.0) for _, item in _active_pairs()),
        1,
    )
    deferred_tasks: list[dict] = []
    essential_deferred = False

    if pending_hours > max_total_hours + 1e-6:
        # Pass 1: Defer off-career and already verified-met pending items first
        off_career_candidates: list[tuple[RoadmapPhase, RoadmapItem]] = []
        verified_met_candidates: list[tuple[RoadmapPhase, RoadmapItem]] = []
        for phase, item in _active_pairs():
            if item.status != "pending" or item.id in added_ids:
                continue
            if item.related_skill_id and item.related_skill_id in focus_ids:
                continue
            if item.task_type in ("project", "assessment") and phase.sequence_number == 4:
                continue
            if item.related_skill_id is not None and item.related_skill_id not in gaps_by_skill_id:
                off_career_candidates.append((phase, item))
            elif (
                item.related_skill_id is not None
                and item.related_skill_id in gaps_by_skill_id
                and gaps_by_skill_id[item.related_skill_id].status == "met"
                and gaps_by_skill_id[item.related_skill_id].is_verified
            ):
                verified_met_candidates.append((phase, item))

        for group, reason_label in (
            (list(reversed(off_career_candidates)), "off-target career task deferred for budget"),
            (list(reversed(verified_met_candidates)), "verified skill already met"),
        ):
            for phase, item in group:
                if pending_hours <= max_total_hours + 1e-6:
                    break
                pending_hours = round(
                    pending_hours
                    - _defer_pending_item(
                        db,
                        phase=phase,
                        item=item,
                        reason_label=reason_label,
                        deferred_tasks=deferred_tasks,
                        changes=changes,
                    ),
                    1,
                )

    if pending_hours > max_total_hours + 1e-6:
        # Pass 2: Conservatively compress pending tasks down to realistic minimums
        overage = round(pending_hours - max_total_hours, 1)
        compressible = [
            item
            for _, item in _active_pairs()
            if item.status == "pending"
            and float(item.estimated_hours)
            > min_realistic_hours(
                item,
                concept_floor=concept_floor,
                practice_floor=practice_floor,
                assessment_floor=assessment_floor,
                project_floor=project_floor,
            )
            + 1e-6
        ]
        compressible.sort(
            key=lambda it: (
                1 if (it.id in added_ids or (it.related_skill_id in focus_ids)) else 0,
                -float(it.estimated_hours),
            )
        )
        total_slack = round(
            sum(
                float(it.estimated_hours)
                - min_realistic_hours(
                    it,
                    concept_floor=concept_floor,
                    practice_floor=practice_floor,
                    assessment_floor=assessment_floor,
                    project_floor=project_floor,
                )
                for it in compressible
            ),
            1,
        )
        if total_slack > 0 and compressible:
            saved_total = 0.0
            scale = min(1.0, overage / total_slack)
            compressed_count = 0
            for it in compressible:
                floor_h = min_realistic_hours(
                    it,
                    concept_floor=concept_floor,
                    practice_floor=practice_floor,
                    assessment_floor=assessment_floor,
                    project_floor=project_floor,
                )
                slack = max(0.0, float(it.estimated_hours) - floor_h)
                if slack <= 0 or saved_total >= overage - 1e-6:
                    continue
                reduction = min(slack, max(0.1, round(slack * scale, 1)))
                new_h = round(max(floor_h, float(it.estimated_hours) - reduction), 1)
                actual_saved = round(float(it.estimated_hours) - new_h, 1)
                if actual_saved > 0:
                    it.estimated_hours = new_h
                    saved_total = round(saved_total + actual_saved, 1)
                    compressed_count += 1
            for it in compressible:
                if saved_total >= overage - 1e-6:
                    break
                floor_h = min_realistic_hours(
                    it,
                    concept_floor=concept_floor,
                    practice_floor=practice_floor,
                    assessment_floor=assessment_floor,
                    project_floor=project_floor,
                )
                extra = min(
                    round(overage - saved_total, 1),
                    round(float(it.estimated_hours) - floor_h, 1),
                )
                if extra > 0:
                    it.estimated_hours = round(float(it.estimated_hours) - extra, 1)
                    saved_total = round(saved_total + extra, 1)
            pending_hours = round(
                sum(float(item.estimated_hours or 0.0) for _, item in _active_pairs()),
                1,
            )
            if compressed_count > 0 and saved_total > 0:
                changes.append(
                    f"Rescaled {compressed_count} pending task(s) (-{saved_total:.1f}h) to align with {effective_weekly}h/wk over {effective_weeks}w."
                )

    if pending_hours > max_total_hours + 1e-6:
        # First defer any pending task whose realistic minimum alone exceeds max_total_hours
        for phase, item in list(_active_pairs()):
            if pending_hours <= max_total_hours + 1e-6:
                break
            if item.status == "pending" and float(item.estimated_hours or 0.0) > max_total_hours + 1e-6:
                if item.task_type in ("project", "assessment"):
                    essential_deferred = True
                pending_hours = round(
                    pending_hours
                    - _defer_pending_item(
                        db,
                        phase=phase,
                        item=item,
                        reason_label=f"minimum realistic effort exceeds {max_total_hours:.1f}h total capacity",
                        deferred_tasks=deferred_tasks,
                        changes=changes,
                    ),
                    1,
                )

    if pending_hours > max_total_hours + 1e-6:
        # Pass 3: Defer remaining lowest-priority pending items deterministically
        remaining_pending = [
            (phase, item)
            for phase, item in _active_pairs()
            if item.status == "pending"
        ]

        def _retention_priority(pair: tuple[RoadmapPhase, RoadmapItem]) -> tuple:
            phase, item = pair
            is_protected = item.id in added_ids or (
                item.related_skill_id is not None and item.related_skill_id in focus_ids
            )
            is_capstone_or_final = (
                item.task_type == "project"
                or (item.task_type == "assessment" and phase.sequence_number == 4)
            )
            is_phase_quiz = item.task_type == "assessment" and phase.sequence_number < 4
            gap_item = gaps_by_skill_id.get(item.related_skill_id) if item.related_skill_id else None
            if item.related_skill_id and item.related_skill_id in prio_map:
                base_score = prio_map[item.related_skill_id]
            elif gap_item is not None:
                base_score = round(gap_item.importance_weight * max(0.2, gap_item.gap), 3)
            else:
                base_score = 0.0
            task_factor = 0.85 if item.task_type == "practice" else 1.0
            tier = 3 if is_protected else (2 if is_capstone_or_final else (0 if is_phase_quiz else 1))
            return (tier, round(base_score * task_factor, 3), -phase.sequence_number, -item.sequence_number)

        remaining_pending.sort(key=_retention_priority)
        for phase, item in remaining_pending:
            if pending_hours <= max_total_hours + 1e-6:
                break
            if item.task_type == "project" or (item.task_type == "assessment" and phase.sequence_number == 4):
                essential_deferred = True
            pending_hours = round(
                pending_hours
                - _defer_pending_item(
                    db,
                    phase=phase,
                    item=item,
                    reason_label=f"deferred to respect {effective_weekly}h/wk workload budget",
                    deferred_tasks=deferred_tasks,
                    changes=changes,
                ),
                1,
            )

    if prune_orphan_phase_assessments:
        for phase in sorted(roadmap.phases, key=lambda p: p.sequence_number):
            if phase.sequence_number >= 4:
                continue
            skill_items = [i for i in phase.items if i.task_type in ("concept", "practice")]
            assessments = [i for i in phase.items if i.task_type == "assessment" and i.status == "pending"]
            if not skill_items and assessments:
                for assess_item in assessments:
                    _defer_pending_item(
                        db,
                        phase=phase,
                        item=assess_item,
                        reason_label="phase skill tasks deferred to respect workload budget",
                        deferred_tasks=deferred_tasks,
                        changes=changes,
                    )

    # Reconcile phase statuses cleanly
    has_active_phase_set = False
    for phase in sorted(roadmap.phases, key=lambda p: p.sequence_number):
        if len(phase.items) > 0:
            if all(i.status in ("completed", "skipped") for i in phase.items):
                if phase.status != "completed":
                    phase.status = "completed"
            elif phase.status == "completed":
                phase.status = "in_progress"
            if any(i.status in ("pending", "in_progress") for i in phase.items):
                if not has_active_phase_set:
                    phase.status = "in_progress"
                    has_active_phase_set = True
        else:
            if phase.status in ("completed", "in_progress"):
                phase.status = "pending"

    db.flush()
    final_pending_hours = round(
        sum(float(item.estimated_hours or 0.0) for _, item in _active_pairs()),
        1,
    )
    weekly_pace = round(final_pending_hours / effective_weeks, 1)

    scheduling_constraint: dict | None = None
    if final_pending_hours > max_total_hours + 1e-6:
        msg = (
            f"Scheduling constraint: active in-progress or irreducible tasks require {final_pending_hours:.1f}h "
            f"({weekly_pace:.1f}h/wk) across {effective_weeks}w, exceeding the {max_total_hours:.1f}h "
            f"({effective_weekly}h/wk) capacity."
        )
        scheduling_constraint = {
            "has_constraint": True,
            "code": "irreducible_active_workload",
            "message": msg,
            "available_total_hours": max_total_hours,
            "required_pending_hours": final_pending_hours,
            "weekly_budget_hours": effective_weekly,
            "calculated_weekly_workload_hours": weekly_pace,
            "deferred_count": len(deferred_tasks),
        }
        changes.append(msg)
        db.add(
            RoadmapEvent(
                roadmap_id=roadmap.id,
                event_type="workload_constraint_detected",
                event_metadata=scheduling_constraint,
            )
        )
    elif deferred_tasks:
        code = (
            "insufficient_capacity_for_essential_scope"
            if essential_deferred
            else "deferred_lower_priority_tasks"
        )
        msg = (
            f"Deferred {len(deferred_tasks)} lower-priority task(s) so scheduled workload "
            f"({final_pending_hours:.1f}h, {weekly_pace:.1f}h/wk) stays within {effective_weekly}h/wk."
        )
        if essential_deferred:
            msg = (
                f"Scheduling constraint: {max_total_hours:.1f}h ({effective_weekly}h/wk x {effective_weeks}w) "
                f"cannot fit realistic capstone/milestone scope alongside core remediation; {msg}"
            )
        scheduling_constraint = {
            "has_constraint": True,
            "code": code,
            "message": msg,
            "available_total_hours": max_total_hours,
            "required_pending_hours": final_pending_hours,
            "weekly_budget_hours": effective_weekly,
            "calculated_weekly_workload_hours": weekly_pace,
            "deferred_count": len(deferred_tasks),
        }
        db.add(
            RoadmapEvent(
                roadmap_id=roadmap.id,
                event_type="tasks_deferred",
                event_metadata={
                    "deferred_count": len(deferred_tasks),
                    "deferred_titles": [d["title"] for d in deferred_tasks],
                    "remaining_hours": final_pending_hours,
                    "weekly_budget_hours": effective_weekly,
                },
            )
        )
        if essential_deferred:
            db.add(
                RoadmapEvent(
                    roadmap_id=roadmap.id,
                    event_type="workload_constraint_detected",
                    event_metadata=scheduling_constraint,
                )
            )

    return deferred_tasks, scheduling_constraint
