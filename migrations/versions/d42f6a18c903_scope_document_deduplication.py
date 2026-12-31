"""Scope document content uniqueness to access groups.

Revision ID: d42f6a18c903
Revises: c61e7b294fa3
"""

import sqlalchemy as sa
from alembic import op

revision = "d42f6a18c903"
down_revision = "c61e7b294fa3"
branch_labels = None
depends_on = None

_GROUP_UNIQUE = "uq_documents_group_sha256"
_LEGACY_UNIQUE = "uq_documents_legacy_sha256"


def _locked_connection():
    if op.get_context().as_sql:
        raise RuntimeError("Document uniqueness migration requires a live database.")
    conn = op.get_bind()
    if conn.dialect.name != "postgresql" or not conn.in_transaction():
        raise RuntimeError("Document uniqueness migration requires PostgreSQL DDL.")
    # Serialize schema inspection, duplicate checks and constraint changes.
    conn.execute(sa.text("LOCK TABLE documents IN ACCESS EXCLUSIVE MODE"))
    return conn


def upgrade() -> None:
    conn = _locked_connection()
    schema = conn.scalar(sa.text("SELECT current_schema()"))
    inspector = sa.inspect(conn)
    old_constraints = [
        constraint["name"]
        for constraint in inspector.get_unique_constraints(
            "documents", schema=schema
        )
        if constraint["column_names"] == ["sha256"]
    ]
    if len(old_constraints) != 1 or not old_constraints[0]:
        raise RuntimeError("Expected one existing global document hash constraint.")
    old_name = old_constraints[0]
    # Refuse schema drift rather than leave a second cross-group uniqueness
    # restriction that could disclose content existence.
    for index in inspector.get_indexes("documents", schema=schema):
        if (
            index["unique"]
            and index["column_names"] == ["sha256"]
            and index.get("duplicates_constraint") != old_name
        ):
            raise RuntimeError("Unexpected additional unique document hash index.")

    op.create_unique_constraint(
        _GROUP_UNIQUE, "documents", ["group_id", "sha256"], schema=schema
    )
    op.create_index(
        _LEGACY_UNIQUE,
        "documents",
        ["sha256"],
        unique=True,
        postgresql_where=sa.text("group_id IS NULL"),
        schema=schema,
    )
    op.drop_constraint(old_name, "documents", type_="unique", schema=schema)


def downgrade() -> None:
    conn = _locked_connection()
    schema = conn.scalar(sa.text("SELECT current_schema()"))
    duplicates = conn.scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM documents "
            "GROUP BY sha256 HAVING count(*) > 1)"
        )
    )
    if duplicates:
        raise RuntimeError(
            "Refusing to restore global document uniqueness while "
            "cross-boundary duplicates exist."
        )
    # Re-establish the old invariant before removing the scoped invariants.
    op.create_unique_constraint(
        "documents_sha256_key", "documents", ["sha256"], schema=schema
    )
    op.drop_index(_LEGACY_UNIQUE, table_name="documents", schema=schema)
    op.drop_constraint(_GROUP_UNIQUE, "documents", type_="unique", schema=schema)
