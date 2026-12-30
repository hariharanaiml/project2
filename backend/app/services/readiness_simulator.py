"""Transparent Career Readiness Simulator Engine (Phase 5B).

Reuses exact Phase 2 skill-gap and career-matching formulas over immutable,
in-memory copies of StudentSkillSnapshot so real student evidence can NEVER be mutated.

Important: Readiness is an internal platform indicator of rubric skill coverage and
proficiency alignment—NEVER an employment probability or hiring guarantee.
"""

from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.career import CareerRole, RoleSkill, Skill
from app.models.project import ProjectTemplate
from app.models.simulator import SimulationScenario
from app.models.student_profile import StudentProfile
from app.schemas.simulator import (
    ReadinessSimulationRequest,
    ReadinessSimulationResponse,
    SavedSimulationScenarioPublic,
    ScenarioCompareRequest,
    ScenarioCompareResponse,
    SimulatedSkillDelta,
)
from app.services.career_matching import (
    _compute_interest_alignment,
    _compute_preferred_career_bonus,
)
from app.services.skill_gap import calculate_skill_gaps
from app.services.skill_intelligence import (
    StudentSkillSnapshot,
    get_student_skill_snapshots,
)

SIMULATOR_DISCLAIMER = (
    "Readiness score is a transparent CareerOS AI platform indicator measuring weighted "
    "technical skill alignment against role rubrics—NOT employment probability or a job guarantee."
)


def _evidence_confidence(source: str, is_verified: bool) -> float:
    if is_verified and source in ("assessment", "assessment_verified", "mixed"):
        return 0.9
    if is_verified and source in ("project", "project_verified"):
        return 0.78
    if source == "self_reported":
        return 0.35
    if source == "github_candidate":
        return 0.35
    return 0.0


def _compute_match_score_from_snapshots(
    career: CareerRole,
    snapshots: dict[UUID, StudentSkillSnapshot],
    profile: StudentProfile | None,
) -> float:
    total_weight = sum(rs.importance_weight for rs in career.role_skills)
    weighted_ratio_sum = 0.0
    for rs in career.role_skills:
        snap = snapshots.get(rs.skill_id)
        if snap is None or snap.proficiency_level is None:
            continue
        ratio = min(1.0, snap.proficiency_level / float(rs.required_proficiency))
        weighted_ratio_sum += rs.importance_weight * ratio

    skill_alignment = round((weighted_ratio_sum / total_weight) * 100.0, 1) if total_weight > 0 else 0.0
    interests = (profile.interests or []) if profile else []
    preferred = profile.preferred_career if profile else None
    interest_align = _compute_interest_alignment(interests, career)
    pref_bonus = _compute_preferred_career_bonus(preferred, career)
    return round(0.75 * skill_alignment + 0.15 * interest_align + 0.10 * pref_bonus, 1)


