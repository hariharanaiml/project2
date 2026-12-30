"""phase 3F: prevent duplicate active completion evidence per project

Revision ID: 20241219_0008
Revises: 20241216_0007
Create Date: 2026-12-19

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20241219_0008"
down_revision: Union[str, None] = "20241216_0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

INDEX_NAME = "uq_project_evidence_completion_active"
PREDICATE = "submission_type = 'completion' AND verification_status IN ('verified', 'pending')"


def upgrade() -> None:
    op.create_index(
        INDEX_NAME,
        "project_evidence_submissions",
        ["student_project_id"],
        unique=True,
        postgresql_where=sa.text(PREDICATE),
        sqlite_where=sa.text(PREDICATE),
    )


def downgrade() -> None:
    op.drop_index(INDEX_NAME, table_name="project_evidence_submissions")
