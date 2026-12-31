import logging
from pathlib import Path
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.schemas.documents import (
    DocumentDetailResponse,
    DocumentListResponse,
    DocumentResponse,
)
from app.database.dependencies import get_db
from app.ingestion.chunking.chunker import ChunkingConfig
from app.ingestion.extractors.base import DocumentExtractionError
from app.ingestion.services.document_query_service import (
    get_authorized_document,
    list_authorized_documents,
)
from app.ingestion.services.document_service import (
    DuplicateDocumentError,
    persist_authorized_document,
)
from app.ingestion.services.processing_service import (
    DocumentProcessingError,
    process_document,
)
from app.ingestion.services.storage import (
    InvalidUploadError,
    UploadTooLargeError,
    store_upload,
)
from app.security.document_access import (
    DocumentAccessDeniedError,
    DocumentAccessMode,
    DocumentAccessService,
    DocumentAccessUnavailableError,
)
from app.security.identity import SessionPrincipal
from app.security.upload_authorization import destination_group
from app.vector_store.indexing import (
    IndexingError,
    index_authorized_document,
    index_document,
)

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/documents",
    tags=["Documents"],
)


def get_document_read_principal(request: Request) -> SessionPrincipal:
    """Accept identity established by the server-matched authorization guard."""
    principal = getattr(request.state, "principal", None)
    if not isinstance(principal, SessionPrincipal):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication is required.",
            headers={"Cache-Control": "no-store"},
        )
    return principal


def _document_read_failure(error: Exception) -> HTTPException:
    if isinstance(error, DocumentAccessDeniedError):
        return HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied.",
            headers={"Cache-Control": "no-store"},
        )
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Document authorization is temporarily unavailable.",
        headers={"Cache-Control": "no-store"},
    )


@router.get(
    "",
    response_model=DocumentListResponse,
    status_code=status.HTTP_200_OK,
)
def get_documents(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    principal: SessionPrincipal = Depends(get_document_read_principal),
    db: Session = Depends(get_db),
) -> DocumentListResponse:
    """Return only documents in the authenticated principal's read scope."""
    try:
        documents, total = list_authorized_documents(
            db, principal, limit=limit, offset=offset
        )
    except (DocumentAccessDeniedError, DocumentAccessUnavailableError) as exc:
        raise _document_read_failure(exc) from None

    return DocumentListResponse(
        items=[DocumentResponse.model_validate(item) for item in documents],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{document_id}",
    response_model=DocumentDetailResponse,
    status_code=status.HTTP_200_OK,
)
def get_document_detail(
    document_id: UUID,
    principal: SessionPrincipal = Depends(get_document_read_principal),
    db: Session = Depends(get_db),
) -> DocumentDetailResponse:
    """Return allowlisted metadata only within the principal's read scope."""
    try:
        document = get_authorized_document(db, principal, document_id)
    except (DocumentAccessDeniedError, DocumentAccessUnavailableError) as exc:
        raise _document_read_failure(exc) from None

    if document is None:
        # Do not reveal whether an inaccessible document exists.
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )

    return DocumentDetailResponse.model_validate(document)


def get_document_upload_principal(request: Request) -> SessionPrincipal:
    """Only accept a server-established contributor identity."""
    principal = get_document_read_principal(request)
    if principal.role != "contributor":
        raise _document_read_failure(DocumentAccessDeniedError())
    return principal


def _require_upload_write(
    db: Session, principal: SessionPrincipal, group_id: UUID
) -> None:
    try:
        DocumentAccessService(db, principal).require_group_write(group_id)
    except (DocumentAccessDeniedError, DocumentAccessUnavailableError) as exc:
        raise _document_read_failure(exc) from None
    finally:
        # Do not hold a permission transaction open while writing the file.
        db.rollback()


def _require_upload_read(
    db: Session, principal: SessionPrincipal, document_id: UUID
) -> None:
    """Do not disclose metadata if access changed after upload admission."""
    try:
        access = DocumentAccessService(db, principal)
        if not access.can_access_document(document_id, DocumentAccessMode.READ):
            raise DocumentAccessDeniedError()
    except (DocumentAccessDeniedError, DocumentAccessUnavailableError) as exc:
        raise _document_read_failure(exc) from None


