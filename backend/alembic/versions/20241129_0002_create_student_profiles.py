"""create student_profiles and add is_verified to users

Revision ID: 20241129_0002
Revises: 20241129_0001
Create Date: 2024-11-29

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20241129_0002"
down_revision: Union[str, None] = "20241129_0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Add is_verified to users
    op.add_column(
        "users",
        sa.Column("is_verified", sa.Boolean(), server_default="false", nullable=False),
    )

    # 2. Create student_profiles table
    op.create_table(
        "student_profiles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("full_name", sa.String(length=255), nullable=True),
        sa.Column("education_level", sa.String(length=100), nullable=True),
        sa.Column("degree", sa.String(length=150), nullable=True),
        sa.Column("specialization", sa.String(length=150), nullable=True),
        sa.Column("institution", sa.String(length=255), nullable=True),
        sa.Column("graduation_year", sa.Integer(), nullable=True),
        sa.Column("current_year_of_study", sa.Integer(), nullable=True),
        sa.Column("interests", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("self_reported_skills", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("preferred_career", sa.String(length=150), nullable=True),
        sa.Column("weekly_learning_hours", sa.Integer(), nullable=True),
        sa.Column("target_timeline", sa.String(length=100), nullable=True),
        sa.Column("onboarding_completed", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id"),
    )
    op.create_index(op.f("ix_student_profiles_user_id"), "student_profiles", ["user_id"], unique=True)


def downgrade() -> None:
    op.drop_index(op.f("ix_student_profiles_user_id"), table_name="student_profiles")
    op.drop_table("student_profiles")
    op.drop_column("users", "is_verified")
