"""Add persistent login admission counters.

Revision ID: a8d04f2c71b9
Revises: 7fb84c2910e2
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a8d04f2c71b9"
down_revision: str | None = "7fb84c2910e2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "login_attempt_buckets",
        sa.Column("scope", sa.String(8), nullable=False),
        sa.Column("key_digest", sa.String(64), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("window_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("scope", "key_digest"),
        sa.CheckConstraint(
            "scope IN ('global', 'account')", name="ck_login_buckets_scope"
        ),
        sa.CheckConstraint(
            "length(key_digest) = 64 AND key_digest = lower(key_digest)",
            name="ck_login_buckets_digest",
        ),
        sa.CheckConstraint(
            "attempt_count > 0", name="ck_login_buckets_attempt_count"
        ),
        sa.CheckConstraint(
            "scope <> 'global' OR key_digest = "
            "'0000000000000000000000000000000000000000000000000000000000000000'",
            name="ck_login_buckets_global_key",
        ),
    )
    op.create_index(
        "ix_login_attempt_buckets_expiry",
        "login_attempt_buckets",
        ["window_expires_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_login_attempt_buckets_expiry", table_name="login_attempt_buckets"
    )
    op.drop_table("login_attempt_buckets")
