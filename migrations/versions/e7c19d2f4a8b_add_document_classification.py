"""Add explicit document confidentiality classification.

Revision ID: e7c19d2f4a8b
Revises: d42f6a18c903
"""

import sqlalchemy as sa
from alembic import op

revision = "e7c19d2f4a8b"
down_revision = "d42f6a18c903"
branch_labels = None
depends_on = None

_CHECK_NAME = "ck_documents_classification"


def _locked_connection():
    if op.get_context().as_sql:
        raise RuntimeError("Classification migration requires a live database.")
    conn = op.get_bind()
    if conn.dialect.name != "postgresql" or not conn.in_transaction():
        raise RuntimeError("Classification migration requires PostgreSQL DDL.")
    # Prevent concurrent writes between the downgrade check and column removal.
    conn.execute(sa.text("LOCK TABLE documents IN ACCESS EXCLUSIVE MODE"))
    return conn


def upgrade() -> None:
    conn = _locked_connection()
    schema = conn.scalar(sa.text("SELECT current_schema()"))

    # The server default preserves unknown classification for every old and
    # newly inserted row, including inserts outside the ORM.
    op.add_column(
        "documents",
        sa.Column(
            "classification",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'unclassified'"),
        ),
        schema=schema,
    )
    op.create_check_constraint(
        _CHECK_NAME,
        "documents",
        "classification IN "
        "('unclassified', 'internal', 'confidential', 'restricted')",
        schema=schema,
    )


def downgrade() -> None:
    conn = _locked_connection()
    schema = conn.scalar(sa.text("SELECT current_schema()"))
    if conn.scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM documents "
            "WHERE classification IS DISTINCT FROM 'unclassified')"
        )
    ):
        raise RuntimeError("Refusing to remove existing document classifications.")

    op.drop_constraint(_CHECK_NAME, "documents", type_="check", schema=schema)
    op.drop_column("documents", "classification", schema=schema)
