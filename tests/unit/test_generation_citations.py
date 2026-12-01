
from uuid import UUID

import pytest

from app.generation.citations import (
    CitationBundle,
    CitationConstructionError,
    CitationValidationError,
    build_citation_bundle,
    validate_generation_citations,
)
from app.generation.schemas import GenerationOutput
from app.retrieval.context_assembly import (
    AssembledContext,
    ContextSource,
)


@pytest.fixture
def assembled_context() -> AssembledContext:
    document_id = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")

    evidence_one = (
        "A borrower must provide a valid national identity document."
    )
    evidence_two = "Proof of income must also be submitted."

    source_one = ContextSource(
        chunk_id=UUID("11111111-1111-1111-1111-111111111111"),
        document_id=document_id,
        filename="credit_policy.txt",
        section_title="Identity Verification",
        chunk_index=0,
        page_start=1,
        page_end=1,
        retrieval_ranks=(1,),
        primary_retrieval_ranks=(1,),
        evidence=evidence_one,
        included_characters=len(evidence_one),
        removed_overlap_characters=0,
        truncated=False,
    )

    source_two = ContextSource(
        chunk_id=UUID("22222222-2222-2222-2222-222222222222"),
        document_id=document_id,
        filename="credit_policy.txt",
        section_title="Income Verification",
        chunk_index=1,
        page_start=2,
        page_end=2,
        retrieval_ranks=(2,),
        primary_retrieval_ranks=(2,),
        evidence=evidence_two,
        included_characters=len(evidence_two),
        removed_overlap_characters=0,
        truncated=False,
    )

    included_characters = len(evidence_one) + len(evidence_two)

    content = (
        "Document: credit_policy.txt\n"
        "Section: Identity Verification\n"
        f"{evidence_one}\n\n"
        "Document: credit_policy.txt\n"
        "Section: Income Verification\n"
        f"{evidence_two}"
    )

    return AssembledContext(
        content=content,
        sources=(source_one, source_two),
        max_context_chars=1000,
        total_source_characters=included_characters,
        included_content_characters=included_characters,
        separator_and_label_characters=len(content) - included_characters,
        duplicate_chunk_count=0,
        removed_overlap_characters=0,
        unique_chunk_count=2,
        included_chunk_count=2,
        truncated=False,
    )


@pytest.fixture
def citation_bundle(
    assembled_context: AssembledContext,
) -> CitationBundle:
    return build_citation_bundle(
        "What documents must a borrower provide?",
        assembled_context,
    )


def test_builds_generation_request_and_citations(
    citation_bundle: CitationBundle,
) -> None:
    assert len(citation_bundle.request.evidence) == 2
    assert len(citation_bundle.citations) == 2
    assert citation_bundle.request.question == (
        "What documents must a borrower provide?"
    )


def test_assigns_sequential_citation_ids(
    citation_bundle: CitationBundle,
) -> None:
    assert [
        item.citation_id for item in citation_bundle.request.evidence
    ] == ["C1", "C2"]

    assert [
        item.citation_id for item in citation_bundle.citations
    ] == ["C1", "C2"]


def test_preserves_evidence_text_exactly(
    citation_bundle: CitationBundle,
) -> None:
    request_evidence = [
        item.text for item in citation_bundle.request.evidence
    ]
    citation_evidence = [
        item.evidence for item in citation_bundle.citations
    ]

    assert request_evidence == citation_evidence


def test_preserves_document_and_chunk_provenance(
    citation_bundle: CitationBundle,
) -> None:
    first = citation_bundle.citations[0]

    assert first.filename == "credit_policy.txt"
    assert first.section_title == "Identity Verification"
    assert first.page_start == 1
    assert first.page_end == 1
    assert first.chunk_ids == (
        UUID("11111111-1111-1111-1111-111111111111"),
    )


def test_rejects_empty_question(
    assembled_context: AssembledContext,
) -> None:
    with pytest.raises(
        CitationConstructionError,
        match="question must be a non-empty string",
    ):
        build_citation_bundle("  ", assembled_context)


def test_rejects_invalid_context_type() -> None:
    with pytest.raises(
        CitationConstructionError,
        match="AssembledContext instance",
    ):
        build_citation_bundle("A question", object())  # type: ignore[arg-type]


def test_rejects_context_without_included_evidence() -> None:
    context = AssembledContext(
        content="",
        sources=(),
        max_context_chars=1000,
        total_source_characters=0,
        included_content_characters=0,
        separator_and_label_characters=0,
        duplicate_chunk_count=0,
        removed_overlap_characters=0,
        unique_chunk_count=0,
        included_chunk_count=0,
        truncated=False,
    )

    with pytest.raises(
        CitationConstructionError,
        match="No included evidence",
    ):
        build_citation_bundle("A question", context)