def run_readiness_simulation(
    db: Session,
    *,
    user_id: UUID,
    payload: ReadinessSimulationRequest,
) -> ReadinessSimulationResponse:
    """Execute a pure, deterministic what-if simulation without mutating real skill/evidence tables."""
    career = db.scalar(
        select(CareerRole)
        .where(CareerRole.id == payload.career_role_id)
        .options(selectinload(CareerRole.role_skills).selectinload(RoleSkill.skill))
    )
    if career is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Career role not found")

    profile = db.scalar(select(StudentProfile).where(StudentProfile.user_id == user_id))
    base_snapshots = get_student_skill_snapshots(db, user_id)
    base_gap, base_readiness, base_cov, base_items, _ = calculate_skill_gaps(career, base_snapshots)
    base_match = _compute_match_score_from_snapshots(career, base_snapshots, profile)

    # Copy snapshots in-memory only; never write back to StudentSkill
    sim_snapshots: dict[UUID, StudentSkillSnapshot] = dict(base_snapshots)
    all_skills = list(db.scalars(select(Skill)).all())
    by_id = {s.id: s for s in all_skills}
    by_slug = {s.slug: s for s in all_skills}

    assumptions: list[str] = []

    # 1. Apply hypothetical completed projects deterministically (capped using same project rubric formula)
    for tpl_id in payload.simulated_project_template_ids:
        tpl = db.scalar(select(ProjectTemplate).where(ProjectTemplate.id == tpl_id))
        if tpl is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Simulated project template {tpl_id} not found",
            )
        project_prof = round(min(3.5, max(2.2, 1.5 + tpl.difficulty * 0.5)), 2)
        assumptions.append(
            f"Simulated project '{tpl.title}' completion applies verified project ceiling {project_prof}/5.0 to developed skills."
        )
        for slug in tpl.developed_skill_slugs or []:
            skill = by_slug.get(slug)
            if skill is None:
                continue
            existing = sim_snapshots.get(skill.id)
            if existing is None or (existing.proficiency_level or 0.0) < project_prof or not existing.is_verified:
                sim_snapshots[skill.id] = StudentSkillSnapshot(
                    skill_id=skill.id,
                    skill_slug=skill.slug,
                    skill_name=skill.name,
                    skill_category=skill.category,
                    proficiency_level=project_prof,
                    evidence_source="project",
                    is_verified=True,
                )

    # 2. Apply explicit simulated skill targets
    for adj in payload.skill_adjustments:
        skill = by_id.get(adj.skill_id) if adj.skill_id else by_slug.get(adj.skill_slug or "")
        if skill is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Simulated skill not found in catalogue",
            )
        sim_snapshots[skill.id] = StudentSkillSnapshot(
            skill_id=skill.id,
            skill_slug=skill.slug,
            skill_name=skill.name,
            skill_category=skill.category,
            proficiency_level=round(adj.target_proficiency, 2),
            evidence_source=adj.simulated_evidence_source,
            is_verified=True,
        )
        assumptions.append(
            f"Assumed '{skill.name}' reaches {adj.target_proficiency:.1f}/5.0 via {adj.simulated_evidence_source} evidence."
        )

    sim_gap, sim_readiness, sim_cov, sim_items, sim_priority = calculate_skill_gaps(career, sim_snapshots)
    sim_match = _compute_match_score_from_snapshots(career, sim_snapshots, profile)

    base_by_id = {i.skill_id: i for i in base_items}
    total_weighted_req = sum(rs.importance_weight * float(rs.required_proficiency) for rs in career.role_skills)

    skill_deltas: list[SimulatedSkillDelta] = []
    for sim_item in sim_items:
        base_item = base_by_id[sim_item.skill_id]
        before_prof = base_item.current_proficiency
        after_prof = sim_item.current_proficiency
        delta_prof = round((after_prof or 0.0) - (before_prof or 0.0), 2)
        gap_reduction = round(base_item.gap - sim_item.gap, 2)
        contrib_pct = (
            round(((sim_item.importance_weight * gap_reduction) / total_weighted_req) * 100.0, 1)
            if total_weighted_req > 0
            else 0.0
        )
        skill_deltas.append(
            SimulatedSkillDelta(
                skill_id=sim_item.skill_id,
                skill_slug=sim_item.skill_slug,
                skill_name=sim_item.skill_name,
                importance_weight=sim_item.importance_weight,
                required_proficiency=sim_item.required_proficiency,
                current_proficiency=before_prof,
                simulated_proficiency=after_prof,
                proficiency_delta=delta_prof,
                readiness_contribution_pct=contrib_pct,
                evidence_before=base_item.evidence_source,
                evidence_after=sim_item.evidence_source,
                confidence_before=_evidence_confidence(base_item.evidence_source, base_item.is_verified),
                confidence_after=_evidence_confidence(sim_item.evidence_source, sim_item.is_verified),
                status_before=base_item.status,
                status_after=sim_item.status,
            )
        )

    readiness_delta = round(sim_readiness - base_readiness, 1)
    remaining_gaps = [f"{g.skill_name} (gap {g.gap:.1f})" for g in sim_priority]

    explanation = (
        f"Current weighted gap for {career.title} is {base_gap:.1f}% (readiness {base_readiness:.1f}%). "
        f"Under these assumptions, weighted gap changes to {sim_gap:.1f}% (projected readiness {sim_readiness:.1f}%, "
        f"{readiness_delta:+.1f} pts; evidence coverage {base_cov:.1f}% -> {sim_cov:.1f}%)."
    )

    response_obj = ReadinessSimulationResponse(
        scenario_id=None,
        scenario_title=payload.scenario_title,
        career_role_id=career.id,
        career_title=career.title,
        disclaimer=SIMULATOR_DISCLAIMER,
        mutates_real_evidence=False,
        current_readiness_pct=base_readiness,
        projected_readiness_pct=sim_readiness,
        readiness_delta_pct=readiness_delta,
        current_gap_score=base_gap,
        projected_gap_score=sim_gap,
        current_evidence_coverage_pct=base_cov,
        projected_evidence_coverage_pct=sim_cov,
        current_match_score=base_match,
        projected_match_score=sim_match,
        skill_changes=skill_deltas,
        remaining_gaps=remaining_gaps,
        assumptions=assumptions or ["No overrides supplied; scenario equals current verified baseline."],
        calculation_explanation=explanation,
    )

    if payload.save_scenario:
        saved = SimulationScenario(
            user_id=user_id,
            career_role_id=career.id,
            title=payload.scenario_title,
            assumptions={
                "skill_adjustments": [a.model_dump(mode="json") for a in payload.skill_adjustments],
                "simulated_project_template_ids": [str(pid) for pid in payload.simulated_project_template_ids],
            },
            baseline_readiness_pct=base_readiness,
            projected_readiness_pct=sim_readiness,
            result_payload=response_obj.model_dump(mode="json"),
            created_at=datetime.now(timezone.utc),
        )
        db.add(saved)
        db.commit()
        db.refresh(saved)
        response_obj = response_obj.model_copy(update={"scenario_id": saved.id})

    return response_obj


def compare_readiness_scenarios(
    db: Session,
    *,
    user_id: UUID,
    payload: ScenarioCompareRequest,
) -> ScenarioCompareResponse:
    results: list[ReadinessSimulationResponse] = []
    career_title = ""
    for item in payload.scenarios:
        forced = item.model_copy(
            update={"career_role_id": payload.career_role_id, "save_scenario": False}
        )
        sim = run_readiness_simulation(db, user_id=user_id, payload=forced)
        career_title = sim.career_title
        results.append(sim)

    return ScenarioCompareResponse(
        career_role_id=payload.career_role_id,
        career_title=career_title,
        disclaimer=SIMULATOR_DISCLAIMER,
        results=results,
    )


def list_saved_scenarios(
    db: Session,
    *,
    user_id: UUID,
    limit: int = 20,
    offset: int = 0,
) -> list[SavedSimulationScenarioPublic]:
    rows = list(
        db.scalars(
            select(SimulationScenario)
            .where(SimulationScenario.user_id == user_id)
            .order_by(SimulationScenario.created_at.desc(), SimulationScenario.id.desc())
            .offset(offset)
            .limit(limit)
        ).all()
    )
    return [SavedSimulationScenarioPublic.model_validate(r) for r in rows]


def delete_saved_scenario(db: Session, *, scenario_id: UUID, user_id: UUID) -> None:
    row = db.scalar(select(SimulationScenario).where(SimulationScenario.id == scenario_id))
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Simulation scenario not found")
    if row.user_id != user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to delete scenario")
    db.delete(row)
    db.commit()
