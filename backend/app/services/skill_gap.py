"""Deterministic Skill Gap Analysis Service.

For each required skill in a CareerRole:
  Gap = max(0, Required Proficiency - Current Proficiency)

When a student has no evidence for a skill:
  - `current_proficiency` is returned as `None` (never silently zero).
  - `status` is `"unknown"` and `evidence_source` is `"unknown"`.
  - For overall weighted gap prioritization, missing skills contribute their full
    `required_proficiency` to the weighted gap denominator while remaining clearly
    labeled as unassessed/unknown.
"""

from uuid import UUID

from app.models.career import CareerRole
from app.schemas.intelligence import SkillGapItem
from app.services.skill_intelligence import (
    StudentSkillSnapshot,
    proficiency_label,
    required_proficiency_label,
)


def calculate_skill_gaps(
    career: CareerRole,
    snapshots: dict[UUID, StudentSkillSnapshot],
) -> tuple[float, float, float, list[SkillGapItem], list[SkillGapItem]]:
    """Compute (overall_gap_score, readiness_alignment_pct, evidence_coverage_pct, all_items, priority_items)."""
    total_weighted_req = 0.0
    total_weighted_gap = 0.0
    total_weight = 0.0
    covered_weight = 0.0

    items: list[SkillGapItem] = []

    for rs in sorted(career.role_skills, key=lambda r: r.importance_weight, reverse=True):
        snap: StudentSkillSnapshot | None = snapshots.get(rs.skill_id)
        req_prof = float(rs.required_proficiency)
        total_weight += rs.importance_weight
        total_weighted_req += rs.importance_weight * req_prof

        if snap is None or snap.proficiency_level is None:
            current_prof = None
            curr_label = "Unknown"
            evidence_source = "unknown"
            is_verified = False
            gap = req_prof
            status = "unknown"
        else:
            covered_weight += rs.importance_weight
            current_prof = round(snap.proficiency_level, 2)
            curr_label = proficiency_label(current_prof)
            evidence_source = snap.evidence_source
            is_verified = snap.is_verified
            gap = round(max(0.0, req_prof - current_prof), 2)
            status = "met" if gap == 0.0 else "needs_improvement"

        total_weighted_gap += rs.importance_weight * gap
        priority_score = round(rs.importance_weight * gap, 2)

        items.append(
            SkillGapItem(
                skill_id=rs.skill_id,
                skill_slug=rs.skill.slug,
                skill_name=rs.skill.name,
                skill_category=rs.skill.category,
                required_proficiency=rs.required_proficiency,
                required_proficiency_label=required_proficiency_label(rs.required_proficiency),
                current_proficiency=current_prof,
                current_proficiency_label=curr_label,
                gap=gap,
                importance_weight=rs.importance_weight,
                importance_label=rs.importance_label,
                evidence_source=evidence_source,
                is_verified=is_verified,
                status=status,
                priority_score=priority_score,
            )
        )

    overall_gap_score = (
        round((total_weighted_gap / total_weighted_req) * 100.0, 1)
        if total_weighted_req > 0
        else 0.0
    )
    readiness_alignment_pct = round(max(0.0, 100.0 - overall_gap_score), 1)
    evidence_coverage_pct = round((covered_weight / total_weight) * 100.0, 1) if total_weight > 0 else 0.0

    priority_items = sorted(
        [item for item in items if item.gap > 0],
        key=lambda i: i.priority_score,
        reverse=True,
    )

    return overall_gap_score, readiness_alignment_pct, evidence_coverage_pct, items, priority_items
