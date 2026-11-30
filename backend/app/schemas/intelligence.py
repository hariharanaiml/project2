from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class StudentSkillPublic(BaseModel):
    skill_id: UUID
    skill_slug: str
    skill_name: str
    skill_category: str
    proficiency_level: float | None
    proficiency_label: str
    evidence_source: str  # "assessment", "self_reported", "mixed", "project", "unknown"
    is_verified: bool
    assessment_score_pct: float | None = None
    last_assessed_at: datetime | None = None


class ScoreBreakdown(BaseModel):
    skill_alignment_score: float
    interest_alignment_score: float
    preferred_career_bonus: float
    skill_weight: float = 0.75
    interest_weight: float = 0.15
    preferred_career_weight: float = 0.10


class CareerMatchItem(BaseModel):
    career_role_id: UUID
    slug: str
    title: str
    category: str
    match_score: float
    evidence_coverage_pct: float
    confidence_level: str  # "low", "moderate", "high"
    matching_skills: list[str]
    missing_or_weak_skills: list[str]
    unknown_skills: list[str]
    score_breakdown: ScoreBreakdown
    explanation: str
    ai_insight: str | None = None
    insight_source: str = "deterministic_fallback"


class CareerMatchesResponse(BaseModel):
    disclaimer: str
    matches: list[CareerMatchItem]


class SkillGapItem(BaseModel):
    skill_id: UUID
    skill_slug: str
    skill_name: str
    skill_category: str
    required_proficiency: int
    required_proficiency_label: str
    current_proficiency: float | None
    current_proficiency_label: str
    gap: float
    importance_weight: float
    importance_label: str
    evidence_source: str  # "assessment", "self_reported", "mixed", "unknown"
    is_verified: bool
    status: str  # "met", "needs_improvement", "unknown"
    priority_score: float


class CareerGapInsight(BaseModel):
    summary: str
    strongest_areas: list[str]
    priority_focus_areas: list[str]
    beginner_explanation: str
    source: str  # "llm" or "deterministic_fallback"


class SkillGapAnalysisResponse(BaseModel):
    career_role_id: UUID
    career_title: str
    career_category: str
    overall_gap_score: float
    readiness_alignment_pct: float
    evidence_coverage_pct: float
    skills: list[SkillGapItem]
    priority_skills: list[SkillGapItem] = Field(default_factory=list)
    insights: CareerGapInsight
