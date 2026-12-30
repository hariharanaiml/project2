from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class RoadmapResourcePublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    roadmap_item_id: UUID
    title: str
    resource_type: str
    url: str | None = None
    description: str
    is_verified: bool
    verification_status: str = "unverified"


class RoadmapItemPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    roadmap_phase_id: UUID
    title: str
    description: str
    related_skill_id: UUID | None = None
    related_skill_name: str | None = None
    learning_objective: str
    task_type: str
    estimated_hours: float
    difficulty: int
    sequence_number: int
    due_date: datetime | None = None
    status: str
    completed_at: datetime | None = None
    skipped_reason: str | None = None
    resources: list[RoadmapResourcePublic] = Field(default_factory=list)


class RoadmapPhasePublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    roadmap_id: UUID
    phase_title: str
    description: str
    sequence_number: int
    start_week: int
    end_week: int
    status: str
    items: list[RoadmapItemPublic] = Field(default_factory=list)
    total_hours: float = 0.0
    completed_hours: float = 0.0
    completed_items_count: int = 0
    total_items_count: int = 0


class RoadmapProgressStats(BaseModel):
    total_items: int
    completed_items: int
    in_progress_items: int
    pending_items: int
    skipped_items: int
    completion_percentage: float
    total_estimated_hours: float
    completed_hours: float
    remaining_hours: float
    weekly_workload_hours: float
    available_weekly_hours: float = 0.0
    is_overloaded: bool = False
    overload_hours_per_week: float = 0.0
    workload_status: str = "within_budget"
    active_phase_index: int


class RoadmapAdaptationLogPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    roadmap_id: UUID
    reason: str
    trigger_type: str
    changes_summary: str
    affected_skills: list[str] = Field(default_factory=list)
    created_at: datetime


class RoadmapRevisionPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    roadmap_id: UUID
    revision_number: int
    change_reason: str
    previous_snapshot: dict = Field(default_factory=dict)
    updated_snapshot: dict = Field(default_factory=dict)
    created_at: datetime


class RoadmapEventPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    roadmap_id: UUID
    roadmap_item_id: UUID | None = None
    event_type: str
    event_metadata: dict = Field(default_factory=dict)
    created_at: datetime


class RoadmapSummary(BaseModel):
    id: UUID
    career_role_id: UUID
    career_title: str
    career_category: str
    title: str
    status: str
    duration_weeks: int
    weekly_learning_hours: int
    completion_percentage: float
    completed_items: int
    total_items: int
    created_at: datetime


class RoadmapRevisionPage(BaseModel):
    items: list[RoadmapRevisionPublic] = Field(default_factory=list)
    total: int
    limit: int
    offset: int
    has_more: bool


class RoadmapEventPage(BaseModel):
    items: list[RoadmapEventPublic] = Field(default_factory=list)
    total: int
    limit: int
    offset: int
    has_more: bool


class RoadmapDetail(BaseModel):
    id: UUID
    user_id: UUID
    career_role_id: UUID
    career_title: str
    career_category: str
    title: str
    description: str
    duration_weeks: int
    weekly_learning_hours: int
    status: str
    generation_method: str
    generation_version: int = 1
    ai_metadata: dict | None = None
    created_at: datetime
    updated_at: datetime
    phases: list[RoadmapPhasePublic] = Field(default_factory=list)
    stats: RoadmapProgressStats
    latest_adaptation: RoadmapAdaptationLogPublic | None = None
    revisions: list[RoadmapRevisionPublic] = Field(default_factory=list)
    recent_events: list[RoadmapEventPublic] = Field(default_factory=list)
    # Pagination metadata for the bounded history preview included in detail.
    revisions_total: int = 0
    revisions_limit: int = 20
    revisions_has_more: bool = False
    events_total: int = 0
    events_limit: int = 20
    events_has_more: bool = False


class RoadmapGenerateRequest(BaseModel):
    career_role_id: UUID
    weekly_learning_hours: int | None = Field(default=None, ge=1, le=80)
    target_timeline_weeks: int | None = Field(default=None, ge=2, le=52)
    idempotency_key: str | None = Field(default=None, max_length=128)


class RoadmapStatusUpdateRequest(BaseModel):
    status: str = Field(pattern="^(draft|active|completed|archived)$")


class RoadmapItemStatusUpdateRequest(BaseModel):
    status: str = Field(pattern="^(pending|in_progress|completed|skipped)$")
    skipped_reason: str | None = Field(default=None, max_length=255)


class RoadmapAdaptRequest(BaseModel):
    reason: str | None = Field(
        default="Update roadmap according to latest technical assessment results and evidence",
        max_length=255,
    )
    new_weekly_learning_hours: int | None = Field(default=None, ge=1, le=80)
    new_target_timeline_weeks: int | None = Field(default=None, ge=2, le=52)
    new_career_role_id: UUID | None = None
    focus_skill_slugs: list[str] = Field(default_factory=list)
    idempotency_key: str | None = Field(default=None, max_length=128)
