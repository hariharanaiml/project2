"""phases 5-7: roadmap adaptation idempotency, readiness simulator, mock interviews, and career portfolios

Revision ID: 20241216_0007
Revises: 20241206_0006
Create Date: 2026-12-16

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20241216_0007"
down_revision: Union[str, None] = "20241206_0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Phase 5A: idempotency key on roadmap adaptation logs
    with op.batch_alter_table("roadmap_adaptation_logs") as batch_op:
        batch_op.add_column(sa.Column("idempotency_key", sa.String(length=128), nullable=True))
        batch_op.create_index("ix_roadmap_adaptation_logs_idempotency_key", ["idempotency_key"], unique=False)
        batch_op.create_unique_constraint("uq_roadmap_adapt_idem", ["roadmap_id", "idempotency_key"])

    # Phase 5B: saved simulation scenarios
    op.create_table(
        "simulation_scenarios",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("career_role_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("assumptions", sa.JSON(), server_default="{}", nullable=False),
        sa.Column("baseline_readiness_pct", sa.Float(), nullable=False),
        sa.Column("projected_readiness_pct", sa.Float(), nullable=False),
        sa.Column("result_payload", sa.JSON(), server_default="{}", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["career_role_id"], ["career_roles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_simulation_scenarios_user_id", "simulation_scenarios", ["user_id"], unique=False)
    op.create_index("ix_simulation_scenarios_career_role_id", "simulation_scenarios", ["career_role_id"], unique=False)

    # Phase 6: Adaptive Mock Interview Engine
    op.create_table(
        "mock_interview_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("career_role_id", sa.Uuid(), nullable=False),
        sa.Column("student_project_id", sa.Uuid(), nullable=True),
        sa.Column("difficulty", sa.String(length=30), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("question_count", sa.Integer(), nullable=False),
        sa.Column("overall_score", sa.Float(), nullable=True),
        sa.Column("rubric_summary", sa.JSON(), server_default="{}", nullable=False),
        sa.Column("ai_feedback", sa.JSON(), server_default="{}", nullable=False),
        sa.Column("ai_metadata", sa.JSON(), server_default="{}", nullable=False),
        sa.Column("recommended_skill_slugs", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint("question_count >= 1 AND question_count <= 20", name="ck_mock_sessions_qcount"),
        sa.ForeignKeyConstraint(["career_role_id"], ["career_roles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["student_project_id"], ["student_projects.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "idempotency_key", name="uq_mock_interview_user_idem"),
    )
    op.create_index("ix_mock_interview_sessions_user_id", "mock_interview_sessions", ["user_id"], unique=False)
    op.create_index("ix_mock_interview_sessions_career_role_id", "mock_interview_sessions", ["career_role_id"], unique=False)
    op.create_index("ix_mock_interview_sessions_student_project_id", "mock_interview_sessions", ["student_project_id"], unique=False)
    op.create_index("ix_mock_interview_sessions_status", "mock_interview_sessions", ["status"], unique=False)
    op.create_index("ix_mock_interview_sessions_idempotency_key", "mock_interview_sessions", ["idempotency_key"], unique=False)

    op.create_table(
        "mock_interview_questions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("question_type", sa.String(length=40), nullable=False),
        sa.Column("target_skill_id", sa.Uuid(), nullable=True),
        sa.Column("difficulty", sa.Integer(), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("expected_key_points", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("max_score", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint("difficulty >= 1 AND difficulty <= 5", name="ck_mock_questions_difficulty"),
        sa.CheckConstraint("max_score > 0", name="ck_mock_questions_max_score"),
        sa.ForeignKeyConstraint(["session_id"], ["mock_interview_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["target_skill_id"], ["skills.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_mock_interview_questions_session_id", "mock_interview_questions", ["session_id"], unique=False)
    op.create_index("ix_mock_interview_questions_target_skill_id", "mock_interview_questions", ["target_skill_id"], unique=False)

    op.create_table(
        "mock_interview_answers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("question_id", sa.Uuid(), nullable=False),
        sa.Column("answer_text", sa.Text(), nullable=False),
        sa.Column("rubric_scores", sa.JSON(), server_default="{}", nullable=False),
        sa.Column("question_score", sa.Float(), nullable=False),
        sa.Column("feedback", sa.Text(), nullable=False),
        sa.Column("improvement_suggestions", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("question_score >= 0.0 AND question_score <= 5.0", name="ck_mock_answers_score"),
        sa.ForeignKeyConstraint(["question_id"], ["mock_interview_questions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["session_id"], ["mock_interview_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("session_id", "question_id", name="uq_mock_answers_session_question"),
    )
    op.create_index("ix_mock_interview_answers_session_id", "mock_interview_answers", ["session_id"], unique=False)
    op.create_index("ix_mock_interview_answers_question_id", "mock_interview_answers", ["question_id"], unique=False)

    # Phase 7: Career Evidence Portfolio
    op.create_table(
        "career_portfolios",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("headline", sa.String(length=200), nullable=False),
        sa.Column("bio", sa.Text(), nullable=True),
        sa.Column("target_career_id", sa.Uuid(), nullable=True),
        sa.Column("is_public", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("visibility_settings", sa.JSON(), server_default="{}", nullable=False),
        sa.Column("cached_snapshot", sa.JSON(), server_default="{}", nullable=False),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["target_career_id"], ["career_roles.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id"),
    )
    op.create_index("ix_career_portfolios_user_id", "career_portfolios", ["user_id"], unique=True)
    op.create_index("ix_career_portfolios_target_career_id", "career_portfolios", ["target_career_id"], unique=False)
    op.create_index("ix_career_portfolios_is_public", "career_portfolios", ["is_public"], unique=False)

    op.create_table(
        "portfolio_share_links",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("portfolio_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("label", sa.String(length=120), nullable=False),
        sa.Column("token_hash", sa.String(length=128), nullable=False),
        sa.Column("token_preview", sa.String(length=24), nullable=False),
        sa.Column("is_revoked", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_accessed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("access_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["portfolio_id"], ["career_portfolios.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index("ix_portfolio_share_links_portfolio_id", "portfolio_share_links", ["portfolio_id"], unique=False)
    op.create_index("ix_portfolio_share_links_user_id", "portfolio_share_links", ["user_id"], unique=False)
    op.create_index("ix_portfolio_share_links_token_hash", "portfolio_share_links", ["token_hash"], unique=True)
    op.create_index("ix_portfolio_share_links_is_revoked", "portfolio_share_links", ["is_revoked"], unique=False)


def downgrade() -> None:
    op.drop_table("portfolio_share_links")
    op.drop_table("career_portfolios")
    op.drop_table("mock_interview_answers")
    op.drop_table("mock_interview_questions")
    op.drop_table("mock_interview_sessions")
    op.drop_table("simulation_scenarios")
    with op.batch_alter_table("roadmap_adaptation_logs") as batch_op:
        batch_op.drop_constraint("uq_roadmap_adapt_idem", type_="unique")
        batch_op.drop_index("ix_roadmap_adaptation_logs_idempotency_key")
        batch_op.drop_column("idempotency_key")
