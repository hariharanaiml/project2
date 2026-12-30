"""phase 3G-N: own AI runtime cache and rate-limit tables in Alembic

Revision ID: 20241225_0011
Revises: 20241224_0010
Create Date: 2026-12-25

The application previously created these PostgreSQL runtime tables and indexes
on demand from request paths. They are now migration-owned so the runtime
database role does not need CREATE/ALTER/DROP privileges.

Upgrade is safe for databases where the old on-demand DDL already created the
objects: matching tables and indexes are preserved with their data, missing
indexes are added, and schema drift fails before any changes are made.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import context, op

revision: str = "20241225_0011"
down_revision: Union[str, None] = "20241224_0010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CACHE_TABLE = "ai_runtime_cache"
RATE_TABLE = "ai_runtime_rate_limits"
INDEX_CACHE_EXPIRES = "ix_ai_runtime_cache_expires_at"
INDEX_RATE_LOOKUP = "ix_ai_runtime_rate_limits_lookup"
INDEX_RATE_CREATED = "ix_ai_runtime_rate_limits_created_at"

_TABLE_SPECS: dict[str, dict] = {
    CACHE_TABLE: {
        "columns": [
            ("cache_key", "varchar", False),
            ("user_id", "varchar", False),
            ("namespace", "varchar", False),
            ("payload", "text", False),
            ("expires_at", "datetime", False),
            ("created_at", "datetime", False),
        ],
        "primary_key": ["cache_key"],
        "indexes": {
            INDEX_CACHE_EXPIRES: (["expires_at"], False),
        },
    },
    RATE_TABLE: {
        "columns": [
            ("id", "integer", False),
            ("scope", "varchar", False),
            ("subject_key", "varchar", False),
            ("created_at", "datetime", False),
        ],
        "primary_key": ["id"],
        "indexes": {
            INDEX_RATE_LOOKUP: (["scope", "subject_key", "created_at"], False),
            INDEX_RATE_CREATED: (["created_at"], False),
        },
    },
}


def _type_matches(type_obj: object, family: str) -> bool:
    name = str(getattr(type_obj, "__class__", type(type_obj)).__name__).upper()
    rendered = str(type_obj).upper()
    if family == "varchar":
        return name in {"VARCHAR", "NVARCHAR", "STRING"} or rendered.startswith("VARCHAR")
    if family == "text":
        return "TEXT" in name or "TEXT" in rendered or "CLOB" in rendered
    if family == "datetime":
        return "TIMESTAMP" in name or "DATETIME" in name or "TIMESTAMP" in rendered
    if family == "integer":
        return name in {"INTEGER", "BIGINT", "SMALLINT"} or rendered in {
            "INTEGER",
            "BIGINT",
            "SMALLINT",
        }
    return False


def _validate_existing_table(inspector: sa.Inspector, table_name: str, spec: dict) -> None:
    columns = {col["name"]: col for col in inspector.get_columns(table_name)}
    expected_names = [name for name, _, _ in spec["columns"]]
    if set(columns.keys()) != set(expected_names):
        raise RuntimeError(
            f"Cannot migrate AI runtime schema: existing table '{table_name}' has "
            f"unexpected columns ({sorted(columns.keys())}). Expected "
            f"{sorted(expected_names)}. No changes were applied."
        )
    for name, family, nullable in spec["columns"]:
        column = columns[name]
        if bool(column.get("nullable", True)) != bool(nullable):
            raise RuntimeError(
                f"Cannot migrate AI runtime schema: table '{table_name}' column "
                f"'{name}' has unexpected nullability. No changes were applied."
            )
        if not _type_matches(column.get("type"), family):
            raise RuntimeError(
                f"Cannot migrate AI runtime schema: table '{table_name}' column "
                f"'{name}' has unexpected type '{column.get('type')}'. "
                "No changes were applied."
            )
    pk = inspector.get_pk_constraint(table_name)
    pk_columns = [str(c) for c in (pk.get("constrained_columns") or [])]
    if pk_columns != spec["primary_key"]:
        raise RuntimeError(
            f"Cannot migrate AI runtime schema: table '{table_name}' has unexpected "
            f"primary key {pk_columns}. Expected {spec['primary_key']}. "
            "No changes were applied."
        )


def _validate_existing_index(table_name: str, index_name: str, index: dict, expected_columns: list[str], expected_unique: bool) -> None:
    actual_columns = [str(c) for c in (index.get("column_names") or [])]
    actual_unique = bool(index.get("unique", False))
    if actual_columns != expected_columns or actual_unique != expected_unique:
        raise RuntimeError(
            f"Cannot migrate AI runtime schema: existing index '{index_name}' on "
            f"'{table_name}' has unexpected definition. Expected columns "
            f"{expected_columns} and unique={expected_unique}. No changes were applied."
        )


def _create_cache_table() -> None:
    op.create_table(
        CACHE_TABLE,
        sa.Column("cache_key", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("namespace", sa.String(length=80), nullable=False),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("cache_key"),
    )


def _create_rate_table() -> None:
    op.create_table(
        RATE_TABLE,
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            primary_key=True,
            autoincrement=True,
            nullable=False,
        ),
        sa.Column("scope", sa.String(length=80), nullable=False),
        sa.Column("subject_key", sa.String(length=200), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )


def _create_indexes_for_table(table_name: str, spec: dict) -> None:
    for index_name, (columns, unique) in spec["indexes"].items():
        op.create_index(index_name, table_name, columns, unique=unique)


def upgrade() -> None:
    if context.is_offline_mode():
        _create_cache_table()
        _create_rate_table()
        for table_name, spec in _TABLE_SPECS.items():
            _create_indexes_for_table(table_name, spec)
        return

    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())
    missing_tables: list[str] = []
    missing_indexes: list[tuple[str, str, list[str], bool]] = []

    # Validate every pre-existing object before making any schema change.
    for table_name, spec in _TABLE_SPECS.items():
        if table_name not in existing_tables:
            missing_tables.append(table_name)
            for index_name, (expected_columns, expected_unique) in spec["indexes"].items():
                missing_indexes.append(
                    (table_name, index_name, expected_columns, expected_unique)
                )
            continue
        _validate_existing_table(inspector, table_name, spec)
        existing_indexes = {
            idx["name"]: idx
            for idx in inspector.get_indexes(table_name)
            if idx.get("name")
        }
        for index_name, (expected_columns, expected_unique) in spec["indexes"].items():
            if index_name in existing_indexes:
                _validate_existing_index(
                    table_name,
                    index_name,
                    existing_indexes[index_name],
                    expected_columns,
                    expected_unique,
                )
            else:
                missing_indexes.append(
                    (table_name, index_name, expected_columns, expected_unique)
                )

    for table_name in missing_tables:
        if table_name == CACHE_TABLE:
            _create_cache_table()
        elif table_name == RATE_TABLE:
            _create_rate_table()
    for table_name, index_name, columns, unique in missing_indexes:
        op.create_index(index_name, table_name, columns, unique=unique)


def downgrade() -> None:
    if context.is_offline_mode():
        for index_name, table_name in (
            (INDEX_RATE_CREATED, RATE_TABLE),
            (INDEX_RATE_LOOKUP, RATE_TABLE),
            (INDEX_CACHE_EXPIRES, CACHE_TABLE),
        ):
            op.drop_index(index_name, table_name=table_name)
        op.drop_table(RATE_TABLE)
        op.drop_table(CACHE_TABLE)
        return

    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())
    for table_name in (CACHE_TABLE, RATE_TABLE):
        if table_name not in existing_tables:
            continue
        existing_index_names = {
            idx["name"] for idx in inspector.get_indexes(table_name) if idx.get("name")
        }
        for index_name in _TABLE_SPECS[table_name]["indexes"]:
            if index_name in existing_index_names:
                op.drop_index(index_name, table_name=table_name)
    for table_name in (RATE_TABLE, CACHE_TABLE):
        if table_name in existing_tables:
            op.drop_table(table_name)
