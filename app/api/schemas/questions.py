from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class QuestionRequest(BaseModel):
    """Request body for asking a question about uploaded documents."""

    question: str = Field(min_length=1, max_length=4000)
    document_id: UUID | None = None
    document_ids: tuple[UUID, ...] | None = None

    @model_validator(mode="after")
    def validate_request(self):
        if not self.question.strip():
            raise ValueError("question must not be blank.")

        if self.document_id is not None and self.document_ids is not None:
            raise ValueError(
                "Provide document_id or document_ids, not both."
            )

        if self.document_ids is not None:
            if not self.document_ids:
                raise ValueError("document_ids must not be empty.")

            if len(self.document_ids) != len(set(self.document_ids)):
                raise ValueError("document_ids must not contain duplicates.")

        return self