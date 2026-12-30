"""Structured AI Insights Service with strict Pydantic validation and deterministic fallbacks.

Strict rules:
  - Backend calculations determine all scores, gaps, and rankings.
  - LLM may only generate natural-language explanations grounded in backend facts.
  - All LLM outputs are validated with Pydantic; any failure falls back deterministically.
  - Successful LLM output is cached per user with input hashing and single-flight protection.
  - Failed/malformed/fallback output is never cached.
"""

import logging
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ValidationError

from app.core.ai_control import cached_ai_json
from app.core.config import get_settings
from app.schemas.assessment import AssessmentSummaryInsights, SkillAssessmentBreakdown
from app.schemas.intelligence import CareerGapInsight, CareerMatchItem, SkillGapItem
from app.services.ai_provider import invoke_structured_ai

logger = logging.getLogger("careeros.ai_insights")

_INSIGHT_CACHE_VERSION = "3gq-a2-v1"


def _reconcile_skill_labels(
    ai_labels: list[str] | None,
    deterministic_labels: list[str],
) -> list[str]:
    """Keep only AI labels that match deterministic skill names; never invent skills.

    Labels are normalized to the canonical deterministic spelling. Unknown or
    mismatched labels are dropped. If no AI label survives (or the list is
    empty/malformed), the deterministic labels are returned unchanged.
    """
    deterministic = [label for label in deterministic_labels if isinstance(label, str) and label.strip()]
    if not deterministic:
        return []
    canonical = {label.strip().lower(): label.strip() for label in deterministic}
    if not isinstance(ai_labels, list):
        return list(deterministic)
    reconciled: list[str] = []
    seen: set[str] = set()
    for raw in ai_labels:
        if not isinstance(raw, str):
            continue
        key = raw.strip().lower()
        if key in canonical and key not in seen:
            seen.add(key)
            reconciled.append(canonical[key])
    if not reconciled:
        return list(deterministic)
    return reconciled[: len(deterministic)]


class _MatchInsightPayload(BaseModel):
    insight: str


class _AssessmentInsightPayload(BaseModel):
    summary: str
    strongest_areas: list[str] | None = None
    weakest_areas: list[str] | None = None
    recommended_next_step: str | None = None


class _SkillGapInsightPayload(BaseModel):
    summary: str
    strongest_areas: list[str] | None = None
    priority_focus_areas: list[str] | None = None
    beginner_explanation: str


