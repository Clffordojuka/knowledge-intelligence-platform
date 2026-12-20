from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class DocumentResponse(BaseModel):
    """Public response representation of an ingested document."""

    id: UUID
    filename: str
    content_type: str
    file_size_bytes: int
    status: str
    indexing_status: str
    created_at: datetime
    chunk_count: int = 0

    model_config = ConfigDict(from_attributes=True)


class DocumentListResponse(BaseModel):
    """Paginated collection of document metadata."""

    items: list[DocumentResponse]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0)


class DocumentDetailResponse(DocumentResponse):
    """Detailed public representation of an ingested document."""

    updated_at: datetime
    page_count: int | None
    extracted_char_count: int | None
