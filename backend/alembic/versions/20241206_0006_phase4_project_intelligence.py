"""phase 4: project intelligence engine, skill passport ledger, github connections, and ai mentor logs

Revision ID: 20241206_0006
Revises: 20241130_0005
Create Date: 2026-12-06

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20241206_0006"
down_revision: Union[str, None] = "20241130_0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "project_templates",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("career_role_id", sa.Uuid(), nullable=False),
        sa.Column("slug", sa.String(length=120), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("difficulty", sa.Integer(), nullable=False),
        sa.Column("estimated_hours", sa.Float(), nullable=False),
        sa.Column("suggested_tech_stack", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("required_skill_slugs", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("developed_skill_slugs", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("learning_outcomes", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("default_milestones", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("difficulty >= 1 AND difficulty <= 5", name="ck_project_templates_difficulty_range"),
        sa.CheckConstraint("estimated_hours > 0", name="ck_project_templates_hours_positive"),
        sa.ForeignKeyConstraint(["career_role_id"], ["career_roles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("slug"),
    )
    op.create_index("ix_project_templates_career_role_id", "project_templates", ["career_role_id"], unique=False)
    op.create_index("ix_project_templates_slug", "project_templates", ["slug"], unique=True)

    op.create_table(
        "student_projects",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("career_role_id", sa.Uuid(), nullable=False),
        sa.Column("project_template_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("difficulty", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("progress_pct", sa.Float(), server_default="0", nullable=False),
        sa.Column("estimated_hours", sa.Float(), nullable=False),
        sa.Column("tech_stack", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("target_skill_slugs", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("learning_outcomes", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("repository_url", sa.String(length=500), nullable=True),
        sa.Column("demo_url", sa.String(length=500), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("difficulty >= 1 AND difficulty <= 5", name="ck_student_projects_difficulty_range"),
        sa.CheckConstraint("estimated_hours > 0", name="ck_student_projects_hours_positive"),
        sa.CheckConstraint("progress_pct >= 0.0 AND progress_pct <= 100.0", name="ck_student_projects_progress_range"),
        sa.ForeignKeyConstraint(["career_role_id"], ["career_roles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_template_id"], ["project_templates.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "idempotency_key", name="uq_student_projects_user_idempotency"),
    )
    op.create_index("ix_student_projects_user_id", "student_projects", ["user_id"], unique=False)
    op.create_index("ix_student_projects_career_role_id", "student_projects", ["career_role_id"], unique=False)
    op.create_index("ix_student_projects_project_template_id", "student_projects", ["project_template_id"], unique=False)
    op.create_index("ix_student_projects_status", "student_projects", ["status"], unique=False)
    op.create_index("ix_student_projects_idempotency_key", "student_projects", ["idempotency_key"], unique=False)

    op.create_table(
        "project_milestones",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("student_project_id", sa.Uuid(), nullable=False),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("target_skill_id", sa.Uuid(), nullable=True),
        sa.Column("estimated_hours", sa.Float(), nullable=False),
        sa.Column("completion_notes", sa.Text(), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("estimated_hours > 0", name="ck_project_milestones_hours_positive"),
        sa.ForeignKeyConstraint(["student_project_id"], ["student_projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["target_skill_id"], ["skills.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_project_milestones_student_project_id", "project_milestones", ["student_project_id"], unique=False)
    op.create_index("ix_project_milestones_status", "project_milestones", ["status"], unique=False)
    op.create_index("ix_project_milestones_target_skill_id", "project_milestones", ["target_skill_id"], unique=False)

    op.create_table(
        "project_evidence_submissions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("student_project_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("submission_type", sa.String(length=40), nullable=False),
        sa.Column("repository_url", sa.String(length=500), nullable=True),
        sa.Column("demo_url", sa.String(length=500), nullable=True),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("artifacts", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("verification_status", sa.String(length=30), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("reviewer_notes", sa.Text(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["student_project_id"], ["student_projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("student_project_id", "idempotency_key", name="uq_project_evidence_submissions_idem"),
    )
    op.create_index(
        "ix_project_evidence_submissions_student_project_id",
        "project_evidence_submissions",
        ["student_project_id"],
        unique=False,
    )
    op.create_index("ix_project_evidence_submissions_user_id", "project_evidence_submissions", ["user_id"], unique=False)
    op.create_index(
        "ix_project_evidence_submissions_verification_status",
        "project_evidence_submissions",
        ["verification_status"],
        unique=False,
    )
    op.create_index(
        "ix_project_evidence_submissions_idempotency_key",
        "project_evidence_submissions",
        ["idempotency_key"],
        unique=False,
    )

    op.create_table(
        "skill_evidence_records",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("skill_id", sa.Uuid(), nullable=False),
        sa.Column("evidence_source", sa.String(length=50), nullable=False),
        sa.Column("verification_status", sa.String(length=30), nullable=False),
        sa.Column("proficiency_level", sa.Float(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("related_assessment_attempt_id", sa.Uuid(), nullable=True),
        sa.Column("related_project_id", sa.Uuid(), nullable=True),
        sa.Column("evidence_reference", sa.String(length=500), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "proficiency_level IS NULL OR (proficiency_level >= 1.0 AND proficiency_level <= 5.0)",
            name="ck_skill_evidence_prof_range",
        ),
        sa.CheckConstraint("confidence >= 0.0 AND confidence <= 1.0", name="ck_skill_evidence_confidence_range"),
        sa.ForeignKeyConstraint(["related_assessment_attempt_id"], ["assessment_attempts.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["related_project_id"], ["student_projects.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["skill_id"], ["skills.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_skill_evidence_records_user_id", "skill_evidence_records", ["user_id"], unique=False)
    op.create_index("ix_skill_evidence_records_skill_id", "skill_evidence_records", ["skill_id"], unique=False)
    op.create_index("ix_skill_evidence_records_evidence_source", "skill_evidence_records", ["evidence_source"], unique=False)
    op.create_index(
        "ix_skill_evidence_records_verification_status", "skill_evidence_records", ["verification_status"], unique=False
    )
    op.create_index(
        "ix_skill_evidence_records_related_assessment_attempt_id",
        "skill_evidence_records",
        ["related_assessment_attempt_id"],
        unique=False,
    )
    op.create_index(
        "ix_skill_evidence_records_related_project_id", "skill_evidence_records", ["related_project_id"], unique=False
    )

    op.create_table(
        "github_connections",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("github_user_id", sa.String(length=64), nullable=False),
        sa.Column("github_username", sa.String(length=120), nullable=False),
        sa.Column("encrypted_access_token", sa.Text(), nullable=False),
        sa.Column("scopes", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("include_private_repos", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("connected_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id"),
    )
    op.create_index("ix_github_connections_user_id", "github_connections", ["user_id"], unique=True)
    op.create_index("ix_github_connections_is_active", "github_connections", ["is_active"], unique=False)

    op.create_table(
        "project_analyses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("student_project_id", sa.Uuid(), nullable=True),
        sa.Column("repo_full_name", sa.String(length=255), nullable=False),
        sa.Column("repo_url", sa.String(length=500), nullable=False),
        sa.Column("is_private", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("analysis_status", sa.String(length=30), nullable=False),
        sa.Column("metadata_summary", sa.JSON(), server_default="{}", nullable=False),
        sa.Column("languages", sa.JSON(), server_default="{}", nullable=False),
        sa.Column("detected_technologies", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("directory_summary", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("has_tests", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("has_ci", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("has_docs", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("test_coverage_pct", sa.Float(), nullable=True),
        sa.Column("detected_skill_candidates", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("untrusted_warnings", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("analyzed_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["student_project_id"], ["student_projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_project_analyses_user_id", "project_analyses", ["user_id"], unique=False)
    op.create_index("ix_project_analyses_student_project_id", "project_analyses", ["student_project_id"], unique=False)
    op.create_index("ix_project_analyses_repo_full_name", "project_analyses", ["repo_full_name"], unique=False)

    op.create_table(
        "project_mentor_logs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("student_project_id", sa.Uuid(), nullable=False),
        sa.Column("mentor_topic", sa.String(length=60), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("response_payload", sa.JSON(), server_default="{}", nullable=False),
        sa.Column("ai_metadata", sa.JSON(), server_default="{}", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["student_project_id"], ["student_projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_project_mentor_logs_user_id", "project_mentor_logs", ["user_id"], unique=False)
    op.create_index("ix_project_mentor_logs_student_project_id", "project_mentor_logs", ["student_project_id"], unique=False)
    op.create_index("ix_project_mentor_logs_mentor_topic", "project_mentor_logs", ["mentor_topic"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_project_mentor_logs_mentor_topic", table_name="project_mentor_logs")
    op.drop_index("ix_project_mentor_logs_student_project_id", table_name="project_mentor_logs")
    op.drop_index("ix_project_mentor_logs_user_id", table_name="project_mentor_logs")
    op.drop_table("project_mentor_logs")

    op.drop_index("ix_project_analyses_repo_full_name", table_name="project_analyses")
    op.drop_index("ix_project_analyses_student_project_id", table_name="project_analyses")
    op.drop_index("ix_project_analyses_user_id", table_name="project_analyses")
    op.drop_table("project_analyses")

    op.drop_index("ix_github_connections_is_active", table_name="github_connections")
    op.drop_index("ix_github_connections_user_id", table_name="github_connections")
    op.drop_table("github_connections")

    op.drop_index("ix_skill_evidence_records_related_project_id", table_name="skill_evidence_records")
    op.drop_index("ix_skill_evidence_records_related_assessment_attempt_id", table_name="skill_evidence_records")
    op.drop_index("ix_skill_evidence_records_verification_status", table_name="skill_evidence_records")
    op.drop_index("ix_skill_evidence_records_evidence_source", table_name="skill_evidence_records")
    op.drop_index("ix_skill_evidence_records_skill_id", table_name="skill_evidence_records")
    op.drop_index("ix_skill_evidence_records_user_id", table_name="skill_evidence_records")
    op.drop_table("skill_evidence_records")

    op.drop_index("ix_project_evidence_submissions_idempotency_key", table_name="project_evidence_submissions")
    op.drop_index("ix_project_evidence_submissions_verification_status", table_name="project_evidence_submissions")
    op.drop_index("ix_project_evidence_submissions_user_id", table_name="project_evidence_submissions")
    op.drop_index("ix_project_evidence_submissions_student_project_id", table_name="project_evidence_submissions")
    op.drop_table("project_evidence_submissions")

    op.drop_index("ix_project_milestones_target_skill_id", table_name="project_milestones")
    op.drop_index("ix_project_milestones_status", table_name="project_milestones")
    op.drop_index("ix_project_milestones_student_project_id", table_name="project_milestones")
    op.drop_table("project_milestones")

    op.drop_index("ix_student_projects_idempotency_key", table_name="student_projects")
    op.drop_index("ix_student_projects_status", table_name="student_projects")
    op.drop_index("ix_student_projects_project_template_id", table_name="student_projects")
    op.drop_index("ix_student_projects_career_role_id", table_name="student_projects")
    op.drop_index("ix_student_projects_user_id", table_name="student_projects")
    op.drop_table("student_projects")

    op.drop_index("ix_project_templates_slug", table_name="project_templates")
    op.drop_index("ix_project_templates_career_role_id", table_name="project_templates")
    op.drop_table("project_templates")
