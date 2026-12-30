"""phase 3G-E3: enforce one active roadmap per user and career role

Revision ID: 20241220_0009
Revises: 20241219_0008
Create Date: 2026-12-20

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20241220_0009"
down_revision: Union[str, None] = "20241219_0008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

INDEX_NAME = "uq_roadmaps_one_active_per_role"
PREDICATE = "status = 'active'"


def upgrade() -> None:
    bind = op.get_bind()
    # Offline (--sql) mode has no live connection, so only create the index DDL.
    result = bind.execute(
        sa.text(
            """
            SELECT user_id, career_role_id, count(*) AS active_count
            FROM roadmaps
            WHERE status = 'active'
            GROUP BY user_id, career_role_id
            HAVING count(*) > 1
            """
        )
    ) if bind is not None else None
    duplicates = result.fetchall() if result is not None else []
    if duplicates:
        raise RuntimeError(
            f"Cannot create {INDEX_NAME}: {len(duplicates)} user/career-role pair(s) "
            "have more than one active roadmap. Resolve the duplicates first."
        )

    op.create_index(
        INDEX_NAME,
        "roadmaps",
        ["user_id", "career_role_id"],
        unique=True,
        postgresql_where=sa.text(PREDICATE),
        sqlite_where=sa.text(PREDICATE),
    )


def downgrade() -> None:
    op.drop_index(INDEX_NAME, table_name="roadmaps")
