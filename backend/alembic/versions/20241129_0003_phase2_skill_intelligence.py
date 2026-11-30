"""create phase 2 career, skill, assessment, and student_skill tables

Revision ID: 20241129_0003
Revises: 20241129_0002
Create Date: 2024-11-29

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20241129_0003"
down_revision: Union[str, None] = "20241129_0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "career_roles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("slug", sa.String(length=100), nullable=False),
        sa.Column("title", sa.String(length=150), nullable=False),
        sa.Column("category", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("responsibilities", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("recommended_beginner_knowledge", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("typical_tools", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("example_projects", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_career_roles_slug", "career_roles", ["slug"], unique=True)
    op.create_index("ix_career_roles_title", "career_roles", ["title"], unique=True)
    op.create_index("ix_career_roles_category", "career_roles", ["category"], unique=False)

    op.create_table(
        "skills",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("slug", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("category", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_skills_slug", "skills", ["slug"], unique=True)
    op.create_index("ix_skills_name", "skills", ["name"], unique=True)
    op.create_index("ix_skills_category", "skills", ["category"], unique=False)

    op.create_table(
        "role_skills",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("career_role_id", sa.Uuid(), nullable=False),
        sa.Column("skill_id", sa.Uuid(), nullable=False),
        sa.Column("required_proficiency", sa.Integer(), nullable=False),
        sa.Column("importance_weight", sa.Float(), nullable=False),
        sa.Column("importance_label", sa.String(length=30), nullable=False),
        sa.CheckConstraint("required_proficiency >= 1 AND required_proficiency <= 5", name="ck_role_skills_prof_range"),
        sa.CheckConstraint("importance_weight > 0 AND importance_weight <= 1.0", name="ck_role_skills_weight_range"),
        sa.ForeignKeyConstraint(["career_role_id"], ["career_roles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["skill_id"], ["skills.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("career_role_id", "skill_id", name="uq_role_skills_career_skill"),
    )
    op.create_index("ix_role_skills_career_role_id", "role_skills", ["career_role_id"], unique=False)
    op.create_index("ix_role_skills_skill_id", "role_skills", ["skill_id"], unique=False)

    op.create_table(
        "assessments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("career_role_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("estimated_minutes", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["career_role_id"], ["career_roles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("career_role_id"),
    )
    op.create_index("ix_assessments_career_role_id", "assessments", ["career_role_id"], unique=True)

    op.create_table(
        "assessment_questions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("assessment_id", sa.Uuid(), nullable=False),
        sa.Column("skill_id", sa.Uuid(), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("options", sa.JSON(), nullable=False),
        sa.Column("correct_option_index", sa.Integer(), nullable=False),
        sa.Column("difficulty", sa.Integer(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("order_index", sa.Integer(), nullable=False),
        sa.CheckConstraint("difficulty >= 1 AND difficulty <= 4", name="ck_assessment_questions_difficulty_range"),
        sa.CheckConstraint("correct_option_index >= 0 AND correct_option_index <= 3", name="ck_assessment_questions_opt_range"),
        sa.ForeignKeyConstraint(["assessment_id"], ["assessments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["skill_id"], ["skills.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_assessment_questions_assessment_id", "assessment_questions", ["assessment_id"], unique=False)
    op.create_index("ix_assessment_questions_skill_id", "assessment_questions", ["skill_id"], unique=False)

    op.create_table(
        "assessment_attempts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("assessment_id", sa.Uuid(), nullable=False),
        sa.Column("career_role_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("score_percentage", sa.Float(), nullable=True),
        sa.Column("correct_count", sa.Integer(), nullable=True),
        sa.Column("total_questions", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["assessment_id"], ["assessments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["career_role_id"], ["career_roles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_assessment_attempts_user_id", "assessment_attempts", ["user_id"], unique=False)
    op.create_index("ix_assessment_attempts_assessment_id", "assessment_attempts", ["assessment_id"], unique=False)
    op.create_index("ix_assessment_attempts_career_role_id", "assessment_attempts", ["career_role_id"], unique=False)

    op.create_table(
        "assessment_answers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("attempt_id", sa.Uuid(), nullable=False),
        sa.Column("question_id", sa.Uuid(), nullable=False),
        sa.Column("selected_option_index", sa.Integer(), nullable=False),
        sa.Column("is_correct", sa.Boolean(), nullable=False),
        sa.CheckConstraint("selected_option_index >= 0 AND selected_option_index <= 3", name="ck_assessment_answers_opt_range"),
        sa.ForeignKeyConstraint(["attempt_id"], ["assessment_attempts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["question_id"], ["assessment_questions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("attempt_id", "question_id", name="uq_assessment_answers_attempt_question"),
    )
    op.create_index("ix_assessment_answers_attempt_id", "assessment_answers", ["attempt_id"], unique=False)
    op.create_index("ix_assessment_answers_question_id", "assessment_answers", ["question_id"], unique=False)

    op.create_table(
        "student_skills",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("skill_id", sa.Uuid(), nullable=False),
        sa.Column("proficiency_level", sa.Float(), nullable=True),
        sa.Column("evidence_source", sa.String(length=50), nullable=False),
        sa.Column("is_verified", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("assessment_score_pct", sa.Float(), nullable=True),
        sa.Column("last_assessed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "proficiency_level IS NULL OR (proficiency_level >= 1.0 AND proficiency_level <= 5.0)",
            name="ck_student_skills_prof_range",
        ),
        sa.ForeignKeyConstraint(["skill_id"], ["skills.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "skill_id", name="uq_student_skills_user_skill"),
    )
    op.create_index("ix_student_skills_user_id", "student_skills", ["user_id"], unique=False)
    op.create_index("ix_student_skills_skill_id", "student_skills", ["skill_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_student_skills_skill_id", table_name="student_skills")
    op.drop_index("ix_student_skills_user_id", table_name="student_skills")
    op.drop_table("student_skills")

    op.drop_index("ix_assessment_answers_question_id", table_name="assessment_answers")
    op.drop_index("ix_assessment_answers_attempt_id", table_name="assessment_answers")
    op.drop_table("assessment_answers")

    op.drop_index("ix_assessment_attempts_career_role_id", table_name="assessment_attempts")
    op.drop_index("ix_assessment_attempts_assessment_id", table_name="assessment_attempts")
    op.drop_index("ix_assessment_attempts_user_id", table_name="assessment_attempts")
    op.drop_table("assessment_attempts")

    op.drop_index("ix_assessment_questions_skill_id", table_name="assessment_questions")
    op.drop_index("ix_assessment_questions_assessment_id", table_name="assessment_questions")
    op.drop_table("assessment_questions")

    op.drop_index("ix_assessments_career_role_id", table_name="assessments")
    op.drop_table("assessments")

    op.drop_index("ix_role_skills_skill_id", table_name="role_skills")
    op.drop_index("ix_role_skills_career_role_id", table_name="role_skills")
    op.drop_table("role_skills")

    op.drop_index("ix_skills_category", table_name="skills")
    op.drop_index("ix_skills_name", table_name="skills")
    op.drop_index("ix_skills_slug", table_name="skills")
    op.drop_table("skills")

    op.drop_index("ix_career_roles_category", table_name="career_roles")
    op.drop_index("ix_career_roles_title", table_name="career_roles")
    op.drop_index("ix_career_roles_slug", table_name="career_roles")
    op.drop_table("career_roles")
