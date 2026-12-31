"""Database-backed document permission resolution, not an HTTP entry point.

Use only a server-verified SessionPrincipal. Every query independently checks
current identity, session, group activity and explicit membership. No result
is a durable access grant, and no global role bypasses document ownership.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import DateTime, bindparam, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select

from app.database.models import (
    AccessGroup,
    AuthSession,
    Document,
    GroupMembership,
    UserAccount,
)
from app.security.identity import ACCOUNT_ROLES, SessionPrincipal

_GROUPS = AccessGroup.__table__
_GRANTS = GroupMembership.__table__
_USERS = UserAccount.__table__
_SESSIONS = AuthSession.__table__
_DOCUMENTS = Document.__table__


class DocumentAccessMode(StrEnum):
    READ = "read"
    WRITE = "write"


class DocumentAccessDeniedError(Exception):
    """An explicit scope cannot be granted; do not disclose which ID failed."""

    def __init__(self) -> None:
        super().__init__("Document access denied.")


class DocumentAccessUnavailableError(Exception):
    """A permission check could not complete; never fall back to global access."""

    def __init__(self) -> None:
        super().__init__("Document authorization is temporarily unavailable.")


def _utc_now() -> datetime:
    return datetime.now(UTC)


class DocumentAccessService:
    """Resolve permission scopes in the caller's database session.

    The caller owns the transaction and must roll back failed transactions.
    This service neither refreshes sessions nor mutates accounts or grants.
    Build authorization into the protected SQL statement wherever possible.
    Materialized ID sets are point-in-time results, not reusable credentials.
    """

    def __init__(
        self,
        db: Session,
        principal: SessionPrincipal,
        *,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        if (
            not isinstance(principal, SessionPrincipal)
            or not isinstance(principal.user_id, UUID)
            or not isinstance(principal.session_id, UUID)
            or not isinstance(principal.username, str)
            or not isinstance(principal.role, str)
            or principal.role not in ACCOUNT_ROLES
            or not isinstance(principal.auth_version, int)
            or isinstance(principal.auth_version, bool)
            or principal.auth_version < 1
        ):
            raise DocumentAccessDeniedError()
        self._db = db
        self._principal = principal
        self._clock = clock

    def _checked_now(self) -> datetime:
        now = self._clock()
        if not isinstance(now, datetime) or now.utcoffset() is None:
            raise DocumentAccessUnavailableError()
        return now.astimezone(UTC)

    def group_ids_query(self, mode: DocumentAccessMode) -> Select[tuple[UUID]]:
        """Return an independent subquery of currently permitted group UUIDs."""
        if not isinstance(mode, DocumentAccessMode):
            raise DocumentAccessDeniedError()

        principal = self._principal
        # Observe UTC at statement execution, including when a constructed
        # SQL statement is executed again. Match authentication's clock rules.
        now = bindparam(
            "permission_checked_at",
            callable_=self._checked_now,
            type_=DateTime(timezone=True),
            unique=True,
        )
        access_levels = (
            ("read", "write") if mode is DocumentAccessMode.READ else ("write",)
        )
        query = (
            select(_GRANTS.c.group_id)
            .select_from(
                _GRANTS.join(_GROUPS, _GROUPS.c.id == _GRANTS.c.group_id)
                .join(_USERS, _USERS.c.id == _GRANTS.c.user_id)
                .join(_SESSIONS, _SESSIONS.c.user_id == _USERS.c.id)
            )
            .where(
                _USERS.c.id == principal.user_id,
                _USERS.c.username == principal.username,
                _USERS.c.role == principal.role,
                _USERS.c.is_active.is_(True),
                _USERS.c.auth_version == principal.auth_version,
                _SESSIONS.c.id == principal.session_id,
                _SESSIONS.c.auth_version == _USERS.c.auth_version,
                _SESSIONS.c.revoked_at.is_(None),
                _SESSIONS.c.last_seen_at <= now,
                _SESSIONS.c.idle_expires_at > now,
                _SESSIONS.c.absolute_expires_at > now,
                _GROUPS.c.is_active.is_(True),
                _GRANTS.c.access_level.in_(access_levels),
            )
            .correlate(None)
        )
        if mode is DocumentAccessMode.WRITE:
            # Platform administration is not a document mutation capability.
            # Readers and administrators can read with explicit membership,
            # but only contributors with write grants can change documents.
            query = query.where(_USERS.c.role == "contributor")
        return query

    def document_ids_query(self, mode: DocumentAccessMode) -> Select[tuple[UUID]]:
        """Use for list, count, detail and other database-scoped operations."""
        return (
            select(_DOCUMENTS.c.id)
            .where(_DOCUMENTS.c.group_id.in_(self.group_ids_query(mode)))
            .correlate(None)
        )

    def _ids(self, query: Select[tuple[UUID]]) -> tuple[UUID, ...]:
        try:
            with self._db.no_autoflush:
                return tuple(self._db.scalars(query).all())
        except SQLAlchemyError:
            raise DocumentAccessUnavailableError() from None

    def group_ids(self, mode: DocumentAccessMode) -> tuple[UUID, ...]:
        """Return a point-in-time set of permitted groups, in UUID order."""
        return self._ids(self.group_ids_query(mode).order_by(_GRANTS.c.group_id))

    def can_access_group(self, group_id: UUID, mode: DocumentAccessMode) -> bool:
        """Unknown, inactive and ungranted groups have the same denied result."""
        if not isinstance(group_id, UUID):
            return False
        return bool(
            self._ids(self.group_ids_query(mode).where(_GRANTS.c.group_id == group_id))
        )

    def require_group_write(self, group_id: UUID, *, lock: bool = False) -> None:
        """Require a live contributor grant; optionally protect it until commit.

        PostgreSQL shared row locks protect the user, session, group and
        membership from concurrent changes. Acquire them in a stable order,
        then re-evaluate the complete permission query with the current time.
        The caller must commit or roll back, including on a denied check.
        """
        if not self.can_access_group(group_id, DocumentAccessMode.WRITE):
            raise DocumentAccessDeniedError()
        if not lock:
            return

        principal = self._principal
        statements = (
            select(_USERS.c.id).where(_USERS.c.id == principal.user_id),
            select(_SESSIONS.c.id).where(_SESSIONS.c.id == principal.session_id),
            select(_GROUPS.c.id).where(_GROUPS.c.id == group_id),
            select(_GRANTS.c.group_id).where(
                _GRANTS.c.group_id == group_id,
                _GRANTS.c.user_id == principal.user_id,
            ),
        )
        try:
            with self._db.no_autoflush:
                dialect = self._db.get_bind().dialect.name
                if dialect not in ("postgresql", "sqlite"):
                    raise DocumentAccessUnavailableError()
                # SQLite is the in-memory contract test adapter. PostgreSQL
                # enforces the shared locks used by the deployed application.
                for statement in statements:
                    if self._db.scalar(statement.with_for_update(read=True)) is None:
                        raise DocumentAccessDeniedError()
        except SQLAlchemyError:
            raise DocumentAccessUnavailableError() from None

        if not self.can_access_group(group_id, DocumentAccessMode.WRITE):
            raise DocumentAccessDeniedError()

    def lock_document_for_write(self, document_id: UUID) -> Document:
        """Lock live authorization and ownership before an indexing admission.

        Lock the identity/group rows first, then the document itself. The
        caller must retain this transaction until admission commits, and
        roll it back on denial or failure. Do not expose unscoped metadata.
        """
        if not isinstance(document_id, UUID):
            raise DocumentAccessDeniedError()
        try:
            with self._db.no_autoflush:
                group_id = self._db.scalar(
                    select(_DOCUMENTS.c.group_id).where(
                        _DOCUMENTS.c.id == document_id,
                        _DOCUMENTS.c.group_id.in_(
                            self.group_ids_query(DocumentAccessMode.WRITE)
                        ),
                    )
                )
                if group_id is None:
                    raise DocumentAccessDeniedError()
                self.require_group_write(group_id, lock=True)
                document = self._db.scalar(
                    select(Document)
                    .where(Document.id == document_id, Document.group_id == group_id)
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
                if document is None or not self.can_access_document(
                    document_id, DocumentAccessMode.WRITE
                ):
                    raise DocumentAccessDeniedError()
                return document
        except SQLAlchemyError:
            raise DocumentAccessUnavailableError() from None

    def can_access_document(
        self, document_id: UUID, mode: DocumentAccessMode
    ) -> bool:
        """Missing, unassigned and unauthorized documents are indistinguishable."""
        if not isinstance(document_id, UUID):
            return False
        return bool(
            self._ids(
                self.document_ids_query(mode).where(_DOCUMENTS.c.id == document_id)
            )
        )

    def resolve_document_ids(
        self,
        mode: DocumentAccessMode,
        requested: list[UUID] | tuple[UUID, ...] | None = None,
    ) -> tuple[UUID, ...]:
        """None means all *permitted* documents, never all database documents.

        Explicit selections are all-or-nothing. Reject invalid, duplicate,
        empty, missing or unauthorized IDs with the same generic error.
        Results preserve explicit selection order. An empty implicit result
        must be treated as no evidence by callers, never an unfiltered search.
        """
        query = self.document_ids_query(mode)
        if requested is None:
            return self._ids(query.order_by(_DOCUMENTS.c.id))

        if not isinstance(requested, (tuple, list)) or not requested:
            raise DocumentAccessDeniedError()
        ids = tuple(requested)
        if any(not isinstance(item, UUID) for item in ids):
            raise DocumentAccessDeniedError()
        if len(ids) != len(set(ids)):
            raise DocumentAccessDeniedError()

        allowed = self._ids(query.where(_DOCUMENTS.c.id.in_(ids)))
        if set(allowed) != set(ids):
            raise DocumentAccessDeniedError()
        return ids