def generate_assessment_insights(
    career_title: str,
    score_percentage: float,
    breakdowns: list[SkillAssessmentBreakdown],
    *,
    db: Any | None = None,
    user_id: UUID | str | None = None,
) -> AssessmentSummaryInsights:
    """Summarize assessment results using LLM if configured, else deterministic fallback."""
    sorted_skills = sorted(breakdowns, key=lambda b: b.calculated_proficiency, reverse=True)
    strongest = [b.skill_name for b in sorted_skills if b.accuracy_pct >= 60.0][:3]
    weakest = [b.skill_name for b in reversed(sorted_skills) if b.accuracy_pct < 60.0][:3]

    if not strongest and sorted_skills:
        strongest = [sorted_skills[0].skill_name]

    fallback_summary = (
        f"You scored {score_percentage:.1f}% on the {career_title} assessment across "
        f"{len(breakdowns)} skill areas. "
        + (f"Strongest areas: {', '.join(strongest)}. " if strongest else "")
        + (f"Focus next on: {', '.join(weakest)}." if weakest else "All tested areas met baseline accuracy.")
    )
    fallback_next = (
        f"Review the Skill Gap Analysis for {career_title} and practice {weakest[0]}."
        if weakest
        else f"Explore the Skill Gap Analysis for {career_title} to verify any remaining unassessed skills."
    )

    fallback = AssessmentSummaryInsights(
        summary=fallback_summary,
        strongest_areas=strongest,
        weakest_areas=weakest,
        recommended_next_step=fallback_next,
        source="deterministic_fallback",
    )
    settings = get_settings()
    if not settings.llm_api_key:
        return fallback

    system_prompt = (
        "You are a technical career advisor. Return valid JSON with keys: "
        "summary (string), strongest_areas (list of strings), weakest_areas (list of strings), "
        "recommended_next_step (string). Never invent scores or change numbers."
    )
    user_payload = {
        "career_title": career_title,
        "score_percentage": score_percentage,
        "skill_breakdown": [b.model_dump(mode="json") for b in breakdowns],
    }

    def _compute() -> dict | None:
        ai_payload, ai_meta = invoke_structured_ai(
            system_prompt=system_prompt,
            user_payload=user_payload,
            response_schema=_AssessmentInsightPayload,
            fallback_factory=lambda: _AssessmentInsightPayload(summary=fallback_summary),
        )
        if ai_meta.fallback_used:
            return None
        try:
            validated = AssessmentSummaryInsights(
                summary=ai_payload.summary,
                strongest_areas=_reconcile_skill_labels(ai_payload.strongest_areas, strongest),
                weakest_areas=_reconcile_skill_labels(ai_payload.weakest_areas, weakest),
                recommended_next_step=(
                    ai_payload.recommended_next_step
                    if ai_payload.recommended_next_step is not None
                    else fallback_next
                ),
                source="llm",
            )
            return validated.model_dump(mode="json")
        except (ValidationError, TypeError):
            return None

    if db is not None and user_id is not None:
        payload, _ = cached_ai_json(
            db=db,
            user_id=user_id,
            namespace="assessment_insights",
            cache_payload={
                "version": _INSIGHT_CACHE_VERSION,
                "career_title": career_title,
                "score_percentage": score_percentage,
                "breakdowns": [b.model_dump(mode="json") for b in breakdowns],
            },
            compute=_compute,
        )
    else:
        payload = _compute()

    if payload:
        try:
            return AssessmentSummaryInsights.model_validate(payload)
        except ValidationError:
            pass
    return fallback


