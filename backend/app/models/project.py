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
from app.core.evidence_identity import compute_evidence_idempotency_key

if TYPE_CHECKING:
    from app.models.career import CareerRole, Skill
    from app.models.user import User


class ProjectTemplate(Base):
    """Structured career-grounded project catalogue template."""

    __tablename__ = "project_templates"
    __table_args__ = (
        CheckConstraint("difficulty >= 1 AND difficulty <= 5", name="ck_project_templates_difficulty_range"),
        CheckConstraint("estimated_hours > 0", name="ck_project_templates_hours_positive"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    career_role_id: Mapped[UUID] = mapped_column(
        ForeignKey("career_roles.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    slug: Mapped[str] = mapped_column(String(120), unique=True, index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    difficulty: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    estimated_hours: Mapped[float] = mapped_column(Float, nullable=False, default=12.0)

    suggested_tech_stack: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")
    required_skill_slugs: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")
    developed_skill_slugs: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")
    learning_outcomes: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")
    default_milestones: Mapped[list[dict]] = mapped_column(JSON, default=list, server_default="[]")

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    career_role: Mapped["CareerRole"] = relationship("CareerRole")


class StudentProject(Base):
    """Student-owned practical project with lifecycle status and milestone progress."""

    __tablename__ = "student_projects"
    __table_args__ = (
        CheckConstraint("difficulty >= 1 AND difficulty <= 5", name="ck_student_projects_difficulty_range"),
        CheckConstraint("estimated_hours > 0", name="ck_student_projects_hours_positive"),
        CheckConstraint("progress_pct >= 0.0 AND progress_pct <= 100.0", name="ck_student_projects_progress_range"),
        UniqueConstraint("user_id", "idempotency_key", name="uq_student_projects_user_idempotency"),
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
    project_template_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("project_templates.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )

    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    difficulty: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="planned", index=True
    )  # "planned", "active", "submitted", "completed", "archived"
    progress_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0, server_default="0")
    estimated_hours: Mapped[float] = mapped_column(Float, nullable=False, default=12.0)

    tech_stack: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")
    target_skill_slugs: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")
    learning_outcomes: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")

    repository_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    demo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)

    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    user: Mapped["User"] = relationship("User")
    career_role: Mapped["CareerRole"] = relationship("CareerRole")
    template: Mapped["ProjectTemplate | None"] = relationship("ProjectTemplate")
    milestones: Mapped[list["ProjectMilestone"]] = relationship(
        "ProjectMilestone",
        back_populates="project",
        cascade="all, delete-orphan",
        order_by="ProjectMilestone.sequence_number",
    )
    evidence_submissions: Mapped[list["ProjectEvidenceSubmission"]] = relationship(
        "ProjectEvidenceSubmission",
        back_populates="project",
        cascade="all, delete-orphan",
        order_by="ProjectEvidenceSubmission.submitted_at.desc()",
    )
    analyses: Mapped[list["ProjectAnalysis"]] = relationship(
        "ProjectAnalysis",
        back_populates="project",
        cascade="all, delete-orphan",
        order_by="ProjectAnalysis.analyzed_at.desc()",
    )


class ProjectMilestone(Base):
    """Structured milestone step within a student's project."""

    __tablename__ = "project_milestones"
    __table_args__ = (
        CheckConstraint("estimated_hours > 0", name="ck_project_milestones_hours_positive"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    student_project_id: Mapped[UUID] = mapped_column(
        ForeignKey("student_projects.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="pending", index=True
    )  # "pending", "in_progress", "completed", "skipped"
    target_skill_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("skills.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    estimated_hours: Mapped[float] = mapped_column(Float, nullable=False, default=3.0)
    completion_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    project: Mapped["StudentProject"] = relationship("StudentProject", back_populates="milestones")
    target_skill: Mapped["Skill | None"] = relationship("Skill")


class ProjectEvidenceSubmission(Base):
    """Student submission of project completion or milestone evidence."""

    __tablename__ = "project_evidence_submissions"
    __table_args__ = (
        UniqueConstraint(
            "student_project_id",
            "idempotency_key",
            name="uq_project_evidence_submissions_idem",
        ),
        Index(
            "uq_project_evidence_completion_active",
            "student_project_id",
            unique=True,
            postgresql_where=text(
                "submission_type = 'completion' AND verification_status IN ('verified', 'pending')"
            ),
            sqlite_where=text(
                "submission_type = 'completion' AND verification_status IN ('verified', 'pending')"
            ),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    student_project_id: Mapped[UUID] = mapped_column(
        ForeignKey("student_projects.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    submission_type: Mapped[str] = mapped_column(
        String(40), nullable=False, default="completion"
    )  # "completion", "milestone", "repository_snapshot"
    repository_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    demo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    artifacts: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")
    verification_status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="verified", index=True
    )  # "pending", "verified", "rejected"
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    reviewer_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    project: Mapped["StudentProject"] = relationship(
        "StudentProject", back_populates="evidence_submissions"
    )


def _default_evidence_idempotency_key(context) -> str:
    params = context.get_current_parameters()
    return compute_evidence_idempotency_key(
        user_id=params.get("user_id"),
        skill_id=params.get("skill_id"),
        evidence_source=params.get("evidence_source"),
        verification_status=params.get("verification_status"),
        evidence_reference=params.get("evidence_reference"),
    )


class SkillEvidenceRecord(Base):
    """Auditable Skill Passport ledger linking student skills to concrete evidence sources."""

    __tablename__ = "skill_evidence_records"
    __table_args__ = (
        CheckConstraint(
            "proficiency_level IS NULL OR (proficiency_level >= 1.0 AND proficiency_level <= 5.0)",
            name="ck_skill_evidence_prof_range",
        ),
        CheckConstraint(
            "confidence >= 0.0 AND confidence <= 1.0",
            name="ck_skill_evidence_confidence_range",
        ),
        UniqueConstraint(
            "user_id",
            "skill_id",
            "evidence_idempotency_key",
            name="uq_skill_evidence_user_skill_idem",
        ),
        UniqueConstraint(
            "promoted_to_record_id",
            name="uq_skill_evidence_promoted_record",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    skill_id: Mapped[UUID] = mapped_column(
        ForeignKey("skills.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    evidence_source: Mapped[str] = mapped_column(
        String(50), nullable=False, index=True
    )  # "self_reported", "assessment_verified", "project_verified", "github_candidate", "unverified"
    verification_status: Mapped[str] = mapped_column(
        String(30), nullable=False, index=True
    )  # "self_reported", "verified", "candidate", "unverified"
    proficiency_level: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)

    related_assessment_attempt_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("assessment_attempts.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    related_project_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("student_projects.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )

    evidence_reference: Mapped[str | None] = mapped_column(String(500), nullable=True)
    evidence_idempotency_key: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default=_default_evidence_idempotency_key,
    )
    # Original candidate evidence points at the separate verified evidence record
    # created when it was promoted. The original record keeps candidate metadata.
    promoted_to_record_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(
            "skill_evidence_records.id",
            ondelete="SET NULL",
            name="fk_skill_evidence_promoted_record",
        ),
        index=True,
        nullable=True,
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    skill: Mapped["Skill"] = relationship("Skill")


class GitHubConnection(Base):
    """Encrypted OAuth connection record for read-only GitHub repository analysis."""

    __tablename__ = "github_connections"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )
    github_user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    github_username: Mapped[str] = mapped_column(String(120), nullable=False)
    encrypted_access_token: Mapped[str] = mapped_column(Text, nullable=False)
    scopes: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")
    include_private_repos: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true", index=True
    )
    connected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ProjectAnalysis(Base):
    """Read-only repository analysis snapshot mapped to candidate CareerOS skills."""

    __tablename__ = "project_analyses"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    student_project_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("student_projects.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    repo_full_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    repo_url: Mapped[str] = mapped_column(String(500), nullable=False)
    is_private: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    analysis_status: Mapped[str] = mapped_column(String(30), nullable=False, default="completed")

    metadata_summary: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    languages: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    detected_technologies: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")
    directory_summary: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")
    has_tests: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    has_ci: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    has_docs: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    test_coverage_pct: Mapped[float | None] = mapped_column(Float, nullable=True)

    detected_skill_candidates: Mapped[list[dict]] = mapped_column(JSON, default=list, server_default="[]")
    untrusted_warnings: Mapped[list[str]] = mapped_column(JSON, default=list, server_default="[]")
    analyzed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    project: Mapped["StudentProject | None"] = relationship("StudentProject", back_populates="analyses")


class ProjectMentorLog(Base):
    """Audit trail of AI Project Mentor guidance with provider metadata."""

    __tablename__ = "project_mentor_logs"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    student_project_id: Mapped[UUID] = mapped_column(
        ForeignKey("student_projects.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    mentor_topic: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    response_payload: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    ai_metadata: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
