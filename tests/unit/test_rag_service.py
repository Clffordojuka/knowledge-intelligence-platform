import asyncio
import logging
from uuid import UUID

import pytest

from app.core.request_context import reset_correlation_id, set_correlation_id
from app.generation.pricing import GenerationCostEstimate
from app.generation.rag_service import (
    INSUFFICIENT_EVIDENCE_ANSWER,
    RAGService,
    RAGServiceError,
)
from app.generation.schemas import (
    GenerationOutput,
    QuestionAnswerResponse,
)
from app.generation.usage import GenerationUsage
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

EVIDENCE = "A borrower must provide a valid national identity document."

RAG_LOGGER = "app.generation.rag_service"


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

    content = f"Document: credit_policy.txt\nSection: Identity Verification\n{EVIDENCE}"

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
        self.diagnostics = []

    async def generate(self, request, *, diagnostics=None):
        self.requests.append(request)
        self.diagnostics.append(diagnostics)

        # Yield control so concurrent requests can interleave.
        await asyncio.sleep(0)

        if diagnostics is not None:
            diagnostics.provider_call_ms = 7.5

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


def get_completion_records(caplog):
    return [
        record
        for record in caplog.records
        if getattr(record, "event", None) == "rag_request_completed"
    ]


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

    response = asyncio.run(service.answer(f"  {QUESTION}  "))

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
    document_ids = (UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"),)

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

    service, _, generation_service = make_service(result_without_evidence)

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


def test_logs_one_successful_completion_with_stage_timings(
    retrieval_result: RetrievalPipelineResult,
    caplog,
) -> None:
    correlation_id = "rag-success-request-123"
    output = GenerationOutput(
        answer="A valid national identity document is required.",
        citation_ids=("C1",),
    )
    service, _, _ = make_service(retrieval_result, output)

    token = set_correlation_id(correlation_id)
    try:
        with caplog.at_level(logging.INFO, logger=RAG_LOGGER):
            response = asyncio.run(service.answer(QUESTION))
    finally:
        reset_correlation_id(token)

    records = get_completion_records(caplog)

    assert response.status == "answered"
    assert len(records) == 1

    record = records[0]
    assert record.levelno == logging.INFO
    assert record.status == "success"
    assert record.outcome == "answered"
    assert record.correlation_id == correlation_id
    assert record.retrieval_ms == 10.0
    assert record.retrieval_pipeline_ms == 13.0
    assert record.expansion_ms == 2.0
    assert record.assembly_ms == 1.0
    assert record.selection_ms == 0.0
    assert record.provider_call_ms == 7.5
    assert record.generation_ms is not None
    assert record.citation_construction_ms is not None
    assert record.citation_validation_ms is not None
    assert record.response_construction_ms is not None
    assert record.retrieval_execution_ms is not None
    assert record.total_ms is not None
    assert record.failed_stage is None
    assert record.exception_type is None

    # Questions and generated answers must never be included in RAG events.
    assert QUESTION not in caplog.text
    assert output.answer not in caplog.text


def test_logs_insufficient_evidence_completion(
    retrieval_result: RetrievalPipelineResult,
    caplog,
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
    service, _, _ = make_service(empty_result)

    with caplog.at_level(logging.INFO, logger=RAG_LOGGER):
        response = asyncio.run(service.answer(QUESTION))

    records = get_completion_records(caplog)

    assert response.status == "insufficient_evidence"
    assert len(records) == 1
    assert records[0].levelno == logging.INFO
    assert records[0].status == "success"
    assert records[0].outcome == "insufficient_evidence"
    assert records[0].insufficient_evidence_reason == "no_retrieved_chunks"
    assert records[0].failed_stage is None
    assert records[0].llm_model is None
    assert records[0].input_tokens is None
    assert records[0].output_tokens is None
    assert records[0].estimated_cost_usd is None
    assert records[0].cost_estimate_status is None


def test_logs_generation_abstention_as_insufficient_evidence(
    retrieval_result: RetrievalPipelineResult,
    caplog,
) -> None:
    output = GenerationOutput(
        answer="The available evidence is insufficient.",
        citation_ids=(),
        insufficient_evidence=True,
    )
    service, _, _ = make_service(retrieval_result, output)

    with caplog.at_level(logging.INFO, logger=RAG_LOGGER):
        response = asyncio.run(service.answer(QUESTION))

    records = get_completion_records(caplog)

    assert response.status == "insufficient_evidence"
    assert len(records) == 1
    assert records[0].outcome == "insufficient_evidence"
    assert records[0].insufficient_evidence_reason == "generation_abstention"
    assert records[0].levelno == logging.INFO


def test_logs_one_safe_failure_event(
    caplog,
) -> None:
    correlation_id = "rag-failure-request-456"
    service, _, _ = make_service(
        retrieval_result=None,
        retrieval_error=RetrievalPipelineError(
            "retrieval",
            "Sensitive internal search detail.",
        ),
    )

    token = set_correlation_id(correlation_id)
    try:
        with caplog.at_level(logging.ERROR, logger=RAG_LOGGER):
            with pytest.raises(RAGServiceError):
                asyncio.run(service.answer(QUESTION))
    finally:
        reset_correlation_id(token)

    records = get_completion_records(caplog)

    assert len(records) == 1
    record = records[0]
    assert record.levelno == logging.ERROR
    assert record.status == "error"
    assert record.outcome == "failed"
    assert record.failed_stage == "retrieval"
    assert record.exception_type == "RAGServiceError"
    assert record.correlation_id == correlation_id
    assert record.total_ms is not None

    # Request text and exception details must not leak into the event.
    assert QUESTION not in caplog.text
    assert "Sensitive internal search detail." not in caplog.text


def test_logs_failure_when_question_validation_fails(
    caplog,
) -> None:
    service, _, _ = make_service(retrieval_result=None)

    with caplog.at_level(logging.ERROR, logger=RAG_LOGGER):
        with pytest.raises(ValueError):
            asyncio.run(service.answer(" "))

    records = get_completion_records(caplog)

    assert len(records) == 1
    assert records[0].outcome == "failed"
    assert records[0].failed_stage == "validation"
    assert records[0].exception_type == "ValueError"
    assert records[0].retrieval_execution_ms is None


def test_concurrent_requests_use_independent_diagnostics(
    retrieval_result: RetrievalPipelineResult,
    caplog,
) -> None:
    output = GenerationOutput(
        answer="A valid national identity document is required.",
        citation_ids=("C1",),
    )
    service, _, generation_service = make_service(retrieval_result, output)

    async def run_concurrent_requests():
        return await asyncio.gather(
            service.answer("First independent question?"),
            service.answer("Second independent question?"),
        )

    with caplog.at_level(logging.INFO, logger=RAG_LOGGER):
        responses = asyncio.run(run_concurrent_requests())

    records = get_completion_records(caplog)
    diagnostics = generation_service.diagnostics

    assert len(responses) == 2
    assert all(response.status == "answered" for response in responses)
    assert len(records) == 2
    assert len(diagnostics) == 2
    assert diagnostics[0] is not diagnostics[1]
    assert all(item.provider_call_ms == 7.5 for item in diagnostics)
    assert all(record.outcome == "answered" for record in records)


def test_logs_provider_usage_and_cost_estimate(
    retrieval_result: RetrievalPipelineResult,
    caplog,
) -> None:
    usage = GenerationUsage(
        model="gpt-6-luna",
        service_tier="default",
        input_tokens=100,
        output_tokens=20,
        total_tokens=120,
        cached_input_tokens=10,
        cache_write_tokens=0,
        reasoning_tokens=5,
    )
    cost_estimate = GenerationCostEstimate(
        estimated_cost_usd="0.000140",
        pricing_model="gpt-6-luna",
        pricing_profile="default",
        status="estimated",
    )
    output = GenerationOutput(
        answer="A valid national identity document is required.",
        citation_ids=("C1",),
        usage=usage,
        cost_estimate=cost_estimate,
    )
    service, _, _ = make_service(retrieval_result, output)

    with caplog.at_level(logging.INFO, logger=RAG_LOGGER):
        response = asyncio.run(service.answer(QUESTION))

    records = get_completion_records(caplog)

    assert response.status == "answered"
    assert len(records) == 1

    record = records[0]
    assert record.llm_model == "gpt-6-luna"
    assert record.llm_service_tier == "default"
    assert record.input_tokens == 100
    assert record.output_tokens == 20
    assert record.total_tokens == 120
    assert record.cached_input_tokens == 10
    assert record.cache_write_tokens == 0
    assert record.reasoning_tokens == 5
    assert record.pricing_model == "gpt-6-luna"
    assert record.pricing_profile == "default"
    assert record.estimated_cost_usd == "0.000140"
    assert record.cost_estimate_status == "estimated"


def test_generation_failure_does_not_log_fabricated_usage_or_cost(
    retrieval_result: RetrievalPipelineResult,
    caplog,
) -> None:
    from app.generation.service import GenerationServiceError

    service, _, _ = make_service(
        retrieval_result,
        generation_error=GenerationServiceError("Sensitive provider detail."),
    )

    with caplog.at_level(logging.ERROR, logger=RAG_LOGGER):
        with pytest.raises(RAGServiceError):
            asyncio.run(service.answer(QUESTION))

    records = get_completion_records(caplog)

    assert len(records) == 1
    record = records[0]
    assert record.outcome == "failed"
    assert record.failed_stage == "generation"

    assert record.llm_model is None
    assert record.llm_service_tier is None
    assert record.input_tokens is None
    assert record.output_tokens is None
    assert record.total_tokens is None
    assert record.cached_input_tokens is None
    assert record.cache_write_tokens is None
    assert record.reasoning_tokens is None
    assert record.estimated_cost_usd is None
    assert record.cost_estimate_status is None

    assert "Sensitive provider detail." not in caplog.text
