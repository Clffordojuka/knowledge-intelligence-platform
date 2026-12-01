
import asyncio
from uuid import UUID

import pytest

from app.generation.rag_service import (
    INSUFFICIENT_EVIDENCE_ANSWER,
    RAGService,
    RAGServiceError,
)
from app.generation.schemas import (
    GenerationOutput,
    QuestionAnswerResponse,
)
from app.retrieval.context_assembly import (
    AssembledContext,
    ContextSource,
)
from app.retrieval.pipeline import (
    RetrievalPipelineError,
    RetrievalPipelineResult,
    RetrievalPipelineTimings,
)

QUESTION = "What documents must a borrower provide?"

EVIDENCE = (
    "A borrower must provide a valid national identity document."
)


@pytest.fixture
def assembled_context() -> AssembledContext:
    source = ContextSource(
        chunk_id=UUID("11111111-1111-1111-1111-111111111111"),
        document_id=UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"),
        filename="credit_policy.txt",
        section_title="Identity Verification",
        chunk_index=0,
        page_start=1,
        page_end=1,
        retrieval_ranks=(1,),
        primary_retrieval_ranks=(1,),
        evidence=EVIDENCE,
        included_characters=len(EVIDENCE),
        removed_overlap_characters=0,
        truncated=False,
    )

    content = (
        "Document: credit_policy.txt\n"
        "Section: Identity Verification\n"
        f"{EVIDENCE}"
    )

    return AssembledContext(
        content=content,
        sources=(source,),
        max_context_chars=1000,
        total_source_characters=len(EVIDENCE),
        included_content_characters=len(EVIDENCE),
        separator_and_label_characters=len(content) - len(EVIDENCE),
        duplicate_chunk_count=0,
        removed_overlap_characters=0,
        unique_chunk_count=1,
        included_chunk_count=1,
        truncated=False,
    )


@pytest.fixture
def retrieval_result(
    assembled_context: AssembledContext,
) -> RetrievalPipelineResult:
    return RetrievalPipelineResult(
        query=QUESTION,
        retrieved_chunks=[object()],
        expanded_contexts=(),
        assembled_context=assembled_context,
        timings=RetrievalPipelineTimings(
            retrieval_ms=10.0,
            expansion_ms=2.0,
            assembly_ms=1.0,
            total_ms=13.0,
        ),
    )


class FakeRetrievalRunner:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.calls = []

    def __call__(self, db, query, **kwargs):
        self.calls.append(
            {
                "db": db,
                "query": query,
                "kwargs": kwargs,
            }
        )

        if self.error is not None:
            raise self.error

        return self.result


class FakeGenerationService:
    def __init__(self, output=None, error=None):
        self.output = output
        self.error = error
        self.requests = []

    async def generate(self, request):
        self.requests.append(request)

        if self.error is not None:
            raise self.error

        return self.output


def make_service(
    retrieval_result,
    generation_output=None,
    *,
    retrieval_error=None,
    generation_error=None,
):
    retrieval_runner = FakeRetrievalRunner(
        result=retrieval_result,
        error=retrieval_error,
    )

    generation_service = FakeGenerationService(
        output=generation_output,
        error=generation_error,
    )

    service = RAGService(
        db=object(),
        generation_service=generation_service,
        retrieval_runner=retrieval_runner,
    )

    return service, retrieval_runner, generation_service


def test_returns_grounded_answer_with_validated_citation(
    retrieval_result: RetrievalPipelineResult,
) -> None:
    output = GenerationOutput(
        answer="A borrower must provide a valid national identity document.",
        citation_ids=("C1",),
        insufficient_evidence=False,
    )

    service, retrieval_runner, generation_service = make_service(
        retrieval_result,
        output,
    )

    response = asyncio.run(service.answer(QUESTION))

    assert isinstance(response, QuestionAnswerResponse)
    assert response.status == "answered"
    assert response.question == QUESTION
    assert response.answer == output.answer
    assert len(response.citations) == 1
    assert response.citations[0].citation_id == "C1"
    assert response.citations[0].filename == "credit_policy.txt"

    assert len(retrieval_runner.calls) == 1
    assert len(generation_service.requests) == 1


def test_trims_question_before_retrieval_and_generation(
    retrieval_result: RetrievalPipelineResult,
) -> None:
    output = GenerationOutput(
        answer="A valid national identity document is required.",
        citation_ids=("C1",),
    )

    service, retrieval_runner, generation_service = make_service(
        retrieval_result,
        output,
    )

    response = asyncio.run(
        service.answer(f"  {QUESTION}  ")
    )

    assert response.question == QUESTION
    assert retrieval_runner.calls[0]["query"] == QUESTION
    assert generation_service.requests[0].question == QUESTION


