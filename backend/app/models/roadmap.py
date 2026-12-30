from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.career import CareerRole, Skill
    from app.models.user import User


class Roadmap(Base):
    """Personalised learning roadmap connecting a student's profile to a target career."""

    __tablename__ = "roadmaps"
    __table_args__ = (
        CheckConstraint("duration_weeks >= 1 AND duration_weeks <= 52", name="ck_roadmaps_duration_range"),
        CheckConstraint("weekly_learning_hours >= 1 AND weekly_learning_hours <= 80", name="ck_roadmaps_hours_range"),
        UniqueConstraint("user_id", "idempotency_key", name="uq_roadmaps_user_idempotency"),
        Index(
            "uq_roadmaps_one_active_per_role",
            "user_id",
            "career_role_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
            sqlite_where=text("status = 'active'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    career_role_id: Mapped[UUID] = mapped_column(
        ForeignKey("career_roles.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    duration_weeks: Mapped[int] = mapped_column(Integer, nullable=False, default=12)
    weekly_learning_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="active", index=True
    )  # "draft", "active", "completed", "archived"
    generation_method: Mapped[str] = mapped_column(
        String(50), nullable=False, default="deterministic+ai"
    )
    generation_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    ai_metadata: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    user: Mapped["User"] = relationship("User")
    career_role: Mapped["CareerRole"] = relationship("CareerRole")
    phases: Mapped[list["RoadmapPhase"]] = relationship(
        "RoadmapPhase",
        back_populates="roadmap",
        cascade="all, delete-orphan",
        order_by="RoadmapPhase.sequence_number",
    )
    adaptation_logs: Mapped[list["RoadmapAdaptationLog"]] = relationship(
        "RoadmapAdaptationLog",
        back_populates="roadmap",
        cascade="all, delete-orphan",
        order_by="RoadmapAdaptationLog.created_at.desc()",
    )
    revisions: Mapped[list["RoadmapRevision"]] = relationship(
        "RoadmapRevision",
        back_populates="roadmap",
        cascade="all, delete-orphan",
        order_by="RoadmapRevision.revision_number.desc()",
    )
    events: Mapped[list["RoadmapEvent"]] = relationship(
        "RoadmapEvent",
        back_populates="roadmap",
        cascade="all, delete-orphan",
        order_by="RoadmapEvent.created_at.desc()",
    )


class RoadmapPhase(Base):
    """Sequential stage in a roadmap (e.g. Foundations, Core, Advanced, Capstone)."""

    __tablename__ = "roadmap_phases"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    roadmap_id: Mapped[UUID] = mapped_column(
        ForeignKey("roadmaps.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    phase_title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    start_week: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    end_week: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="pending"
    )  # "pending", "in_progress", "completed"

    roadmap: Mapped["Roadmap"] = relationship("Roadmap", back_populates="phases")
    items: Mapped[list["RoadmapItem"]] = relationship(
        "RoadmapItem",
        back_populates="phase",
        cascade="all, delete-orphan",
        order_by="RoadmapItem.sequence_number",
    )


class RoadmapItem(Base):
    """Actionable learning task, practice exercise, assessment, or practical project milestone."""

    __tablename__ = "roadmap_items"
    __table_args__ = (
        CheckConstraint("difficulty >= 1 AND difficulty <= 5", name="ck_roadmap_items_difficulty_range"),
        CheckConstraint("estimated_hours > 0", name="ck_roadmap_items_hours_positive"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    roadmap_phase_id: Mapped[UUID] = mapped_column(
        ForeignKey("roadmap_phases.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    related_skill_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("skills.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    learning_objective: Mapped[str] = mapped_column(Text, nullable=False)
    task_type: Mapped[str] = mapped_column(
        String(50), nullable=False, default="concept"
    )  # "concept", "practice", "assessment", "project"
    estimated_hours: Mapped[float] = mapped_column(Float, nullable=False, default=3.0)
    difficulty: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    due_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="pending", index=True
    )  # "pending", "in_progress", "completed", "skipped"
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    skipped_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)

    phase: Mapped["RoadmapPhase"] = relationship("RoadmapPhase", back_populates="items")
    related_skill: Mapped["Skill | None"] = relationship("Skill")
    resources: Mapped[list["RoadmapResource"]] = relationship(
        "RoadmapResource",
        back_populates="item",
        cascade="all, delete-orphan",
    )


class RoadmapResource(Base):
    """Verified or suggested learning material attached to a roadmap item."""

    __tablename__ = "roadmap_resources"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    roadmap_item_id: Mapped[UUID] = mapped_column(
        ForeignKey("roadmap_items.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    resource_type: Mapped[str] = mapped_column(
        String(50), nullable=False, default="documentation"
    )  # "documentation", "course", "tutorial", "practice", "article", "project_spec"
    url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    verification_status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="unverified", server_default="unverified"
    )  # "verified", "unverified", "suggested"

    item: Mapped["RoadmapItem"] = relationship("RoadmapItem", back_populates="resources")


class RoadmapAdaptationLog(Base):
    """Audit record capturing when, why, and how a roadmap adapted to student evidence."""

    __tablename__ = "roadmap_adaptation_logs"
    __table_args__ = (
        UniqueConstraint("roadmap_id", "idempotency_key", name="uq_roadmap_adapt_idem"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    roadmap_id: Mapped[UUID] = mapped_column(
        ForeignKey("roadmaps.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    trigger_type: Mapped[str] = mapped_column(
        String(50), nullable=False, default="assessment_result"
    )  # "assessment_result", "skill_update", "project_verified", "profile_change", "interview_feedback", "manual_adapt"
    changes_summary: Mapped[str] = mapped_column(Text, nullable=False)
    affected_skills: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    roadmap: Mapped["Roadmap"] = relationship("Roadmap", back_populates="adaptation_logs")


class RoadmapRevision(Base):
    """Snapshot-based revision record for roadmap adaptations."""

    __tablename__ = "roadmap_revisions"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    roadmap_id: Mapped[UUID] = mapped_column(
        ForeignKey("roadmaps.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    change_reason: Mapped[str] = mapped_column(String(255), nullable=False)
    previous_snapshot: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    updated_snapshot: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    roadmap: Mapped["Roadmap"] = relationship("Roadmap", back_populates="revisions")


class RoadmapEvent(Base):
    """Immutable lifecycle and progress event log for a roadmap."""

    __tablename__ = "roadmap_events"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    roadmap_id: Mapped[UUID] = mapped_column(
        ForeignKey("roadmaps.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    roadmap_item_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("roadmap_items.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    event_type: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    event_metadata: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    roadmap: Mapped["Roadmap"] = relationship("Roadmap", back_populates="events")
