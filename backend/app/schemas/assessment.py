from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class AssessmentQuestionPublic(BaseModel):
    """Public question schema. Deliberately omits correct_option_index and explanation."""

    id: UUID
    skill_id: UUID
    skill_name: str
    prompt: str
    options: list[str]
    difficulty: int
    order_index: int


class AssessmentPublic(BaseModel):
    id: UUID
    career_role_id: UUID
    career_title: str
    title: str
    description: str
    estimated_minutes: int
    question_count: int
    questions: list[AssessmentQuestionPublic]


class AttemptCreateResponse(BaseModel):
    attempt_id: UUID
    assessment_id: UUID
    career_role_id: UUID
    career_title: str
    status: str
    total_questions: int
    started_at: datetime


class AnswerSubmissionItem(BaseModel):
    question_id: UUID
    selected_option_index: int = Field(ge=0, le=3)


class AssessmentSubmitRequest(BaseModel):
    answers: list[AnswerSubmissionItem] = Field(min_length=1)


class AssessmentAnswerResult(BaseModel):
    question_id: UUID
    skill_id: UUID
    skill_name: str
    prompt: str
    options: list[str]
    selected_option_index: int
    correct_option_index: int
    is_correct: bool
    difficulty: int
    explanation: str


class SkillAssessmentBreakdown(BaseModel):
    skill_id: UUID
    skill_name: str
    correct_count: int
    total_count: int
    accuracy_pct: float
    calculated_proficiency: float
    proficiency_label: str


class AssessmentSummaryInsights(BaseModel):
    summary: str
    strongest_areas: list[str]
    weakest_areas: list[str]
    recommended_next_step: str
    source: str  # "llm" or "deterministic_fallback"


class AssessmentAttemptResult(BaseModel):
    attempt_id: UUID
    assessment_id: UUID
    career_role_id: UUID
    career_title: str
    status: str
    score_percentage: float | None
    correct_count: int | None
    total_questions: int
    started_at: datetime
    submitted_at: datetime | None
    skill_breakdown: list[SkillAssessmentBreakdown] = Field(default_factory=list)
    answers: list[AssessmentAnswerResult] = Field(default_factory=list)
    insights: AssessmentSummaryInsights | None = None


class AssessmentAttemptSummary(BaseModel):
    attempt_id: UUID
    assessment_id: UUID
    career_role_id: UUID
    career_title: str
    status: str
    score_percentage: float | None
    correct_count: int | None
    total_questions: int
    started_at: datetime
    submitted_at: datetime | None