@router.post(
    "",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    principal: SessionPrincipal = Depends(get_document_upload_principal),
    db: Session = Depends(get_db),
) -> DocumentResponse:
    """Accept a file only for one explicitly authorized destination group."""
    group_id = destination_group(request)
    # The production guard already authorized before body parsing. Recheck
    # here in case access changed while the multipart body was received.
    _require_upload_write(db, principal, group_id)
    # The file body is already parsed. Refuse duplicate or extra form fields,
    # including a second ownership selector supplied in the body.
    form = await request.form()
    if [key for key, _ in form.multi_items()] != ["file"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Exactly one file field is required.",
        )

    try:
        stored_file = await store_upload(file)

    except UploadTooLargeError as exc:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=str(exc),
        ) from exc

    except InvalidUploadError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    original_filename = Path(file.filename or "").name

    try:
        document = persist_authorized_document(
            db=db,
            original_filename=original_filename,
            stored_file=stored_file,
            group_id=group_id,
            principal=principal,
        )

    except (DocumentAccessDeniedError, DocumentAccessUnavailableError) as exc:
        raise _document_read_failure(exc) from None

    except DuplicateDocumentError:
        _require_upload_write(db, principal, group_id)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A document with identical content already exists.",
        ) from None

    except SQLAlchemyError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Document upload is temporarily unavailable.",
        ) from None

    try:
        chunks = process_document(
            db=db,
            document_id=document.id,
            chunking_config=ChunkingConfig(strategy="section_aware"),
        )

    except (DocumentExtractionError, DocumentProcessingError) as exc:
        logger.error(
            "Document processing failed.",
            extra={
                "event": "document_processing_failed",
                "stage": "document_processing",
                "document_id": str(document.id),
                "exception_type": type(exc).__name__,
            },
        )

        _require_upload_read(db, principal, document.id)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "message": "Document was uploaded but processing failed.",
                "document_id": str(document.id),
                "error": "The document could not be processed. Please try again.",
            },
        ) from exc

    try:
        index_document(
            db=db,
            document_id=document.id,
        )

    except IndexingError as exc:
        logger.error(
            "Document indexing failed.",
            extra={
                "event": "document_indexing_failed",
                "stage": "document_indexing",
                "document_id": str(document.id),
                "exception_type": type(exc).__name__,
            },
        )

        # Processing succeeded, but vector indexing failed.
        # index_document() records indexing_status="failed".

    _require_upload_read(db, principal, document.id)
    response = DocumentResponse.model_validate(document)

    return response.model_copy(update={"chunk_count": len(chunks)})


def _index_document_not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Document not found.",
        headers={"Cache-Control": "no-store"},
    )


def _authorized_index_metadata(
    db: Session, principal: SessionPrincipal, document_id: UUID
) -> dict[str, object]:
    """Read the final response from a freshly authorized, allowlisted query."""
    try:
        metadata = get_authorized_document(db, principal, document_id)
    except DocumentAccessDeniedError:
        raise _index_document_not_found() from None
    except DocumentAccessUnavailableError as exc:
        raise _document_read_failure(exc) from None
    if metadata is None:
        raise _index_document_not_found()
    return metadata


@router.post(
    "/{document_id}/index",
    response_model=DocumentResponse,
    status_code=status.HTTP_200_OK,
)
def retry_document_indexing(
    document_id: UUID,
    principal: SessionPrincipal = Depends(get_document_upload_principal),
    db: Session = Depends(get_db),
) -> DocumentResponse:
    """Retry indexing only within the contributor's current write scope."""
    try:
        index_authorized_document(
            db=db,
            document_id=document_id,
            principal=principal,
        )
    except DocumentAccessDeniedError:
        # Missing, unassigned, read-only and inaccessible documents have the
        # same response, with no indexing/status information.
        raise _index_document_not_found() from None
    except DocumentAccessUnavailableError as exc:
        raise _document_read_failure(exc) from None
    except IndexingError as exc:
        logger.error(
            "Document indexing retry failed.",
            extra={
                "event": "document_indexing_retry_failed",
                "stage": "document_indexing_retry",
                "document_id": str(document_id),
                "exception_type": type(exc).__name__,
            },
        )
        # The operation may have been admitted before a grant was revoked.
        # Do not reveal its outcome if the caller can no longer read the doc.
        _authorized_index_metadata(db, principal, document_id)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Document indexing failed. Please try again later.",
        ) from None

    metadata = _authorized_index_metadata(db, principal, document_id)
    return DocumentResponse.model_validate(metadata)
