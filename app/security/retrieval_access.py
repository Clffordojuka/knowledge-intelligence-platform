"""Server-resolved retrieval scope backed by current PostgreSQL permissions."""

from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select

from app.database.models import Chunk, Document
from app.security.document_access import (
    DocumentAccessDeniedError,
    DocumentAccessMode,
    DocumentAccessService,
    DocumentAccessUnavailableError,
)
from app.security.identity import SessionPrincipal


def _eligible_ids_query(
    db: Session, principal: SessionPrincipal
) -> Select[tuple[UUID]]:
    granted = DocumentAccessService(db, principal).document_ids_query(
        DocumentAccessMode.READ
    )
    return (
        select(Document.id)
        .where(
            Document.id.in_(granted),
            Document.status == "completed",
            Document.indexing_status == "completed",
        )
        .correlate(None)
    )


def _read_ids(db: Session, query: Select[tuple[UUID]]) -> tuple[UUID, ...]:
    try:
        with db.no_autoflush:
            return tuple(db.scalars(query).all())
    except SQLAlchemyError:
        raise DocumentAccessUnavailableError() from None


@dataclass(frozen=True)
class AuthorizedRetrievalScope:
    """A fixed request scope, never a durable authorization credential.

    Every data query intersects these IDs with live session, group and
    publication state. Newly granted documents do not widen an in-flight
    request. If any selected document loses eligibility, fail closed.
    """

    principal: SessionPrincipal = field(repr=False)
    document_ids: tuple[UUID, ...]

    def __post_init__(self) -> None:
        ids = self.document_ids
        if (
            not isinstance(self.principal, SessionPrincipal)
            or not isinstance(ids, tuple)
            or any(not isinstance(item, UUID) for item in ids)
            or len(ids) != len(set(ids))
        ):
            raise DocumentAccessDeniedError()

    def live_ids_query(self, db: Session) -> Select[tuple[UUID]]:
        # An empty tuple is always an empty SQL predicate, never None.
        return _eligible_ids_query(db, self.principal).where(
            Document.id.in_(self.document_ids)
        )

    def require_current(self, db: Session) -> None:
        current = _read_ids(db, self.live_ids_query(db))
        if set(current) != set(self.document_ids):
            raise DocumentAccessDeniedError()

    def chunk_identities(self, db: Session) -> dict[UUID, UUID]:
        """Read identifiers only, for pre-ranking Qdrant admission."""
        self.require_current(db)
        statement = select(Chunk.id, Chunk.document_id).where(
            Chunk.document_id.in_(self.live_ids_query(db))
        )
        try:
            with db.no_autoflush:
                rows = db.execute(statement).all()
        except SQLAlchemyError:
            raise DocumentAccessUnavailableError() from None
        self.require_current(db)
        return {chunk_id: document_id for chunk_id, document_id in rows}

    def chunk_rows(
        self, db: Session, *, chunk_ids: tuple[UUID, ...] | None = None
    ):
        """Hydrate canonical text and provenance using a live scoped SQL query."""
        self.require_current(db)
        statement = (
            select(Chunk, Document.filename)
            .join(Document, Chunk.document_id == Document.id)
            .where(Chunk.document_id.in_(self.live_ids_query(db)))
            .execution_options(populate_existing=True)
        )
        if chunk_ids is not None:
            if any(not isinstance(item, UUID) for item in chunk_ids):
                raise DocumentAccessDeniedError()
            statement = statement.where(Chunk.id.in_(chunk_ids))
        try:
            with db.no_autoflush:
                rows = db.execute(statement).all()
        except SQLAlchemyError:
            raise DocumentAccessUnavailableError() from None
        self.require_current(db)
        return rows

    def neighbor_rows(
        self,
        db: Session,
        *,
        document_id: UUID,
        lower_index: int,
        upper_index: int,
        section_title: str | None,
    ):
        """Load only same-section neighbors within a live, fixed request scope."""
        self.require_current(db)
        if document_id not in self.document_ids:
            raise DocumentAccessDeniedError()
        statement = (
            select(Chunk, Document.filename)
            .join(Document, Chunk.document_id == Document.id)
            .where(
                Chunk.document_id.in_(self.live_ids_query(db)),
                Chunk.document_id == document_id,
                Chunk.chunk_index >= lower_index,
                Chunk.chunk_index <= upper_index,
                Chunk.section_title.is_(None)
                if section_title is None
                else Chunk.section_title == section_title,
            )
            .order_by(Chunk.chunk_index)
            .execution_options(populate_existing=True)
        )
        try:
            with db.no_autoflush:
                rows = db.execute(statement).all()
        except SQLAlchemyError:
            raise DocumentAccessUnavailableError() from None
        self.require_current(db)
        return rows


def resolve_retrieval_scope(
    db: Session,
    principal: SessionPrincipal,
    *,
    document_id: UUID | None = None,
    document_ids: list[UUID] | tuple[UUID, ...] | None = None,
) -> AuthorizedRetrievalScope:
    """Resolve all eligible permitted sources or an all-or-nothing selection."""
    if document_id is not None and document_ids is not None:
        raise DocumentAccessDeniedError()

    requested: tuple[UUID, ...] | None = None
    if document_id is not None:
        requested = (document_id,)
    elif document_ids is not None:
        if not isinstance(document_ids, (tuple, list)):
            raise DocumentAccessDeniedError()
        requested = tuple(document_ids)

    query = _eligible_ids_query(db, principal)
    if requested is None:
        ids = _read_ids(db, query.order_by(Document.id))
    else:
        if (
            not requested
            or any(not isinstance(item, UUID) for item in requested)
            or len(requested) != len(set(requested))
        ):
            raise DocumentAccessDeniedError()
        allowed = _read_ids(db, query.where(Document.id.in_(requested)))
        if set(allowed) != set(requested):
            raise DocumentAccessDeniedError()
        ids = requested

    scope = AuthorizedRetrievalScope(principal=principal, document_ids=ids)
    scope.require_current(db)
    return scope
