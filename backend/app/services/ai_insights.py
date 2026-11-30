"""Structured AI Insights Service with strict Pydantic validation and deterministic fallbacks.

Strict rules:
  - Backend calculations determine all scores, gaps, and rankings.
  - LLM may only generate natural-language explanations grounded in backend facts.
  - All LLM outputs are validated with Pydantic; any failure falls back deterministically.
"""

import json

import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import get_settings
from app.schemas.assessment import AssessmentSummaryInsights, SkillAssessmentBreakdown
from app.schemas.intelligence import CareerGapInsight, CareerMatchItem, SkillGapItem


class _MatchInsightPayload(BaseModel):
    insight: str


def _call_llm_json(system_prompt: str, user_prompt: str) -> dict | None:
    settings = get_settings()
    if not settings.llm_api_key:
        return None

    url = f"{settings.llm_base_url.rstrip('/')}/chat/completions"
    headers = {
        "Authorization": f"Bearer {settings.llm_api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": settings.llm_model,
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }

    try:
        with httpx.Client(timeout=settings.llm_timeout_seconds) as client:
            resp = client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            return json.loads(content)
    except Exception:
        return None


def generate_assessment_insights(
    career_title: str,
    score_percentage: float,
    breakdowns: list[SkillAssessmentBreakdown],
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

    llm_raw = _call_llm_json(
        "You are a technical career advisor. Return valid JSON with keys: "
        "summary (string), strongest_areas (list of strings), weakest_areas (list of strings), "
        "recommended_next_step (string). Never invent scores or change numbers.",
        json.dumps(
            {
                "career_title": career_title,
                "score_percentage": score_percentage,
                "skill_breakdown": [b.model_dump(mode="json") for b in breakdowns],
            }
        ),
    )

    if llm_raw:
        try:
            validated = AssessmentSummaryInsights(
                summary=llm_raw["summary"],
                strongest_areas=llm_raw.get("strongest_areas", strongest),
                weakest_areas=llm_raw.get("weakest_areas", weakest),
                recommended_next_step=llm_raw.get("recommended_next_step", fallback_next),
                source="llm",
            )
            return validated
        except (ValidationError, KeyError, TypeError):
            pass

    return AssessmentSummaryInsights(
        summary=fallback_summary,
        strongest_areas=strongest,
        weakest_areas=weakest,
        recommended_next_step=fallback_next,
        source="deterministic_fallback",
    )


def generate_skill_gap_insights(
    career_title: str,
    overall_gap_score: float,
    evidence_coverage_pct: float,
    skills: list[SkillGapItem],
    priority_skills: list[SkillGapItem],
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

    llm_raw = _call_llm_json(
        "You are a technical mentor explaining skill gaps to a student in beginner-friendly language. "
        "Return valid JSON with keys: summary, strongest_areas (list), priority_focus_areas (list), "
        "beginner_explanation. Do not invent scores or alter numbers.",
        json.dumps(
            {
                "career_title": career_title,
                "overall_gap_score": overall_gap_score,
                "evidence_coverage_pct": evidence_coverage_pct,
                "priority_skills": [p.skill_name for p in priority_skills[:4]],
                "strongest_skills": strongest,
            }
        ),
    )

    if llm_raw:
        try:
            return CareerGapInsight(
                summary=llm_raw["summary"],
                strongest_areas=llm_raw.get("strongest_areas", strongest),
                priority_focus_areas=llm_raw.get("priority_focus_areas", priority_names),
                beginner_explanation=llm_raw["beginner_explanation"],
                source="llm",
            )
        except (ValidationError, KeyError, TypeError):
            pass

    return CareerGapInsight(
        summary=fallback_summary,
        strongest_areas=strongest,
        priority_focus_areas=priority_names,
        beginner_explanation=beginner_expl,
        source="deterministic_fallback",
    )


def enrich_career_match_insight(match: CareerMatchItem) -> CareerMatchItem:
    """Attach a concise explanation (LLM if available, else deterministic fallback)."""
    fallback_insight = match.explanation
    llm_raw = _call_llm_json(
        "Return valid JSON with a single key 'insight' (a 1-2 sentence explanation of why this career "
        "fits or needs more evidence, based strictly on the provided numbers).",
        match.model_dump_json(),
    )
    if llm_raw:
        try:
            parsed = _MatchInsightPayload.model_validate(llm_raw)
            return match.model_copy(update={"ai_insight": parsed.insight, "insight_source": "llm"})
        except ValidationError:
            pass

    return match.model_copy(
        update={"ai_insight": fallback_insight, "insight_source": "deterministic_fallback"}
    )
