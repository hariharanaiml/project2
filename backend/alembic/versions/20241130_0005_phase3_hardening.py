"""phase 3 hardening: add revisions, events, generation_version, idempotency_key, verification_status

Revision ID: 20241130_0005
Revises: 20241130_0004
Create Date: 2024-11-30

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20241130_0005"
down_revision: Union[str, None] = "20241130_0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("roadmaps", sa.Column("generation_version", sa.Integer(), server_default="1", nullable=False))
    op.add_column("roadmaps", sa.Column("idempotency_key", sa.String(length=128), nullable=True))
    op.add_column("roadmaps", sa.Column("ai_metadata", sa.JSON(), nullable=True))
    op.create_index("ix_roadmaps_idempotency_key", "roadmaps", ["idempotency_key"], unique=False)
    op.create_unique_constraint("uq_roadmaps_user_idempotency", "roadmaps", ["user_id", "idempotency_key"])

    op.add_column(
        "roadmap_resources",
        sa.Column("verification_status", sa.String(length=30), server_default="unverified", nullable=False),
    )

    op.create_table(
        "roadmap_revisions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("roadmap_id", sa.Uuid(), nullable=False),
        sa.Column("revision_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("change_reason", sa.String(length=255), nullable=False),
        sa.Column("previous_snapshot", sa.JSON(), server_default="{}", nullable=False),
        sa.Column("updated_snapshot", sa.JSON(), server_default="{}", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["roadmap_id"], ["roadmaps.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_roadmap_revisions_roadmap_id", "roadmap_revisions", ["roadmap_id"], unique=False)

    op.create_table(
        "roadmap_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("roadmap_id", sa.Uuid(), nullable=False),
        sa.Column("roadmap_item_id", sa.Uuid(), nullable=True),
        sa.Column("event_type", sa.String(length=60), nullable=False),
        sa.Column("event_metadata", sa.JSON(), server_default="{}", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["roadmap_id"], ["roadmaps.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["roadmap_item_id"], ["roadmap_items.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_roadmap_events_roadmap_id", "roadmap_events", ["roadmap_id"], unique=False)
    op.create_index("ix_roadmap_events_roadmap_item_id", "roadmap_events", ["roadmap_item_id"], unique=False)
    op.create_index("ix_roadmap_events_event_type", "roadmap_events", ["event_type"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_roadmap_events_event_type", table_name="roadmap_events")
    op.drop_index("ix_roadmap_events_roadmap_item_id", table_name="roadmap_events")
    op.drop_index("ix_roadmap_events_roadmap_id", table_name="roadmap_events")
    op.drop_table("roadmap_events")

    op.drop_index("ix_roadmap_revisions_roadmap_id", table_name="roadmap_revisions")
    op.drop_table("roadmap_revisions")

    op.drop_column("roadmap_resources", "verification_status")

    op.drop_constraint("uq_roadmaps_user_idempotency", "roadmaps", type_="unique")
    op.drop_index("ix_roadmaps_idempotency_key", table_name="roadmaps")
    op.drop_column("roadmaps", "ai_metadata")
    op.drop_column("roadmaps", "idempotency_key")
    op.drop_column("roadmaps", "generation_version")