def generate_skill_gap_insights(
    career_title: str,
    overall_gap_score: float,
    evidence_coverage_pct: float,
    skills: list[SkillGapItem],
    priority_skills: list[SkillGapItem],
    *,
    db: Any | None = None,
    user_id: UUID | str | None = None,
) -> CareerGapInsight:
    """Explain skill gaps in beginner-friendly language with deterministic fallback."""
    strongest = [s.skill_name for s in skills if s.status == "met"][:3]
    priority_names = [s.skill_name for s in priority_skills[:3]]
    unknown_count = sum(1 for s in skills if s.status == "unknown")

    fallback_summary = (
        f"Your current weighted skill gap for {career_title} is {overall_gap_score:.1f}% "
        f"with {evidence_coverage_pct:.1f}% of required skills backed by evidence."
    )
    if unknown_count:
        fallback_summary += f" {unknown_count} skill(s) have no assessment evidence yet."

    top_priority = priority_skills[0] if priority_skills else None
    beginner_expl = (
        f"{top_priority.skill_name} is your highest-priority gap ({top_priority.importance_label} importance): "
        f"target level is {top_priority.required_proficiency}/5 ({top_priority.required_proficiency_label}). "
        + (
            "Take the career assessment to establish a verified baseline."
            if top_priority.status == "unknown"
            else f"Your current level is {top_priority.current_proficiency}/5 ({top_priority.evidence_source})."
        )
        if top_priority
        else f"You currently meet all assessed skill targets for {career_title}."
    )

    fallback = CareerGapInsight(
        summary=fallback_summary,
        strongest_areas=strongest,
        priority_focus_areas=priority_names,
        beginner_explanation=beginner_expl,
        source="deterministic_fallback",
    )
    settings = get_settings()
    if not settings.llm_api_key:
        return fallback

    system_prompt = (
        "You are a technical mentor explaining skill gaps to a student in beginner-friendly language. "
        "Return valid JSON with keys: summary, strongest_areas (list), priority_focus_areas (list), "
        "beginner_explanation. Do not invent scores or alter numbers."
    )
    user_payload = {
        "career_title": career_title,
        "overall_gap_score": overall_gap_score,
        "evidence_coverage_pct": evidence_coverage_pct,
        "priority_skills": [p.skill_name for p in priority_skills[:4]],
        "strongest_skills": strongest,
    }

    def _compute() -> dict | None:
        ai_payload, ai_meta = invoke_structured_ai(
            system_prompt=system_prompt,
            user_payload=user_payload,
            response_schema=_SkillGapInsightPayload,
            fallback_factory=lambda: _SkillGapInsightPayload(
                summary=fallback_summary,
                beginner_explanation=beginner_expl,
            ),
        )
        if ai_meta.fallback_used:
            return None
        try:
            validated = CareerGapInsight(
                summary=ai_payload.summary,
                strongest_areas=_reconcile_skill_labels(ai_payload.strongest_areas, strongest),
                priority_focus_areas=_reconcile_skill_labels(
                    ai_payload.priority_focus_areas, priority_names
                ),
                beginner_explanation=ai_payload.beginner_explanation,
                source="llm",
            )
            return validated.model_dump(mode="json")
        except (ValidationError, TypeError):
            return None

    if db is not None and user_id is not None:
        payload, _ = cached_ai_json(
            db=db,
            user_id=user_id,
            namespace="skill_gap_insights",
            cache_payload={
                "version": _INSIGHT_CACHE_VERSION,
                "career_title": career_title,
                "overall_gap_score": overall_gap_score,
                "evidence_coverage_pct": evidence_coverage_pct,
                "skills": [s.model_dump(mode="json") for s in skills],
                "priority_skills": [p.model_dump(mode="json") for p in priority_skills],
            },
            compute=_compute,
        )
    else:
        payload = _compute()

    if payload:
        try:
            return CareerGapInsight.model_validate(payload)
        except ValidationError:
            pass
    return fallback


def enrich_career_match_insight(
    match: CareerMatchItem,
    *,
    db: Any | None = None,
    user_id: UUID | str | None = None,
) -> CareerMatchItem:
    """Attach a concise explanation (LLM if available, else deterministic fallback)."""
    fallback_insight = match.explanation
    settings = get_settings()
    if not settings.llm_api_key:
        return match.model_copy(
            update={"ai_insight": fallback_insight, "insight_source": "deterministic_fallback"}
        )

    system_prompt = (
        "Return valid JSON with a single key 'insight' (a 1-2 sentence explanation of why this career "
        "fits or needs more evidence, based strictly on the provided numbers)."
    )

    def _compute() -> dict | None:
        ai_payload, ai_meta = invoke_structured_ai(
            system_prompt=system_prompt,
            user_payload=match.model_dump(mode="json"),
            response_schema=_MatchInsightPayload,
            fallback_factory=lambda: _MatchInsightPayload(insight=fallback_insight),
        )
        if ai_meta.fallback_used:
            return None
        try:
            return {"insight": _MatchInsightPayload.model_validate(ai_payload).insight}
        except ValidationError:
            return None

    if db is not None and user_id is not None:
        payload, _ = cached_ai_json(
            db=db,
            user_id=user_id,
            namespace="career_match_insights",
            cache_payload={
                "version": _INSIGHT_CACHE_VERSION,
                "match": match.model_dump(mode="json"),
            },
            compute=_compute,
        )
    else:
        payload = _compute()

    if payload:
        try:
            parsed = _MatchInsightPayload.model_validate(payload)
            return match.model_copy(
                update={"ai_insight": parsed.insight, "insight_source": "llm"}
            )
        except ValidationError:
            pass

    return match.model_copy(
        update={"ai_insight": fallback_insight, "insight_source": "deterministic_fallback"}
    )
