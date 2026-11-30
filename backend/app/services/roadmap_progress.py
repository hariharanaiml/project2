"""Deterministic calculations for roadmap progress, workloads, and metrics.

Formulas:
  - completed_items: count of items with status == "completed"
  - total_items: total count of items in the roadmap
  - completion_percentage = round((completed_items / total_items) * 100.0, 1) if total_items > 0 else 0.0
  - completed_hours: sum of estimated_hours for completed items
  - remaining_hours: sum of estimated_hours for pending and in_progress items
  - weekly_workload_hours: round(remaining_hours / remaining_weeks, 1)

Strict rule:
  - Skipped items are NEVER counted as completed.
  - Completion percentage reflects roadmap task progress, NOT overall career readiness.
"""

from app.models.roadmap import Roadmap, RoadmapPhase
from app.schemas.roadmap import RoadmapPhasePublic, RoadmapProgressStats


def calculate_phase_stats(phase: RoadmapPhase) -> tuple[float, float, int, int]:
    """Calculate (total_hours, completed_hours, completed_count, total_count) for a phase."""
    total_hours = sum(item.estimated_hours for item in phase.items)
    completed_hours = sum(
        item.estimated_hours for item in phase.items if item.status == "completed"
    )
    completed_count = sum(1 for item in phase.items if item.status == "completed")
    total_count = len(phase.items)
    return total_hours, completed_hours, completed_count, total_count


def calculate_roadmap_progress_stats(roadmap: Roadmap) -> RoadmapProgressStats:
    """Calculate holistic progress metrics for a roadmap."""
    all_items = [item for phase in roadmap.phases for item in phase.items]

    total_items = len(all_items)
    completed_items = sum(1 for item in all_items if item.status == "completed")
    in_progress_items = sum(1 for item in all_items if item.status == "in_progress")
    pending_items = sum(1 for item in all_items if item.status == "pending")
    skipped_items = sum(1 for item in all_items if item.status == "skipped")

    completion_percentage = (
        round((completed_items / total_items) * 100.0, 1) if total_items > 0 else 0.0
    )

    total_estimated_hours = sum(item.estimated_hours for item in all_items)
    completed_hours = sum(
        item.estimated_hours for item in all_items if item.status == "completed"
    )
    remaining_hours = sum(
        item.estimated_hours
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

    # Calculate realistic weekly workload: distribute remaining hours across remaining duration
    duration = max(1, roadmap.duration_weeks)
    weekly_workload_hours = round(min(float(roadmap.weekly_learning_hours), remaining_hours / duration), 1)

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
        active_phase_index=active_phase_index,
    )
