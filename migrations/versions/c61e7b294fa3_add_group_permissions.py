"""Add explicit group grants and nullable document ownership.

Revision ID: c61e7b294fa3
Revises: a8d04f2c71b9
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c61e7b294fa3"
down_revision: str | None = "a8d04f2c71b9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "access_groups",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("slug", sa.String(64), nullable=False),
        sa.Column("display_name", sa.String(120), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("slug", name="uq_access_groups_slug"),
        sa.CheckConstraint(
            "length(slug) BETWEEN 3 AND 64 "
            "AND slug = lower(slug) AND slug = trim(slug)",
            name="ck_access_groups_slug",
        ),
        sa.CheckConstraint(
            "length(display_name) BETWEEN 1 AND 120 "
            "AND display_name = trim(display_name)",
            name="ck_access_groups_display_name",
        ),
    )
    op.create_table(
        "group_memberships",
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("access_level", sa.String(5), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("group_id", "user_id"),
        sa.ForeignKeyConstraint(
            ["group_id"],
            ["access_groups.id"],
            name="fk_group_memberships_group_id_access_groups",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_group_memberships_user_id_users",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "access_level IN ('read', 'write')",
            name="ck_group_memberships_access_level",
        ),
    )
    op.create_index("ix_group_memberships_user_id", "group_memberships", ["user_id"])
    # Preserve all existing rows and leave their ownership unassigned.
    # No group or membership is provisioned by this migration.
    op.add_column("documents", sa.Column("group_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_documents_group_id_access_groups",
        "documents",
        "access_groups",
        ["group_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_documents_group_id", "documents", ["group_id"])


def downgrade() -> None:
    # An offline or non-transactional downgrade cannot safely check for grants.
    if op.get_context().as_sql:
        raise RuntimeError(
            "Permission downgrade requires a live PostgreSQL connection."
        )
    conn = op.get_bind()
    if conn.dialect.name != "postgresql" or not conn.in_transaction():
        raise RuntimeError("Permission downgrade requires a PostgreSQL transaction.")
    # Prevent concurrent grants or ownership changes between check and drop.
    conn.exec_driver_sql(
        "LOCK TABLE access_groups, group_memberships, documents "
        "IN ACCESS EXCLUSIVE MODE"
    )
    has_permissions = conn.execute(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM access_groups) "
            "OR EXISTS (SELECT 1 FROM group_memberships) "
            "OR EXISTS (SELECT 1 FROM documents WHERE group_id IS NOT NULL)"
        )
    ).scalar_one()
    if has_permissions:
        raise RuntimeError("Refusing to remove existing group permissions.")

    op.drop_index("ix_documents_group_id", table_name="documents")
    op.drop_constraint(
        "fk_documents_group_id_access_groups", "documents", type_="foreignkey"
    )
    op.drop_column("documents", "group_id")
    op.drop_index("ix_group_memberships_user_id", table_name="group_memberships")
    op.drop_table("group_memberships")
    op.drop_table("access_groups")
