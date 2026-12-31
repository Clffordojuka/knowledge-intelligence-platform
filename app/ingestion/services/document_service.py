import logging
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.models import Document
from app.ingestion.services.storage import StoredFile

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
    duplicate_query = select(Document.id).where(
        Document.group_id == group_id,
        Document.sha256 == stored_file.sha256,
    )

    try:
        existing_id = db.scalar(duplicate_query)

        if existing_id is not None:
            raise DuplicateDocumentError(
                "A document with identical content already exists."
            )

        document = Document(
            group_id=group_id,
            filename=original_filename,
            content_type=stored_file.content_type,
            file_size_bytes=stored_file.size_bytes,
            sha256=stored_file.sha256,
            storage_path=str(stored_file.path),
            status="pending",
        )

        db.add(document)
        db.commit()

    except DuplicateDocumentError:
        db.rollback()
        _remove_stored_file(stored_file.path)
        raise

    except IntegrityError as exc:
        # Another upload may have inserted the same hash after our initial
        # duplicate check. The database's unique constraint handles that race.
        db.rollback()

        try:
            existing_id = db.scalar(duplicate_query)
        finally:
            _remove_stored_file(stored_file.path)

        if existing_id is not None:
            raise DuplicateDocumentError(
                "A document with identical content already exists."
            ) from exc

        # This was a different integrity error; preserve the real cause.
        raise

    except Exception:
        db.rollback()
        _remove_stored_file(stored_file.path)
        raise

    db.refresh(document)
    return document