def test_passes_document_filters_to_retrieval(
    retrieval_result: RetrievalPipelineResult,
) -> None:
    output = GenerationOutput(
        answer="A valid national identity document is required.",
        citation_ids=("C1",),
    )

    service, retrieval_runner, _ = make_service(
        retrieval_result,
        output,
    )

    document_id = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
    document_ids = (
        UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"),
    )

    asyncio.run(
        service.answer(
            QUESTION,
            document_id=document_id,
            document_ids=document_ids,
        )
    )

    kwargs = retrieval_runner.calls[0]["kwargs"]

    assert kwargs["document_id"] == document_id
    assert kwargs["document_ids"] == document_ids


def test_returns_abstention_when_retrieval_finds_no_chunks(
    retrieval_result: RetrievalPipelineResult,
) -> None:
    empty_result = RetrievalPipelineResult(
        query=QUESTION,
        retrieved_chunks=[],
        expanded_contexts=(),
        assembled_context=AssembledContext(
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
        ),
        timings=retrieval_result.timings,
    )

    service, _, generation_service = make_service(empty_result)

    response = asyncio.run(service.answer(QUESTION))

    assert response.status == "insufficient_evidence"
    assert response.answer == INSUFFICIENT_EVIDENCE_ANSWER
    assert response.citations == ()
    assert generation_service.requests == []


def test_returns_abstention_when_context_has_no_included_evidence(
    retrieval_result: RetrievalPipelineResult,
) -> None:
    empty_context = AssembledContext(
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

    result_without_evidence = RetrievalPipelineResult(
        query=QUESTION,
        retrieved_chunks=[object()],
        expanded_contexts=(),
        assembled_context=empty_context,
        timings=retrieval_result.timings,
    )

    service, _, generation_service = make_service(
        result_without_evidence
    )

    response = asyncio.run(service.answer(QUESTION))

    assert response.status == "insufficient_evidence"
    assert response.citations == ()
    assert generation_service.requests == []


def test_preserves_provider_insufficient_evidence_response(
    retrieval_result: RetrievalPipelineResult,
) -> None:
    output = GenerationOutput(
        answer="The available evidence does not establish the requirement.",
        citation_ids=(),
        insufficient_evidence=True,
    )

    service, _, _ = make_service(retrieval_result, output)

    response = asyncio.run(service.answer(QUESTION))

    assert response.status == "insufficient_evidence"
    assert response.answer == output.answer
    assert response.citations == ()


def test_rejects_unknown_generated_citation(
    retrieval_result: RetrievalPipelineResult,
) -> None:
    output = GenerationOutput(
        answer="A borrower must provide a passport.",
        citation_ids=("C99",),
        insufficient_evidence=False,
    )

    service, _, _ = make_service(retrieval_result, output)

    with pytest.raises(RAGServiceError) as exc_info:
        asyncio.run(service.answer(QUESTION))

    assert exc_info.value.stage == "citation_validation"


def test_retrieval_pipeline_failure_is_wrapped() -> None:
    service, _, generation_service = make_service(
        retrieval_result=None,
        retrieval_error=RetrievalPipelineError(
            "retrieval",
            "Search failed.",
        ),
    )

    with pytest.raises(RAGServiceError) as exc_info:
        asyncio.run(service.answer(QUESTION))

    assert exc_info.value.stage == "retrieval"
    assert generation_service.requests == []


def test_generation_failure_is_wrapped(
    retrieval_result: RetrievalPipelineResult,
) -> None:
    from app.generation.service import GenerationServiceError

    service, _, _ = make_service(
        retrieval_result,
        generation_error=GenerationServiceError("Provider failed."),
    )

    with pytest.raises(RAGServiceError) as exc_info:
        asyncio.run(service.answer(QUESTION))

    assert exc_info.value.stage == "generation"


@pytest.mark.parametrize(
    "question",
    ["", "   ", None, 123],
)
def test_rejects_invalid_question(
    retrieval_result: RetrievalPipelineResult,
    question,
) -> None:
    output = GenerationOutput(
        answer="A valid national identity document is required.",
        citation_ids=("C1",),
    )

    service, retrieval_runner, generation_service = make_service(
        retrieval_result,
        output,
    )

    with pytest.raises(ValueError, match="non-empty string"):
        asyncio.run(service.answer(question))

    assert retrieval_runner.calls == []
    assert generation_service.requests == []


def test_rejects_invalid_retrieval_result_type() -> None:
    service, _, generation_service = make_service(
        retrieval_result=object(),
    )

    with pytest.raises(RAGServiceError) as exc_info:
        asyncio.run(service.answer(QUESTION))

    assert exc_info.value.stage == "retrieval"
    assert generation_service.requests == []
