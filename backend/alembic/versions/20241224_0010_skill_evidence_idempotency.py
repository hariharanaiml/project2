"""phase 3G-L: enforce Skill Passport evidence idempotency and promotion linkage

Revision ID: 20241224_0010
Revises: 20241220_0009
Create Date: 2026-12-24

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import context, op

from app.core.evidence_identity import (
    compute_evidence_idempotency_key,
    normalize_evidence_reference,
)

revision: str = "20241224_0010"
down_revision: Union[str, None] = "20241220_0009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

IDEMPOTENCY_CONSTRAINT = "uq_skill_evidence_user_skill_idem"
PROMOTED_CONSTRAINT = "uq_skill_evidence_promoted_record"
PROMOTED_FK = "fk_skill_evidence_promoted_record"
PROMOTED_INDEX = "ix_skill_evidence_records_promoted_to_record_id"
TABLE = "skill_evidence_records"


def _existing_schema(
    bind,
) -> tuple[set[str], dict[str, bool], set[str], set[str], set[str]]:
    if context.is_offline_mode():
        return set(), {}, set(), set(), set()
    inspector = sa.inspect(bind)
    columns: set[str] = set()
    nullable: dict[str, bool] = {}
    for column in inspector.get_columns(TABLE):
        columns.add(column["name"])
        nullable[column["name"]] = bool(column.get("nullable", True))
    unique_constraints = {
        c["name"] for c in inspector.get_unique_constraints(TABLE) if c.get("name")
    }
    indexes = {i["name"] for i in inspector.get_indexes(TABLE) if i.get("name")}
    foreign_keys = {f["name"] for f in inspector.get_foreign_keys(TABLE) if f.get("name")}
    return columns, nullable, unique_constraints, indexes, foreign_keys


def upgrade() -> None:
    bind = op.get_bind()
    offline = context.is_offline_mode()
    columns, nullable, unique_constraints, indexes, foreign_keys = _existing_schema(bind)

    need_key = "evidence_idempotency_key" not in columns
    need_promoted = "promoted_to_record_id" not in columns
    need_ref_nullable = offline or nullable.get("evidence_reference") is False
    need_fk = PROMOTED_FK not in foreign_keys and (
        offline or need_promoted or "promoted_to_record_id" in columns
    )

    # Validate and plan the backfill before any schema change, so overlong
    # references or duplicate canonical groups fail safely with no data loss.
    updates: list[dict[str, object]] = []
    if need_key:
        if offline:
            rows: list[dict[str, object]] = []
        else:
            rows = [
                dict(row)
                for row in bind.execute(
                    sa.text(
                        "SELECT id, user_id, skill_id, evidence_source, verification_status, "
                        "evidence_reference FROM skill_evidence_records"
                    )
                ).mappings()
            ]
        groups: dict[tuple[str, str, str], list[str]] = {}
        for row in rows:
            try:
                normalize_evidence_reference(row["evidence_reference"])
                key = compute_evidence_idempotency_key(
                    user_id=row["user_id"],
                    skill_id=row["skill_id"],
                    evidence_source=row["evidence_source"],
                    verification_status=row["verification_status"],
                    evidence_reference=row["evidence_reference"],
                )
            except ValueError as exc:
                raise RuntimeError(
                    "Cannot create "
                    f"{IDEMPOTENCY_CONSTRAINT}: record id={row['id']} has an invalid "
                    f"evidence_reference ({exc}). No records were modified."
                ) from exc
            record_id = str(row["id"])
            group_key = (str(row["user_id"]), str(row["skill_id"]), key)
            groups.setdefault(group_key, []).append(record_id)
            updates.append({"id": row["id"], "key": key})

        duplicates = {key: ids for key, ids in groups.items() if len(ids) > 1}
        if duplicates:
            details = "; ".join(
                f"user_id={key[0]} skill_id={key[1]} key={key[2][:12]} record_ids={ids}"
                for key, ids in sorted(duplicates.items())
            )
            raise RuntimeError(
                f"Cannot create {IDEMPOTENCY_CONSTRAINT}: {len(duplicates)} duplicate "
                f"skill evidence group(s) detected: {details}. Reconcile the records first; "
                "no records were modified."
            )

    if need_key or need_promoted:
        with op.batch_alter_table(TABLE) as batch_op:
            if need_key:
                batch_op.add_column(
                    sa.Column("evidence_idempotency_key", sa.String(length=64), nullable=True)
                )
            if need_promoted:
                batch_op.add_column(
                    sa.Column("promoted_to_record_id", sa.Uuid(), nullable=True)
                )
                if PROMOTED_INDEX not in indexes:
                    batch_op.create_index(
                        PROMOTED_INDEX, ["promoted_to_record_id"], unique=False
                    )

    for update in updates:
        bind.execute(
            sa.text(
                "UPDATE skill_evidence_records "
                "SET evidence_idempotency_key = :key "
                "WHERE id = :id"
            ),
            update,
        )

    need_key_not_null = need_key
    need_idempotency_constraint = IDEMPOTENCY_CONSTRAINT not in unique_constraints
    need_promoted_constraint = PROMOTED_CONSTRAINT not in unique_constraints
    if (
        need_key_not_null
        or need_idempotency_constraint
        or need_promoted_constraint
        or need_ref_nullable
        or need_fk
    ):
        with op.batch_alter_table(TABLE) as batch_op:
            if need_ref_nullable:
                batch_op.alter_column(
                    "evidence_reference",
                    existing_type=sa.String(length=500),
                    nullable=True,
                )
            if need_key_not_null:
                batch_op.alter_column(
                    "evidence_idempotency_key",
                    existing_type=sa.String(length=64),
                    nullable=False,
                )
            if need_fk:
                batch_op.create_foreign_key(
                    PROMOTED_FK,
                    TABLE,
                    ["promoted_to_record_id"],
                    ["id"],
                    ondelete="SET NULL",
                )
            if need_idempotency_constraint:
                batch_op.create_unique_constraint(
                    IDEMPOTENCY_CONSTRAINT,
                    ["user_id", "skill_id", "evidence_idempotency_key"],
                )
            if need_promoted_constraint:
                batch_op.create_unique_constraint(
                    PROMOTED_CONSTRAINT,
                    ["promoted_to_record_id"],
                )


def downgrade() -> None:
    offline = context.is_offline_mode()
    bind = op.get_bind()
    if offline:
        columns = {"evidence_idempotency_key", "promoted_to_record_id", "evidence_reference"}
        nullable = {"evidence_reference": True}
        unique_constraints = {IDEMPOTENCY_CONSTRAINT, PROMOTED_CONSTRAINT}
        indexes = {PROMOTED_INDEX}
        foreign_keys = {PROMOTED_FK}
    else:
        columns, nullable, unique_constraints, indexes, foreign_keys = _existing_schema(bind)
        null_reference_count = bind.execute(
            sa.text(
                "SELECT count(*) FROM skill_evidence_records "
                "WHERE evidence_reference IS NULL"
            )
        ).scalar_one()
        if null_reference_count:
            raise RuntimeError(
                "Cannot downgrade 20241224_0010: "
                f"{null_reference_count} skill evidence record(s) have a NULL "
                "evidence_reference, but the pre-0010 schema requires NOT NULL. "
                "No records were modified."
            )

    need_ref_not_null = offline or nullable.get("evidence_reference") is True
    with op.batch_alter_table(TABLE) as batch_op:
        if PROMOTED_CONSTRAINT in unique_constraints:
            batch_op.drop_constraint(PROMOTED_CONSTRAINT, type_="unique")
        if IDEMPOTENCY_CONSTRAINT in unique_constraints:
            batch_op.drop_constraint(IDEMPOTENCY_CONSTRAINT, type_="unique")
        if PROMOTED_INDEX in indexes:
            batch_op.drop_index(PROMOTED_INDEX)
        if PROMOTED_FK in foreign_keys:
            batch_op.drop_constraint(PROMOTED_FK, type_="foreignkey")
        if need_ref_not_null:
            batch_op.alter_column(
                "evidence_reference",
                existing_type=sa.String(length=500),
                nullable=False,
            )
        if "promoted_to_record_id" in columns:
            batch_op.drop_column("promoted_to_record_id")
        if "evidence_idempotency_key" in columns:
            batch_op.drop_column("evidence_idempotency_key")
