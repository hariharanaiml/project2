from datetime import datetime
from urllib.parse import urlparse
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _validate_optional_http_url(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("URL must use http:// or https:// and include a valid host")
    return cleaned


class DefaultMilestoneSpec(BaseModel):
    title: str
    description: str
    target_skill_slug: str | None = None
    estimated_hours: float = 3.0


class ProjectTemplatePublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    career_role_id: UUID
    career_title: str = ""
    slug: str
    title: str
    description: str
    difficulty: int
    estimated_hours: float
    suggested_tech_stack: list[str] = Field(default_factory=list)
    required_skill_slugs: list[str] = Field(default_factory=list)
    developed_skill_slugs: list[str] = Field(default_factory=list)
    learning_outcomes: list[str] = Field(default_factory=list)
    default_milestones: list[DefaultMilestoneSpec] = Field(default_factory=list)


class ProjectRecommendationItem(BaseModel):
    template_id: UUID
    slug: str
    title: str
    description: str
    difficulty: int
    difficulty_label: str
    career_role_id: UUID
    career_title: str
    career_relevance_score: float
    gap_alignment_score: float
    required_skills: list[str] = Field(default_factory=list)
    skills_developed: list[str] = Field(default_factory=list)
    target_gap_skills: list[str] = Field(default_factory=list)
    learning_outcomes: list[str] = Field(default_factory=list)
    estimated_hours: float
    suggested_tech_stack: list[str] = Field(default_factory=list)
    milestones: list[DefaultMilestoneSpec] = Field(default_factory=list)
    why_recommended: str
    explanation_source: str = "deterministic_fallback"
    already_selected: bool = False


class ProjectRecommendationsResponse(BaseModel):
    career_role_id: UUID
    career_title: str
    experience_level: str
    recommendations: list[ProjectRecommendationItem] = Field(default_factory=list)


class ProjectMilestoneCreate(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=5, max_length=2000)
    target_skill_id: UUID | None = None
    estimated_hours: float = Field(default=3.0, gt=0.0, le=200.0)


class ProjectMilestonePublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    student_project_id: UUID
    sequence_number: int
    title: str
    description: str
    status: str
    target_skill_id: UUID | None = None
    target_skill_name: str | None = None
    estimated_hours: float
    completion_notes: str | None = None
    completed_at: datetime | None = None


class ProjectMilestoneUpdateRequest(BaseModel):
    status: str = Field(pattern="^(pending|in_progress|completed|skipped)$")
    completion_notes: str | None = Field(default=None, max_length=2000)


class ProjectCreateRequest(BaseModel):
    project_template_id: UUID | None = None
    career_role_id: UUID | None = None
    title: str | None = Field(default=None, min_length=3, max_length=200)
    description: str | None = Field(default=None, min_length=10, max_length=4000)
    difficulty: int = Field(default=2, ge=1, le=5)
    estimated_hours: float = Field(default=12.0, gt=0.0, le=500.0)
    tech_stack: list[str] = Field(default_factory=list)
    target_skill_slugs: list[str] = Field(default_factory=list)
    learning_outcomes: list[str] = Field(default_factory=list)
    repository_url: str | None = Field(default=None, max_length=500)
    demo_url: str | None = Field(default=None, max_length=500)
    start_immediately: bool = True
    milestones: list[ProjectMilestoneCreate] = Field(default_factory=list)
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("repository_url", "demo_url")
    @classmethod
    def check_urls(cls, v: str | None) -> str | None:
        return _validate_optional_http_url(v)


class ProjectStatusUpdateRequest(BaseModel):
    status: str = Field(pattern="^(planned|active|submitted|completed|archived)$")
    repository_url: str | None = Field(default=None, max_length=500)
    demo_url: str | None = Field(default=None, max_length=500)

    @field_validator("repository_url", "demo_url")
    @classmethod
    def check_urls(cls, v: str | None) -> str | None:
        return _validate_optional_http_url(v)


class ProjectEvidenceSubmitRequest(BaseModel):
    submission_type: str = Field(default="completion", pattern="^(completion|milestone|repository_snapshot)$")
    repository_url: str | None = Field(default=None, max_length=500)
    demo_url: str | None = Field(default=None, max_length=500)
    summary: str = Field(min_length=20, max_length=4000)
    artifacts: list[str] = Field(default_factory=list)
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("repository_url", "demo_url")
    @classmethod
    def check_urls(cls, v: str | None) -> str | None:
        return _validate_optional_http_url(v)


class ProjectEvidenceSubmissionPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    student_project_id: UUID
    user_id: UUID
    submission_type: str
    repository_url: str | None = None
    demo_url: str | None = None
    summary: str
    artifacts: list[str] = Field(default_factory=list)
    verification_status: str
    reviewer_notes: str | None = None
    submitted_at: datetime
    verified_at: datetime | None = None


class StudentProjectSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    career_role_id: UUID
    career_title: str
    project_template_id: UUID | None = None
    title: str
    description: str
    difficulty: int
    status: str
    progress_pct: float
    estimated_hours: float
    tech_stack: list[str] = Field(default_factory=list)
    repository_url: str | None = None
    demo_url: str | None = None
    milestone_count: int = 0
    completed_milestone_count: int = 0
    created_at: datetime
    updated_at: datetime


class StudentProjectDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    career_role_id: UUID
    career_title: str
    career_category: str
    project_template_id: UUID | None = None
    title: str
    description: str
    difficulty: int
    status: str
    progress_pct: float
    estimated_hours: float
    tech_stack: list[str] = Field(default_factory=list)
    target_skill_slugs: list[str] = Field(default_factory=list)
    learning_outcomes: list[str] = Field(default_factory=list)
    repository_url: str | None = None
    demo_url: str | None = None
    started_at: datetime | None = None
    submitted_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    milestones: list[ProjectMilestonePublic] = Field(default_factory=list)
    evidence_submissions: list[ProjectEvidenceSubmissionPublic] = Field(default_factory=list)


class SkillEvidenceRecordPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    skill_id: UUID
    skill_slug: str
    skill_name: str
    skill_category: str
    evidence_source: str
    verification_status: str
    proficiency_level: float | None = None
    proficiency_label: str
    confidence: float
    related_assessment_attempt_id: UUID | None = None
    related_project_id: UUID | None = None
    evidence_reference: str | None = None
    notes: str | None = None
    created_at: datetime
    updated_at: datetime


class SkillPassportSummary(BaseModel):
    total_records: int
    verified_skills_count: int
    candidate_evidence_count: int
    self_reported_count: int
    records: list[SkillEvidenceRecordPublic] = Field(default_factory=list)


MENTOR_TOPIC_PATTERN = (
    "^(project_understanding|requirements|architecture|technology_selection|"
    "database_design|api_design|implementation_plan|milestone_breakdown|"
    "testing_strategy|debugging|deployment|project_review)$"
)


class ProjectMentorRequest(BaseModel):
    topic: str = Field(default="architecture", pattern=MENTOR_TOPIC_PATTERN)
    question: str = Field(min_length=8, max_length=2000)


class ProjectMentorGuidanceOutput(BaseModel):
    summary: str = Field(min_length=10, max_length=3000)
    recommendations: list[str] = Field(default_factory=list, max_length=8)
    architecture_notes: list[str] = Field(default_factory=list, max_length=8)
    implementation_steps: list[str] = Field(default_factory=list, max_length=8)
    testing_checklist: list[str] = Field(default_factory=list, max_length=8)
    warnings: list[str] = Field(default_factory=list, max_length=6)
    next_milestone_focus: str | None = Field(default=None, max_length=300)


class ProjectMentorLogPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    student_project_id: UUID
    mentor_topic: str
    question: str
    guidance: ProjectMentorGuidanceOutput
    ai_metadata: dict = Field(default_factory=dict)
    created_at: datetime


class EvidenceVerifyRequest(BaseModel):
    related_project_id: UUID | None = None
    related_assessment_attempt_id: UUID | None = None
    verification_notes: str = Field(
        default="Verified against completed project milestones and submitted repository artifacts.",
        min_length=10,
        max_length=1000,
    )


class EvidenceRejectRequest(BaseModel):
    reason: str = Field(
        default="Candidate signal rejected during review.",
        min_length=5,
        max_length=500,
    )


class SkillEvidenceHistoryResponse(BaseModel):
    skill_id: UUID
    skill_slug: str
    skill_name: str
    skill_category: str
    current_proficiency: float | None = None
    proficiency_label: str
    is_verified: bool
    evidence_source: str
    records: list[SkillEvidenceRecordPublic] = Field(default_factory=list)


