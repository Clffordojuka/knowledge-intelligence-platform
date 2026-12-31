from uuid import UUID

from sqlalchemy import func, select, true
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.models import Chunk, Document
from app.security.document_access import (
    DocumentAccessMode,
    DocumentAccessService,
    DocumentAccessUnavailableError,
)
from app.security.identity import SessionPrincipal


def list_documents(
    db: Session,
    *,
    limit: int = 25,
    offset: int = 0,
) -> tuple[list[tuple[Document, int]], int]:
    """Trusted internal query only; never use for authenticated HTTP reads."""

    if limit < 1 or limit > 100:
        raise ValueError("limit must be between 1 and 100.")

    if offset < 0:
        raise ValueError("offset must be non-negative.")

    total = db.scalar(select(func.count()).select_from(Document))

    chunk_count = (
        select(func.count(Chunk.id))
        .where(Chunk.document_id == Document.id)
        .correlate(Document)
        .scalar_subquery()
    )

    statement = (
        select(
            Document,
            chunk_count.label("chunk_count"),
        )
        .order_by(
            Document.created_at.desc(),
            Document.id.desc(),
        )
        .limit(limit)
        .offset(offset)
    )

    rows = db.execute(statement).all()

    documents = [(document, int(count)) for document, count in rows]

    return documents, int(total or 0)


def get_document_with_chunk_count(
    db: Session,
    document_id: UUID,
) -> tuple[Document, int] | None:
    """Trusted internal query only; never use for authenticated HTTP reads."""

    chunk_count = (
        select(func.count(Chunk.id))
        .where(Chunk.document_id == Document.id)
        .correlate(Document)
        .scalar_subquery()
    )

    statement = select(Document, chunk_count.label("chunk_count")).where(
        Document.id == document_id
    )

    row = db.execute(statement).one_or_none()

    if row is None:
        return None

    document, count = row

    return document, int(count)


def _public_list_columns():
    """Project allowlisted metadata, not content, storage paths or raw errors."""
    return (
        Document.id,
        Document.filename,
        Document.content_type,
        Document.file_size_bytes,
        Document.status,
        Document.indexing_status,
        Document.created_at,
    )


def _public_chunk_count():
    return (
        select(func.count(Chunk.id))
        .where(Chunk.document_id == Document.id)
        .correlate(Document)
        .scalar_subquery()
        .label("chunk_count")
    )


def list_authorized_documents(
    db: Session,
    principal: SessionPrincipal,
    *,
    limit: int = 25,
    offset: int = 0,
) -> tuple[list[dict[str, object]], int]:
    """Return an authorized page and its total from one database statement."""
    if limit < 1 or limit > 100:
        raise ValueError("limit must be between 1 and 100.")
    if offset < 0:
        raise ValueError("offset must be non-negative.")

    scope = DocumentAccessService(db, principal).document_ids_query(
        DocumentAccessMode.READ
    ).cte("authorized_document_ids")
    total = (
        select(func.count().label("authorized_total"))
        .select_from(scope)
        .cte("authorized_document_total")
    )
    page = (
        select(Document.id)
        .where(Document.id.in_(select(scope.c.id)))
        .order_by(Document.created_at.desc(), Document.id.desc())
        .limit(limit)
        .offset(offset)
        .cte("authorized_document_page")
    )
    # Keep a single count row even when the page is empty or out of range.
    # Both the page and total observe the same database statement snapshot.
    statement = (
        select(*_public_list_columns(), _public_chunk_count(), total.c.authorized_total)
        .select_from(
            total.outerjoin(page, true()).outerjoin(
                Document.__table__, Document.id == page.c.id
            )
        )
        .order_by(Document.created_at.desc(), Document.id.desc())
    )
    try:
        with db.no_autoflush:
            rows = db.execute(statement).mappings().all()
    except SQLAlchemyError:
        raise DocumentAccessUnavailableError() from None

    documents = []
    for row in rows:
        if row["id"] is None:
            continue
        metadata = dict(row)
        metadata.pop("authorized_total")
        documents.append(metadata)
    return documents, int(rows[0]["authorized_total"])


def get_authorized_document(
    db: Session,
    principal: SessionPrincipal,
    document_id: UUID,
) -> dict[str, object] | None:
    """Return allowlisted metadata only when the document is within live scope."""
    scope = DocumentAccessService(db, principal).document_ids_query(
        DocumentAccessMode.READ
    )
    statement = select(
        *_public_list_columns(),
        Document.updated_at,
        Document.page_count,
        Document.extracted_char_count,
        _public_chunk_count(),
    ).where(Document.id == document_id, Document.id.in_(scope))
    try:
        with db.no_autoflush:
            row = db.execute(statement).mappings().one_or_none()
    except SQLAlchemyError:
        raise DocumentAccessUnavailableError() from None
    return dict(row) if row is not None else None
