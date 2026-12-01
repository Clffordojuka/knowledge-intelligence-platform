
from collections.abc import Sequence
from dataclasses import dataclass

from app.generation.schemas import (
    Citation,
    GenerationEvidence,
    GenerationOutput,
    GenerationRequest,
)
from app.retrieval.context_assembly import AssembledContext


class CitationConstructionError(ValueError):
    """Raised when assembled context cannot produce valid citation evidence."""


class CitationValidationError(ValueError):
    """Raised when generated citations do not match supplied evidence."""


@dataclass(frozen=True, slots=True)
class CitationBundle:
    """Generation input and its corresponding source citation registry."""

    request: GenerationRequest
    citations: tuple[Citation, ...]


def build_citation_bundle(
    question: str,
    assembled_context: AssembledContext,
) -> CitationBundle:
    """Create generation evidence and citations from included context sources."""

    if not isinstance(question, str) or not question.strip():
        raise CitationConstructionError("question must be a non-empty string.")

    if not isinstance(assembled_context, AssembledContext):
        raise CitationConstructionError(
            "assembled_context must be an AssembledContext instance."
        )

    evidence_items: list[GenerationEvidence] = []
    citations: list[Citation] = []

    for source in assembled_context.sources:
        if source.included_characters <= 0:
            continue

        evidence_text = source.evidence

        if not isinstance(evidence_text, str) or not evidence_text.strip():
            raise CitationConstructionError(
                "Included context sources must contain non-empty evidence."
            )

        if len(evidence_text) != source.included_characters:
            raise CitationConstructionError(
                "Source evidence length does not match included_characters."
            )

        citation_id = f"C{len(citations) + 1}"

        evidence_items.append(
            GenerationEvidence(
                citation_id=citation_id,
                text=evidence_text,
            )
        )

        citations.append(
            Citation(
                citation_id=citation_id,
                document_id=source.document_id,
                filename=source.filename,
                section_title=source.section_title,
                page_start=source.page_start,
                page_end=source.page_end,
                chunk_ids=(source.chunk_id,),
                evidence=evidence_text,
            )
        )

    if not evidence_items:
        raise CitationConstructionError(
            "No included evidence is available for generation."
        )

    request = GenerationRequest(
        question=question.strip(),
        evidence=tuple(evidence_items),
    )

    return CitationBundle(
        request=request,
        citations=tuple(citations),
    )


def validate_generation_citations(
    output: GenerationOutput,
    available_citations: Sequence[Citation],
) -> tuple[Citation, ...]:
    """Validate generated citation IDs and return citations in answer order."""

    if not isinstance(output, GenerationOutput):
        raise CitationValidationError(
            "output must be a GenerationOutput instance."
        )

    if not isinstance(available_citations, (list, tuple)):
        raise CitationValidationError(
            "available_citations must be a list or tuple."
        )

    citation_registry: dict[str, Citation] = {}

    for citation in available_citations:
        if not isinstance(citation, Citation):
            raise CitationValidationError(
                "available_citations contains an invalid citation."
            )

        citation_id = citation.citation_id

        if citation_id in citation_registry:
            raise CitationValidationError(
                f"Duplicate citation ID in registry: {citation_id}."
            )

        citation_registry[citation_id] = citation

    if output.insufficient_evidence:
        if output.citation_ids:
            raise CitationValidationError(
                "Insufficient-evidence responses cannot contain citations."
            )
        return ()

    if not output.citation_ids:
        raise CitationValidationError(
            "An answered response must reference at least one citation."
        )

    unknown_ids = [
        citation_id
        for citation_id in output.citation_ids
        if citation_id not in citation_registry
    ]

    if unknown_ids:
        raise CitationValidationError(
            "Generated output contains unknown citation IDs: "
            + ", ".join(unknown_ids)
        )

    return tuple(
        citation_registry[citation_id]
        for citation_id in output.citation_ids
    )
