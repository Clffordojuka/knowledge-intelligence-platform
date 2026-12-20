import logging
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.api.schemas.documents import (
    DocumentDetailResponse,
    DocumentListResponse,
    DocumentResponse,
)
from app.database.dependencies import get_db
from app.database.models import Document
from app.ingestion.chunking.chunker import ChunkingConfig
from app.ingestion.extractors.base import DocumentExtractionError
from app.ingestion.services.document_query_service import (
    get_document_with_chunk_count,
    list_documents,
)
from app.ingestion.services.document_service import (
    DuplicateDocumentError,
    persist_document,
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
from app.vector_store.indexing import IndexingError, index_document

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/documents",
    tags=["Documents"],
)


@router.get(
    "",
    response_model=DocumentListResponse,
    status_code=status.HTTP_200_OK,
)
def get_documents(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> DocumentListResponse:
    """Return a paginated list of uploaded documents."""

    documents, total = list_documents(
        db,
        limit=limit,
        offset=offset,
    )

    items = [
        DocumentResponse.model_validate(document).model_copy(
            update={"chunk_count": chunk_count}
        )
        for document, chunk_count in documents
    ]

    return DocumentListResponse(
        items=items,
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
    db: Session = Depends(get_db),
) -> DocumentDetailResponse:
    """Return public metadata for a single document."""

    result = get_document_with_chunk_count(
        db,
        document_id,
    )

    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )

    document, chunk_count = result

    return DocumentDetailResponse.model_validate(document).model_copy(
        update={"chunk_count": chunk_count}
    )


@router.post(
    "",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> DocumentResponse:
    """Upload, process, and index a PDF or TXT document."""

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
        document = persist_document(
            db=db,
            original_filename=original_filename,
            stored_file=stored_file,
        )

    except DuplicateDocumentError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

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

    response = DocumentResponse.model_validate(document)

    return response.model_copy(update={"chunk_count": len(chunks)})


@router.post(
    "/{document_id}/index",
    response_model=DocumentResponse,
    status_code=status.HTTP_200_OK,
)
def retry_document_indexing(
    document_id: UUID,
    db: Session = Depends(get_db),
) -> DocumentResponse:
    """Retry vector indexing for an already processed document."""

    document = db.get(Document, document_id)

    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )

    try:
        result = index_document(
            db=db,
            document_id=document_id,
        )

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

        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Document indexing failed. Please try again later.",
        ) from exc

    response = DocumentResponse.model_validate(document)

    return response.model_copy(update={"chunk_count": result.indexed_chunks})