def test_rejects_inconsistent_evidence_length(
    assembled_context: AssembledContext,
) -> None:
    source = assembled_context.sources[0]

    invalid_source = ContextSource(
        chunk_id=source.chunk_id,
        document_id=source.document_id,
        filename=source.filename,
        section_title=source.section_title,
        chunk_index=source.chunk_index,
        page_start=source.page_start,
        page_end=source.page_end,
        retrieval_ranks=source.retrieval_ranks,
        primary_retrieval_ranks=source.primary_retrieval_ranks,
        evidence="Short evidence",
        included_characters=source.included_characters,
        removed_overlap_characters=source.removed_overlap_characters,
        truncated=source.truncated,
    )

    invalid_context = AssembledContext(
        content="Short evidence",
        sources=(invalid_source,),
        max_context_chars=1000,
        total_source_characters=source.included_characters,
        included_content_characters=source.included_characters,
        separator_and_label_characters=0,
        duplicate_chunk_count=0,
        removed_overlap_characters=0,
        unique_chunk_count=1,
        included_chunk_count=1,
        truncated=False,
    )

    with pytest.raises(
        CitationConstructionError,
        match="length does not match",
    ):
        build_citation_bundle("A question", invalid_context)


def test_validates_and_returns_referenced_citations(
    citation_bundle: CitationBundle,
) -> None:
    output = GenerationOutput(
        answer="The borrower must provide identity and income documents.",
        citation_ids=("C1", "C2"),
        insufficient_evidence=False,
    )

    citations = validate_generation_citations(
        output,
        citation_bundle.citations,
    )

    assert citations == citation_bundle.citations


def test_returns_citations_in_model_reference_order(
    citation_bundle: CitationBundle,
) -> None:
    output = GenerationOutput(
        answer="Proof of income is required.",
        citation_ids=("C2",),
        insufficient_evidence=False,
    )

    citations = validate_generation_citations(
        output,
        citation_bundle.citations,
    )

    assert len(citations) == 1
    assert citations[0].citation_id == "C2"


def test_rejects_unknown_citation_id(
    citation_bundle: CitationBundle,
) -> None:
    output = GenerationOutput(
        answer="A borrower must provide a passport.",
        citation_ids=("C99",),
        insufficient_evidence=False,
    )

    with pytest.raises(
        CitationValidationError,
        match="unknown citation IDs",
    ):
        validate_generation_citations(
            output,
            citation_bundle.citations,
        )


def test_rejects_answer_without_citations(
    citation_bundle: CitationBundle,
) -> None:
    output = GenerationOutput(
        answer="The borrower must provide identification.",
        citation_ids=(),
        insufficient_evidence=False,
    )

    with pytest.raises(
        CitationValidationError,
        match="must reference at least one citation",
    ):
        validate_generation_citations(
            output,
            citation_bundle.citations,
        )


def test_accepts_insufficient_evidence_without_citations(
    citation_bundle: CitationBundle,
) -> None:
    output = GenerationOutput(
        answer="The supplied documents do not contain enough information.",
        citation_ids=(),
        insufficient_evidence=True,
    )

    citations = validate_generation_citations(
        output,
        citation_bundle.citations,
    )

    assert citations == ()


def test_rejects_invalid_output_type(
    citation_bundle: CitationBundle,
) -> None:
    with pytest.raises(
        CitationValidationError,
        match="GenerationOutput instance",
    ):
        validate_generation_citations(
            {"answer": "Invalid"},
            citation_bundle.citations,  # type: ignore[arg-type]
        )


def test_rejects_duplicate_citation_registry_ids(
    citation_bundle: CitationBundle,
) -> None:
    duplicate_registry = (
        citation_bundle.citations[0],
        citation_bundle.citations[0],
    )

    output = GenerationOutput(
        answer="The borrower must provide identification.",
        citation_ids=("C1",),
        insufficient_evidence=False,
    )

    with pytest.raises(
        CitationValidationError,
        match="Duplicate citation ID",
    ):
        validate_generation_citations(output, duplicate_registry)


def test_rejects_invalid_registry_entry(
    citation_bundle: CitationBundle,
) -> None:
    output = GenerationOutput(
        answer="The borrower must provide identification.",
        citation_ids=("C1",),
        insufficient_evidence=False,
    )

    with pytest.raises(
        CitationValidationError,
        match="invalid citation",
    ):
        validate_generation_citations(
            output,
            (object(),),  # type: ignore[arg-type]
        )