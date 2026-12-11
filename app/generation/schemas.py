from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.generation.pricing import GenerationCostEstimate
from app.generation.usage import GenerationUsage

CitationId = str


class GenerationEvidence(BaseModel):
    """A source passage made available to the generation provider."""

    citation_id: CitationId = Field(pattern=r"^C[1-9][0-9]*$")
    text: str = Field(min_length=1)


class GenerationRequest(BaseModel):
    """Input contract shared by all generation providers."""

    question: str = Field(min_length=1)
    evidence: tuple[GenerationEvidence, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_citation_ids(self):
        citation_ids = [item.citation_id for item in self.evidence]

        if len(citation_ids) != len(set(citation_ids)):
            raise ValueError("Evidence citation IDs must be unique.")

        return self


class GenerationOutput(BaseModel):
    """Structured output expected from a generation provider."""

    answer: str = Field(min_length=1)
    citation_ids: tuple[CitationId, ...] = ()
    insufficient_evidence: bool = False
    usage: GenerationUsage | None = None
    cost_estimate: GenerationCostEstimate | None = None

    @model_validator(mode="after")
    def validate_output(self):
        if not self.answer.strip():
            raise ValueError("The generated answer cannot be blank.")

        if len(self.citation_ids) != len(set(self.citation_ids)):
            raise ValueError("Citation IDs in the answer must be unique.")

        for citation_id in self.citation_ids:
            if not isinstance(citation_id, str) or not (
                citation_id.startswith("C")
                and citation_id[1:].isdigit()
                and int(citation_id[1:]) > 0
            ):
                raise ValueError(f"Invalid citation ID: {citation_id}")

        if self.insufficient_evidence and self.citation_ids:
            raise ValueError(
                "An insufficient-evidence response cannot claim citations."
            )

        return self


class Citation(BaseModel):
    """Application-verified citation resolved from an evidence source."""

    citation_id: CitationId
    document_id: UUID
    filename: str
    section_title: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    chunk_ids: tuple[UUID, ...]
    evidence: str = Field(min_length=1)

    model_config = ConfigDict(from_attributes=True)


class QuestionAnswerResponse(BaseModel):
    """Public API response for a grounded question-answer request."""

    question: str
    answer: str
    status: Literal["answered", "insufficient_evidence"]
    citations: tuple[Citation, ...] = ()

    @model_validator(mode="after")
    def validate_response(self):
        if not self.question.strip():
            raise ValueError("The question cannot be blank.")

        if not self.answer.strip():
            raise ValueError("The answer cannot be blank.")

        if self.status == "answered" and not self.citations:
            raise ValueError("An answered response must contain citations.")

        if self.status == "insufficient_evidence" and self.citations:
            raise ValueError(
                "An insufficient-evidence response cannot contain citations."
            )

        citation_ids = [citation.citation_id for citation in self.citations]

        if len(citation_ids) != len(set(citation_ids)):
            raise ValueError("Response citation IDs must be unique.")

        return self
