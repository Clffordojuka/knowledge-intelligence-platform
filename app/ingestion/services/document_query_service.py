from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models import Chunk, Document


def list_documents(
    db: Session,
    *,
    limit: int = 25,
    offset: int = 0,
) -> tuple[list[tuple[Document, int]], int]:
    """Return paginated documents with their persisted chunk counts."""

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
    """Return a document and its persisted chunk count, if it exists."""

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
