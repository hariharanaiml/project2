from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class MockInterviewCreateRequest(BaseModel):
    career_role_id: UUID
    student_project_id: UUID | None = None
    difficulty: str = Field(
        default="standard",
        pattern="^(foundational|standard|advanced)$",
    )
    question_count: int = Field(default=5, ge=3, le=10)
    idempotency_key: str | None = Field(default=None, max_length=128)


class MockInterviewQuestionPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    sequence_number: int
    question_type: str
    target_skill_id: UUID | None = None
    target_skill_name: str | None = None
    difficulty: int
    prompt: str
    max_score: float = 5.0


class MockInterviewAnswerInput(BaseModel):
    question_id: UUID
    answer_text: str = Field(min_length=15, max_length=6000)


class MockInterviewSubmitRequest(BaseModel):
    answers: list[MockInterviewAnswerInput] = Field(min_length=1)


class RubricBreakdown(BaseModel):
    technical_correctness: float = Field(ge=1.0, le=5.0)
    conceptual_understanding: float = Field(ge=1.0, le=5.0)
    problem_solving: float = Field(ge=1.0, le=5.0)
    practical_application: float = Field(ge=1.0, le=5.0)
    communication_clarity: float = Field(ge=1.0, le=5.0)
    project_understanding: float = Field(ge=1.0, le=5.0)


class MockInterviewAnswerEvaluation(BaseModel):
    question_id: UUID
    sequence_number: int
    question_type: str
    target_skill_name: str | None = None
    prompt: str
    expected_key_points: list[str] = Field(default_factory=list)
    answer_text: str
    rubric_scores: RubricBreakdown
    question_score: float
    feedback: str
    improvement_suggestions: list[str] = Field(default_factory=list)
    evaluated_at: datetime


class MockInterviewSessionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    career_role_id: UUID
    career_title: str
    student_project_id: UUID | None = None
    difficulty: str
    status: str
    question_count: int
    overall_score: float | None = None
    started_at: datetime
    submitted_at: datetime | None = None
    evaluated_at: datetime | None = None


class MockInterviewSessionDetail(BaseModel):
    id: UUID
    user_id: UUID
    career_role_id: UUID
    career_title: str
    student_project_id: UUID | None = None
    difficulty: str
    status: str
    question_count: int
    overall_score: float | None = None
    rubric_summary: RubricBreakdown | None = None
    weak_competencies: list[str] = Field(default_factory=list)
    recommended_learning_tasks: list[str] = Field(default_factory=list)
    overall_feedback: str | None = None
    ai_metadata: dict = Field(default_factory=dict)
    questions: list[MockInterviewQuestionPublic] = Field(default_factory=list)
    evaluations: list[MockInterviewAnswerEvaluation] = Field(default_factory=list)
    started_at: datetime
    submitted_at: datetime | None = None
    evaluated_at: datetime | None = None
