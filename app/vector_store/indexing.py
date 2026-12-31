
from dataclasses import dataclass
from uuid import UUID

from qdrant_client import QdrantClient
from qdrant_client.models import PointStruct
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.models import Chunk, Document
from app.embeddings.service import get_embedding_service
from app.security.document_access import (
    DocumentAccessDeniedError,
    DocumentAccessMode,
    DocumentAccessService,
    DocumentAccessUnavailableError,
)
from app.security.identity import SessionPrincipal
from app.vector_store.client import get_qdrant_client
from app.vector_store.service import ensure_collection


class IndexingError(Exception):
    """Raised when document vector indexing fails."""


class DocumentNotFoundError(IndexingError):
    """Raised when the requested document does not exist."""


@dataclass(frozen=True)
class IndexingResult:
    """Summary of a successfully indexed document."""

    document_id: UUID
    indexed_chunks: int
    collection_name: str


def build_embedding_text(
    filename: str,
    section_title: str | None,
    content: str,
) -> str:
    """Add document and section context without modifying source content."""

    parts = [f"Document: {filename}"]

    if section_title and section_title.strip():
        parts.append(f"Section: {section_title.strip()}")

    parts.append(content)

    return "\n\n".join(parts)


def index_document(
    db: Session,
    document_id: UUID,
    client: QdrantClient | None = None,
) -> IndexingResult:
    """Trusted internal indexing, including an already admitted upload."""
    return _index_document(db, document_id, client, access=None)


def index_authorized_document(
    db: Session,
    document_id: UUID,
    principal: SessionPrincipal,
    client: QdrantClient | None = None,
) -> IndexingResult:
    """Index an existing document only with a live contributor write grant."""
    try:
        access = DocumentAccessService(db, principal)
        return _index_document(db, document_id, client, access=access)
    except SQLAlchemyError:
        db.rollback()
        raise DocumentAccessUnavailableError() from None


def _index_document(
    db: Session,
    document_id: UUID,
    client: QdrantClient | None,
    *,
    access: DocumentAccessService | None,
) -> IndexingResult:
    """Serialize admission; external work starts only after a durable commit."""
    try:
        if access is None:
            # Internal upload indexing must also serialize with HTTP retries.
            document = db.get(
                Document, document_id, with_for_update=True, populate_existing=True
            )
        else:
            document = access.lock_document_for_write(document_id)

        if document is None:
            raise DocumentNotFoundError(f"Document '{document_id}' was not found.")

        if document.status != "completed":
            raise IndexingError("Only successfully processed documents can be indexed.")

        if document.indexing_status == "processing":
            raise IndexingError("This document is already being indexed.")

        chunks = db.scalars(
            select(Chunk)
            .where(Chunk.document_id == document_id)
            .order_by(Chunk.chunk_index)
        ).all()

        if not chunks:
            raise IndexingError("Cannot index a document without extracted chunks.")

        document.indexing_status = "processing"
        if access is not None:
            # Flush under the document and grant locks. Check expiry and live
            # authorization once more before committing the indexing admission.
            db.flush()
            if not access.can_access_document(document_id, DocumentAccessMode.WRITE):
                raise DocumentAccessDeniedError()
        db.commit()
    except Exception:
        db.rollback()
        raise

    # Admission is the authorization linearization point. A subsequently
    # revoked grant does not cancel an already accepted indexing operation.
    # The HTTP response must independently re-check read access.
    try:
        embedding_service = get_embedding_service()

        if embedding_service.vector_dimension != settings.embedding_dimension:
            raise IndexingError(
                "Embedding model dimension does not match "
                "the configured Qdrant vector dimension."
            )

        qdrant_client = get_qdrant_client() if client is None else client

        ensure_collection(qdrant_client)

        embedding_texts = [
            build_embedding_text(
                filename=document.filename,
                section_title=getattr(chunk, "section_title", None),
                content=chunk.content,
            )
            for chunk in chunks
        ]

        embeddings = embedding_service.embed_texts(embedding_texts)

        if len(embeddings) != len(chunks):
            raise IndexingError(
                "Embedding count does not match the number of chunks."
            )

        points = []

        for chunk, embedding in zip(chunks, embeddings, strict=True):
            if len(embedding) != settings.embedding_dimension:
                raise IndexingError(
                    f"Unexpected embedding dimension for chunk {chunk.id}."
                )

            points.append(
                PointStruct(
                    id=str(chunk.id),
                    vector=embedding,
                    payload={
                        "chunk_id": str(chunk.id),
                        "document_id": str(document.id),
                        "chunk_index": chunk.chunk_index,
                        "filename": document.filename,
                        "section_title": getattr(chunk, "section_title", None),
                        "content": chunk.content,
                        "page_start": chunk.page_start,
                        "page_end": chunk.page_end,
                    },
                )
            )

        qdrant_client.upsert(
            collection_name=settings.qdrant_collection_name,
            points=points,
            wait=True,
        )

        document.indexing_status = "completed"
        db.commit()

        return IndexingResult(
            document_id=document.id,
            indexed_chunks=len(points),
            collection_name=settings.qdrant_collection_name,
        )

    except Exception as exc:
        db.rollback()

        # Best-effort recording of the indexing failure.
        try:
            failed_document = db.get(Document, document_id)

            if failed_document is not None:
                failed_document.indexing_status = "failed"
                db.commit()

        except Exception:
            db.rollback()

        if isinstance(exc, IndexingError):
            raise

        raise IndexingError(
            f"Failed to index document '{document_id}'."
        ) from exc