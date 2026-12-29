"""Add user identity and revocable sessions.

Revision ID: 7fb84c2910e2
Revises: 3e8ce9228674
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7fb84c2910e2"
down_revision: str | None = "3e8ce9228674"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add identity tables without modifying or assigning existing documents."""
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("username", sa.String(length=64), nullable=False),
        sa.Column("password_hash", sa.String(length=512), nullable=False),
        sa.Column(
            "role", sa.String(length=20), server_default="reader", nullable=False
        ),
        sa.Column(
            "is_active", sa.Boolean(), server_default=sa.false(), nullable=False
        ),
        sa.Column("auth_version", sa.Integer(), server_default="1", nullable=False),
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
        sa.UniqueConstraint("username", name="uq_users_username"),
        sa.CheckConstraint(
            "length(username) BETWEEN 3 AND 64 "
            "AND username = lower(username) "
            "AND username = trim(username)",
            name="ck_users_username",
        ),
        sa.CheckConstraint(
            "role IN ('administrator', 'contributor', 'reader')",
            name="ck_users_role",
        ),
        sa.CheckConstraint(
            "length(password_hash) BETWEEN 1 AND 512 "
            "AND password_hash LIKE '$argon2id$%'",
            name="ck_users_password_hash",
        ),
        sa.CheckConstraint("auth_version > 0", name="ck_users_auth_version"),
    )
    op.create_table(
        "auth_sessions",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("token_digest", sa.String(length=64), nullable=False),
        sa.Column("csrf_token_digest", sa.String(length=64), nullable=False),
        sa.Column("auth_version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("idle_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("absolute_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("token_digest", name="uq_auth_sessions_token_digest"),
        sa.CheckConstraint(
            "length(token_digest) = 64 AND token_digest = lower(token_digest)",
            name="ck_auth_sessions_token_digest",
        ),
        sa.CheckConstraint(
            "length(csrf_token_digest) = 64 "
            "AND csrf_token_digest = lower(csrf_token_digest)",
            name="ck_auth_sessions_csrf_digest",
        ),
        sa.CheckConstraint(
            "token_digest <> csrf_token_digest",
            name="ck_auth_sessions_separate_credentials",
        ),
        sa.CheckConstraint(
            "auth_version > 0", name="ck_auth_sessions_auth_version"
        ),
        sa.CheckConstraint(
            "created_at <= last_seen_at "
            "AND last_seen_at < idle_expires_at "
            "AND idle_expires_at <= absolute_expires_at",
            name="ck_auth_sessions_expiration",
        ),
        sa.CheckConstraint(
            "revoked_at IS NULL OR revoked_at >= created_at",
            name="ck_auth_sessions_revocation",
        ),
    )
    op.create_index("ix_auth_sessions_user_id", "auth_sessions", ["user_id"])
    op.create_index(
        "ix_auth_sessions_idle_expires_at", "auth_sessions", ["idle_expires_at"]
    )
    op.create_index(
        "ix_auth_sessions_absolute_expires_at",
        "auth_sessions",
        ["absolute_expires_at"],
    )


def downgrade() -> None:
    """Remove only the identity tables (destructive to accounts and sessions)."""
    op.drop_index("ix_auth_sessions_absolute_expires_at", table_name="auth_sessions")
    op.drop_index("ix_auth_sessions_idle_expires_at", table_name="auth_sessions")
    op.drop_index("ix_auth_sessions_user_id", table_name="auth_sessions")
    op.drop_table("auth_sessions")
    op.drop_table("users")
