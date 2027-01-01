import logging
from collections.abc import Callable
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.models import Document
from app.ingestion.services.storage import StoredFile
from app.security.document_access import DocumentAccessService
from app.security.document_classification import DocumentClassification
from app.security.identity import SessionPrincipal

logger = logging.getLogger(__name__)


class DuplicateDocumentError(Exception):
    """Raised when a document with identical content already exists."""


def _remove_stored_file(path: Path) -> None:
    """Remove a stored file when its database operation cannot be completed."""

    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        # Do not expose a storage path or the error's contents.
        logger.error(
            "Could not remove uploaded file.",
            extra={
                "event": "document_storage_cleanup_failed",
                "exception_type": type(exc).__name__,
            },
        )


def persist_document(
    db: Session,
    original_filename: str,
    stored_file: StoredFile,
    *,
    group_id: UUID | None = None,
) -> Document:
    """Persist a newly stored file in an explicit deduplication boundary.

    This internal function does not authorize the caller. HTTP callers
    must enforce write access before invoking it. None is reserved for
    quarantined/legacy records, not access to all groups. The caller must
    supply a fresh file path, never a path owned by another record.
    """
    return _persist_document(db, original_filename, stored_file, group_id)


def persist_authorized_document(
    db: Session,
    original_filename: str,
    stored_file: StoredFile,
    *,
    group_id: UUID,
    principal: SessionPrincipal,
) -> Document:
    """Persist an upload only while its live write grant is protected."""

    def authorize():
        DocumentAccessService(db, principal).require_group_write(
            group_id, lock=True
        )

    return _persist_document(
        db, original_filename, stored_file, group_id, authorize=authorize
    )


def _persist_document(
    db: Session,
    original_filename: str,
    stored_file: StoredFile,
    group_id: UUID | None,
    *,
    authorize: Callable[[], None] | None = None,
) -> Document:
    duplicate_query = select(Document.id).where(
        Document.group_id == group_id,
        Document.sha256 == stored_file.sha256,
    )

    try:
        if authorize is not None:
            authorize()
        existing_id = db.scalar(duplicate_query)

        if existing_id is not None:
            raise DuplicateDocumentError(
                "A document with identical content already exists."
            )

        document = Document(
            group_id=group_id,
            classification=DocumentClassification.UNCLASSIFIED.value,
            filename=original_filename,
            content_type=stored_file.content_type,
            file_size_bytes=stored_file.size_bytes,
            sha256=stored_file.sha256,
            storage_path=str(stored_file.path),
            status="pending",
        )

        db.add(document)
        if authorize is not None:
            # Flush while authorization rows are locked, then check session
            # expiry again after any wait on the unique constraint.
            db.flush()
            authorize()
        db.commit()

    except DuplicateDocumentError:
        try:
            db.rollback()
        finally:
            _remove_stored_file(stored_file.path)
        raise

    except IntegrityError as exc:
        # Another upload may have inserted the same hash after our initial
        # duplicate check. The database's unique constraint handles that race.
        try:
            db.rollback()
            # Rollback released the original authorization locks. Never
            # expose a conflict without a new live authorization decision.
            if authorize is not None:
                authorize()
            existing_id = db.scalar(duplicate_query)
        finally:
            try:
                db.rollback()
            finally:
                _remove_stored_file(stored_file.path)

        if existing_id is not None:
            raise DuplicateDocumentError(
                "A document with identical content already exists."
            ) from exc

        # This was a different integrity error; preserve the real cause.
        raise

    except Exception:
        try:
            db.rollback()
        finally:
            _remove_stored_file(stored_file.path)
        raise

    db.refresh(document)
    return document
