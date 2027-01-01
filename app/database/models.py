import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    false,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.security.document_classification import DocumentClassification


class Document(Base):
    """Represents an uploaded source document."""

    __tablename__ = "documents"

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'processing', 'completed', 'failed')",
            name="ck_documents_status",
        ),
        CheckConstraint(
            "file_size_bytes > 0",
            name="ck_documents_file_size_positive",
        ),
        CheckConstraint(
            "indexing_status IN ('pending', 'processing', 'completed', 'failed')",
            name="ck_documents_indexing_status",
        ),
        CheckConstraint(
            "classification IN "
            "('unclassified', 'internal', 'confidential', 'restricted')",
            name="ck_documents_classification",
        ),
        Index("ix_documents_status", "status"),
        Index("ix_documents_group_id", "group_id"),
        UniqueConstraint("group_id", "sha256", name="uq_documents_group_sha256"),
        Index(
            "uq_documents_legacy_sha256",
            "sha256",
            unique=True,
            postgresql_where=text("group_id IS NULL"),
            sqlite_where=text("group_id IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    # Legacy and quarantined documents have no access group.
    # Never interpret NULL as a public or unrestricted document.
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "access_groups.id",
            name="fk_documents_group_id_access_groups",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )

    # Classification is independent of group access. Newly ingested and
    # legacy documents have no approved classification by default.
    classification: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=DocumentClassification.UNCLASSIFIED.value,
        server_default=DocumentClassification.UNCLASSIFIED.value,
    )

    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)

    file_size_bytes: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )

    sha256: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    storage_path: Mapped[str] = mapped_column(
        String(1024),
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="pending",
        server_default="pending",
    )

    indexing_status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="pending",
        server_default="pending",
    )

    page_count: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    extracted_char_count: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    chunks: Mapped[list["Chunk"]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class Chunk(Base):
    """Represents a text segment extracted from a document."""

    __tablename__ = "chunks"

    __table_args__ = (
        UniqueConstraint(
            "document_id",
            "chunk_index",
            name="uq_chunks_document_index",
        ),
        CheckConstraint(
            "chunk_index >= 0",
            name="ck_chunks_index_nonnegative",
        ),
        Index("ix_chunks_document_id", "document_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
    )

    chunk_index: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    content: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    section_title: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    page_start: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    page_end: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    char_start: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    char_end: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    document: Mapped["Document"] = relationship(
        back_populates="chunks",
    )


class UserAccount(Base):
    """Locally provisioned identity; roles do not imply document access."""

    __tablename__ = "users"

    __table_args__ = (
        UniqueConstraint("username", name="uq_users_username"),
        CheckConstraint(
            "length(username) BETWEEN 3 AND 64 "
            "AND username = lower(username) "
            "AND username = trim(username)",
            name="ck_users_username",
        ),
        CheckConstraint(
            "role IN ('administrator', 'contributor', 'reader')",
            name="ck_users_role",
        ),
        CheckConstraint(
            "length(password_hash) BETWEEN 1 AND 512 "
            "AND password_hash LIKE '$argon2id$%'",
            name="ck_users_password_hash",
        ),
        CheckConstraint("auth_version > 0", name="ck_users_auth_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    username: Mapped[str] = mapped_column(String(64), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(512), nullable=False)
    role: Mapped[str] = mapped_column(
        String(20), nullable=False, default="reader", server_default="reader"
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    # Changes to credentials or privileges must increment this version.
    auth_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    sessions: Mapped[list["AuthSession"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class AuthSession(Base):
    """Revocable session with digests only, bounded by idle and absolute expiry."""

    __tablename__ = "auth_sessions"

    __table_args__ = (
        UniqueConstraint("token_digest", name="uq_auth_sessions_token_digest"),
        CheckConstraint(
            "length(token_digest) = 64 AND token_digest = lower(token_digest)",
            name="ck_auth_sessions_token_digest",
        ),
        CheckConstraint(
            "length(csrf_token_digest) = 64 "
            "AND csrf_token_digest = lower(csrf_token_digest)",
            name="ck_auth_sessions_csrf_digest",
        ),
        CheckConstraint(
            "token_digest <> csrf_token_digest",
            name="ck_auth_sessions_separate_credentials",
        ),
        CheckConstraint(
            "auth_version > 0", name="ck_auth_sessions_auth_version"
        ),
        CheckConstraint(
            "created_at <= last_seen_at "
            "AND last_seen_at < idle_expires_at "
            "AND idle_expires_at <= absolute_expires_at",
            name="ck_auth_sessions_expiration",
        ),
        CheckConstraint(
            "revoked_at IS NULL OR revoked_at >= created_at",
            name="ck_auth_sessions_revocation",
        ),
        Index("ix_auth_sessions_user_id", "user_id"),
        Index("ix_auth_sessions_idle_expires_at", "idle_expires_at"),
        Index("ix_auth_sessions_absolute_expires_at", "absolute_expires_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    token_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    csrf_token_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    auth_version: Mapped[int] = mapped_column(Integer, nullable=False)
    # Supply these times explicitly from one UTC clock observation.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    idle_expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    absolute_expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    user: Mapped["UserAccount"] = relationship(back_populates="sessions")


class LoginAttemptBucket(Base):
    """Short-lived admission counters; never store credentials or raw usernames."""

    __tablename__ = "login_attempt_buckets"

    __table_args__ = (
        CheckConstraint(
            "scope IN ('global', 'account')", name="ck_login_buckets_scope"
        ),
        CheckConstraint(
            "length(key_digest) = 64 AND key_digest = lower(key_digest)",
            name="ck_login_buckets_digest",
        ),
        CheckConstraint(
            "attempt_count > 0", name="ck_login_buckets_attempt_count"
        ),
        CheckConstraint(
            "scope <> 'global' OR key_digest = "
            "'0000000000000000000000000000000000000000000000000000000000000000'",
            name="ck_login_buckets_global_key",
        ),
        Index("ix_login_attempt_buckets_expiry", "window_expires_at"),
    )

    scope: Mapped[str] = mapped_column(String(8), primary_key=True)
    key_digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False)
    window_expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class AccessGroup(Base):
    """Document ownership boundary within the organization's deployment."""

    __tablename__ = "access_groups"

    __table_args__ = (
        UniqueConstraint("slug", name="uq_access_groups_slug"),
        CheckConstraint(
            "length(slug) BETWEEN 3 AND 64 "
            "AND slug = lower(slug) AND slug = trim(slug)",
            name="ck_access_groups_slug",
        ),
        CheckConstraint(
            "length(display_name) BETWEEN 1 AND 120 "
            "AND display_name = trim(display_name)",
            name="ck_access_groups_display_name",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    slug: Mapped[str] = mapped_column(String(64), nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class GroupMembership(Base):
    """Explicit group grant; account and group activity also matter at access time."""

    __tablename__ = "group_memberships"

    __table_args__ = (
        CheckConstraint(
            "access_level IN ('read', 'write')",
            name="ck_group_memberships_access_level",
        ),
        Index("ix_group_memberships_user_id", "user_id"),
    )

    group_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "access_groups.id",
            name="fk_group_memberships_group_id_access_groups",
            ondelete="CASCADE",
        ),
        primary_key=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "users.id",
            name="fk_group_memberships_user_id_users",
            ondelete="CASCADE",
        ),
        primary_key=True,
    )
    access_level: Mapped[str] = mapped_column(String(5), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
