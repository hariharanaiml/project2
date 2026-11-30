"""create roadmaps, roadmap_phases, roadmap_items, roadmap_resources, and roadmap_adaptation_logs

Revision ID: 20241130_0004
Revises: 20241129_0003
Create Date: 2024-11-30

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20241130_0004"
down_revision: Union[str, None] = "20241129_0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. roadmaps
    op.create_table(
        "roadmaps",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("career_role_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("duration_weeks", sa.Integer(), nullable=False, server_default="12"),
        sa.Column("weekly_learning_hours", sa.Integer(), nullable=False, server_default="10"),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="active"),
        sa.Column("generation_method", sa.String(length=50), nullable=False, server_default="deterministic+ai"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("duration_weeks >= 1 AND duration_weeks <= 52", name="ck_roadmaps_duration_range"),
        sa.CheckConstraint("weekly_learning_hours >= 1 AND weekly_learning_hours <= 80", name="ck_roadmaps_hours_range"),
        sa.ForeignKeyConstraint(["career_role_id"], ["career_roles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_roadmaps_user_id", "roadmaps", ["user_id"], unique=False)
    op.create_index("ix_roadmaps_career_role_id", "roadmaps", ["career_role_id"], unique=False)
    op.create_index("ix_roadmaps_status", "roadmaps", ["status"], unique=False)

    # 2. roadmap_phases
    op.create_table(
        "roadmap_phases",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("roadmap_id", sa.Uuid(), nullable=False),
        sa.Column("phase_title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("sequence_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("start_week", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("end_week", sa.Integer(), nullable=False, server_default="4"),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="pending"),
        sa.ForeignKeyConstraint(["roadmap_id"], ["roadmaps.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_roadmap_phases_roadmap_id", "roadmap_phases", ["roadmap_id"], unique=False)

    # 3. roadmap_items
    op.create_table(
        "roadmap_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("roadmap_phase_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("related_skill_id", sa.Uuid(), nullable=True),
        sa.Column("learning_objective", sa.Text(), nullable=False),
        sa.Column("task_type", sa.String(length=50), nullable=False, server_default="concept"),
        sa.Column("estimated_hours", sa.Float(), nullable=False, server_default="3.0"),
        sa.Column("difficulty", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("sequence_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("due_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="pending"),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("skipped_reason", sa.String(length=255), nullable=True),
        sa.CheckConstraint("difficulty >= 1 AND difficulty <= 5", name="ck_roadmap_items_difficulty_range"),
        sa.CheckConstraint("estimated_hours > 0", name="ck_roadmap_items_hours_positive"),
        sa.ForeignKeyConstraint(["related_skill_id"], ["skills.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["roadmap_phase_id"], ["roadmap_phases.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_roadmap_items_roadmap_phase_id", "roadmap_items", ["roadmap_phase_id"], unique=False)
    op.create_index("ix_roadmap_items_related_skill_id", "roadmap_items", ["related_skill_id"], unique=False)
    op.create_index("ix_roadmap_items_status", "roadmap_items", ["status"], unique=False)

    # 4. roadmap_resources
    op.create_table(
        "roadmap_resources",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("roadmap_item_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("resource_type", sa.String(length=50), nullable=False, server_default="documentation"),
        sa.Column("url", sa.String(length=500), nullable=True),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("is_verified", sa.Boolean(), nullable=False, server_default="false"),
        sa.ForeignKeyConstraint(["roadmap_item_id"], ["roadmap_items.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_roadmap_resources_roadmap_item_id", "roadmap_resources", ["roadmap_item_id"], unique=False)

    # 5. roadmap_adaptation_logs
    op.create_table(
        "roadmap_adaptation_logs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("roadmap_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.String(length=255), nullable=False),
        sa.Column("trigger_type", sa.String(length=50), nullable=False, server_default="assessment_result"),
        sa.Column("changes_summary", sa.Text(), nullable=False),
        sa.Column("affected_skills", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["roadmap_id"], ["roadmaps.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_roadmap_adaptation_logs_roadmap_id", "roadmap_adaptation_logs", ["roadmap_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_roadmap_adaptation_logs_roadmap_id", table_name="roadmap_adaptation_logs")
    op.drop_table("roadmap_adaptation_logs")

    op.drop_index("ix_roadmap_resources_roadmap_item_id", table_name="roadmap_resources")
    op.drop_table("roadmap_resources")

    op.drop_index("ix_roadmap_items_status", table_name="roadmap_items")
    op.drop_index("ix_roadmap_items_related_skill_id", table_name="roadmap_items")
    op.drop_index("ix_roadmap_items_roadmap_phase_id", table_name="roadmap_items")
    op.drop_table("roadmap_items")

    op.drop_index("ix_roadmap_phases_roadmap_id", table_name="roadmap_phases")
    op.drop_table("roadmap_phases")

    op.drop_index("ix_roadmaps_status", table_name="roadmaps")
    op.drop_index("ix_roadmaps_career_role_id", table_name="roadmaps")
    op.drop_index("ix_roadmaps_user_id", table_name="roadmaps")
    op.drop_table("roadmaps")
