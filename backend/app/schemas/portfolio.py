from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class PortfolioVisibilitySettings(BaseModel):
    show_verified_skills: bool = True
    show_self_reported_skills: bool = False
    show_assessments: bool = True
    show_completed_projects: bool = True
    show_github_evidence: bool = True
    show_roadmap_progress: bool = True
    show_readiness_summary: bool = True


class PortfolioUpdateRequest(BaseModel):
    headline: str | None = Field(default=None, min_length=3, max_length=200)
    bio: str | None = Field(default=None, max_length=2500)
    target_career_id: UUID | None = None
    is_public: bool | None = None
    visibility_settings: PortfolioVisibilitySettings | None = None


class ShareLinkCreateRequest(BaseModel):
    label: str = Field(default="Recruiter Share Link", min_length=2, max_length=120)
    expires_in_days: int | None = Field(default=30, ge=1, le=365)


class ShareLinkPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    label: str
    token_preview: str
    is_revoked: bool
    expires_at: datetime | None = None
    last_accessed_at: datetime | None = None
    access_count: int = 0
    created_at: datetime
    revoked_at: datetime | None = None


class ShareLinkCreatedResponse(ShareLinkPublic):
    share_token: str
    share_path: str


class PortfolioSkillEntry(BaseModel):
    skill_name: str
    skill_category: str
    proficiency_level: float | None = None
    proficiency_label: str
    evidence_source: str
    is_verified: bool


class PortfolioAssessmentEntry(BaseModel):
    career_title: str
    score_percentage: float | None = None
    correct_count: int
    total_questions: int
    submitted_at: datetime | None = None


class PortfolioProjectEntry(BaseModel):
    title: str
    career_title: str
    description: str
    difficulty: int
    tech_stack: list[str] = Field(default_factory=list)
    repository_url: str | None = None
    demo_url: str | None = None
    completed_milestones: int
    total_milestones: int
    verified_evidence_submitted: bool
    completed_at: datetime | None = None


class PortfolioGitHubEntry(BaseModel):
    repo_full_name: str
    repo_url: str
    is_private: bool = False
    detected_technologies: list[str] = Field(default_factory=list)
    has_tests: bool
    has_ci: bool
    has_docs: bool
    verification_status: str = "candidate"
    analyzed_at: datetime


class PortfolioRoadmapSummary(BaseModel):
    career_title: str
    completion_percentage: float
    completed_items: int
    total_items: int
    completed_phases: int
    total_phases: int


class PortfolioReadinessSummary(BaseModel):
    career_title: str
    readiness_alignment_pct: float
    evidence_coverage_pct: float
    overall_gap_score: float
    disclaimer: str


class PortfolioContentsSnapshot(BaseModel):
    verified_skills: list[PortfolioSkillEntry] = Field(default_factory=list)
    unverified_skills: list[PortfolioSkillEntry] = Field(default_factory=list)
    assessments: list[PortfolioAssessmentEntry] = Field(default_factory=list)
    completed_projects: list[PortfolioProjectEntry] = Field(default_factory=list)
    github_evidence: list[PortfolioGitHubEntry] = Field(default_factory=list)
    roadmap_progress: list[PortfolioRoadmapSummary] = Field(default_factory=list)
    readiness_summary: PortfolioReadinessSummary | None = None


class PrivatePortfolioResponse(BaseModel):
    id: UUID
    user_id: UUID
    headline: str
    bio: str | None = None
    target_career_id: UUID | None = None
    is_public: bool
    visibility_settings: PortfolioVisibilitySettings
    contents: PortfolioContentsSnapshot
    share_links: list[ShareLinkPublic] = Field(default_factory=list)
    last_synced_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class PublicPortfolioView(BaseModel):
    """Privacy-filtered public portfolio view: exposes zero PII, emails, or internal IDs."""

    student_display_name: str
    headline: str
    bio: str | None = None
    verified_skills: list[PortfolioSkillEntry] = Field(default_factory=list)
    unverified_skills: list[PortfolioSkillEntry] = Field(default_factory=list)
    assessments: list[PortfolioAssessmentEntry] = Field(default_factory=list)
    completed_projects: list[PortfolioProjectEntry] = Field(default_factory=list)
    github_evidence: list[PortfolioGitHubEntry] = Field(default_factory=list)
    roadmap_progress: list[PortfolioRoadmapSummary] = Field(default_factory=list)
    readiness_summary: PortfolioReadinessSummary | None = None
    last_synced_at: datetime | None = None
