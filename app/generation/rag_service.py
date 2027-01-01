
import logging
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from time import perf_counter
from typing import Literal
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.request_context import get_correlation_id
from app.generation.base import GenerationProviderNotConfiguredError
from app.generation.citations import (
    CitationConstructionError,
    CitationValidationError,
    build_citation_bundle,
    validate_generation_citations,
)
from app.generation.schemas import GenerationOutput, QuestionAnswerResponse
from app.generation.service import (
    GenerationCallDiagnostics,
    GenerationService,
    GenerationServiceError,
)
from app.retrieval.pipeline import (
    RetrievalPipelineConfig,
    RetrievalPipelineError,
    RetrievalPipelineResult,
    run_retrieval_pipeline,
)

logger = logging.getLogger(__name__)

RAGStage = Literal[
    "authorization",
    "transfer_policy",
    "validation",
    "retrieval",
    "citation_construction",
    "generation",
    "provider_unavailable",
    "citation_validation",
    "response",
]


@dataclass
class RAGRequestDiagnostics:
    """Request-local timing, usage, and outcome information for one RAG request."""

    retrieval_execution_ms: float | None = None
    retrieval_ms: float | None = None
    retrieval_pipeline_ms: float | None = None
    expansion_ms: float | None = None
    selection_ms: float | None = None
    assembly_ms: float | None = None
    citation_construction_ms: float | None = None
    generation_ms: float | None = None
    provider_call_ms: float | None = None
    citation_validation_ms: float | None = None
    response_construction_ms: float | None = None
    total_ms: float | None = None
    outcome: str = "failed"
    insufficient_evidence_reason: str | None = None
    failed_stage: str | None = None
    exception_type: str | None = None

    # Provider-reported token usage.
    llm_model: str | None = None
    llm_service_tier: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    cached_input_tokens: int | None = None
    cache_write_tokens: int | None = None
    cache_write_30m_tokens: int | None = None
    cache_write_12h_tokens: int | None = None
    reasoning_tokens: int | None = None

    # Configured pricing and estimated cost.
    pricing_model: str | None = None
    pricing_profile: str | None = None
    estimated_cost_usd: str | None = None
    cost_estimate_status: str | None = None


class RAGServiceError(RuntimeError):
    """Raised when the end-to-end RAG workflow fails."""

    def __init__(self, stage: RAGStage, message: str) -> None:
        super().__init__(message)
        self.stage = stage


RetrievalRunner = Callable[..., RetrievalPipelineResult]


INSUFFICIENT_EVIDENCE_ANSWER = (
    "The available documents do not contain sufficient information "
    "to answer this question."
)


class RAGService:
    """Coordinate retrieval, grounded generation, and citation validation."""

    def __init__(
        self,
        db: Session,
        generation_service: GenerationService,
        *,
        pipeline_config: RetrievalPipelineConfig | None = None,
        retrieval_runner: RetrievalRunner = run_retrieval_pipeline,
    ) -> None:
        if db is None:
            raise ValueError("db must be provided.")

        if not callable(getattr(generation_service, "generate", None)):
            raise ValueError(
                "generation_service must provide a callable generate method."
            )

        if not callable(retrieval_runner):
            raise ValueError("retrieval_runner must be callable.")

        if pipeline_config is not None and not isinstance(
            pipeline_config, RetrievalPipelineConfig
        ):
            raise ValueError(
                "pipeline_config must be a RetrievalPipelineConfig instance."
            )

        self._db = db
        self._generation_service = generation_service
        self._pipeline_config = pipeline_config
        self._retrieval_runner = retrieval_runner

    async def answer(
        self,
        question: str,
        *,
        document_id: UUID | None = None,
        document_ids: Sequence[UUID] | None = None,
    ) -> QuestionAnswerResponse:
        """Answer a question using retrieved document evidence."""

        diagnostics = RAGRequestDiagnostics()
        request_started = perf_counter()

        try:
            if not isinstance(question, str) or not question.strip():
                diagnostics.failed_stage = "validation"
                raise ValueError("question must be a non-empty string.")

            normalized_question = question.strip()

            retrieval_started = perf_counter()
            try:
                retrieval_result = self._retrieve(
                    normalized_question,
                    document_id=document_id,
                    document_ids=document_ids,
                )
            finally:
                diagnostics.retrieval_execution_ms = (
                    perf_counter() - retrieval_started
                ) * 1000

            retrieval_timings = retrieval_result.timings
            diagnostics.retrieval_ms = retrieval_timings.retrieval_ms
            diagnostics.retrieval_pipeline_ms = retrieval_timings.total_ms
            diagnostics.expansion_ms = retrieval_timings.expansion_ms
            diagnostics.selection_ms = retrieval_timings.selection_ms
            diagnostics.assembly_ms = retrieval_timings.assembly_ms

            assembled_context = retrieval_result.assembled_context

            if not retrieval_result.retrieved_chunks:
                diagnostics.outcome = "insufficient_evidence"
                diagnostics.insufficient_evidence_reason = "no_retrieved_chunks"
                return self._insufficient_evidence_response(normalized_question)

            if not any(
                source.included_characters > 0 for source in assembled_context.sources
            ):
                diagnostics.outcome = "insufficient_evidence"
                diagnostics.insufficient_evidence_reason = "no_included_context"
                return self._insufficient_evidence_response(normalized_question)

            citation_started = perf_counter()
            try:
                citation_bundle = self._build_citations(
                    normalized_question,
                    assembled_context,
                )
            finally:
                diagnostics.citation_construction_ms = (
                    perf_counter() - citation_started
                ) * 1000

            generation_diagnostics = GenerationCallDiagnostics()
            generation_started = perf_counter()
            try:
                generation_output = await self._generate(
                    citation_bundle.request,
                    diagnostics=generation_diagnostics,
                )
            finally:
                diagnostics.generation_ms = (perf_counter() - generation_started) * 1000
                diagnostics.provider_call_ms = generation_diagnostics.provider_call_ms

            self._record_generation_usage(diagnostics, generation_output)

            validation_started = perf_counter()
            try:
                validated_citations = self._validate_citations(
                    generation_output,
                    citation_bundle.citations,
                )
            finally:
                diagnostics.citation_validation_ms = (
                    perf_counter() - validation_started
                ) * 1000

            response_started = perf_counter()
            try:
                response = self._build_response(
                    normalized_question,
                    generation_output,
                    validated_citations,
                )
            finally:
                diagnostics.response_construction_ms = (
                    perf_counter() - response_started
                ) * 1000

            if generation_output.insufficient_evidence:
                diagnostics.outcome = "insufficient_evidence"
                diagnostics.insufficient_evidence_reason = "generation_abstention"
            else:
                diagnostics.outcome = "answered"

            return response

        except RAGServiceError as exc:
            diagnostics.outcome = "failed"
            diagnostics.failed_stage = exc.stage
            diagnostics.exception_type = type(exc).__name__
            raise
        except Exception as exc:
            diagnostics.outcome = "failed"
            if diagnostics.failed_stage is None:
                diagnostics.failed_stage = "unexpected"
            diagnostics.exception_type = type(exc).__name__
            raise
        finally:
            diagnostics.total_ms = (perf_counter() - request_started) * 1000
            self._log_completion(diagnostics)

    @staticmethod
    def _record_generation_usage(
        diagnostics: RAGRequestDiagnostics,
        generation_output: GenerationOutput,
    ) -> None:
        """Copy safe provider usage and pricing metadata into request diagnostics."""

        usage = generation_output.usage

        if usage is not None:
            diagnostics.llm_model = usage.model
            diagnostics.llm_service_tier = usage.service_tier
            diagnostics.input_tokens = usage.input_tokens
            diagnostics.output_tokens = usage.output_tokens
            diagnostics.total_tokens = usage.total_tokens
            diagnostics.cached_input_tokens = usage.cached_input_tokens
            diagnostics.cache_write_tokens = usage.cache_write_tokens
            diagnostics.cache_write_30m_tokens = usage.cache_write_30m_tokens
            diagnostics.cache_write_12h_tokens = usage.cache_write_12h_tokens
            diagnostics.reasoning_tokens = usage.reasoning_tokens

        estimate = generation_output.cost_estimate

        if estimate is not None:
            diagnostics.pricing_model = estimate.pricing_model
            diagnostics.pricing_profile = estimate.pricing_profile
            diagnostics.estimated_cost_usd = estimate.estimated_cost_usd
            diagnostics.cost_estimate_status = estimate.status

    @staticmethod
    def _log_completion(diagnostics: RAGRequestDiagnostics) -> None:
        """Emit one safe completion event for a RAG request."""

        event_data = {
            "event": "rag_request_completed",
            "status": "error" if diagnostics.outcome == "failed" else "success",
            "correlation_id": get_correlation_id(),
            **asdict(diagnostics),
        }

        if diagnostics.outcome == "failed":
            logger.error("RAG request failed", extra=event_data)
        else:
            logger.info("RAG request completed", extra=event_data)

    def _retrieve(
        self,
        question: str,
        *,
        document_id: UUID | None,
        document_ids: Sequence[UUID] | None,
    ) -> RetrievalPipelineResult:
        try:
            result = self._retrieval_runner(
                self._db,
                question,
                config=self._pipeline_config,
                document_id=document_id,
                document_ids=document_ids,
            )
        except RetrievalPipelineError as exc:
            raise RAGServiceError(
                "retrieval",
                "The retrieval pipeline failed.",
            ) from exc
        except Exception as exc:
            raise RAGServiceError(
                "retrieval",
                "An unexpected retrieval error occurred.",
            ) from exc

        if not isinstance(result, RetrievalPipelineResult):
            raise RAGServiceError(
                "retrieval",
                "The retrieval pipeline returned an invalid result.",
            )

        return result

    @staticmethod
    def _build_citations(question, assembled_context):
        try:
            return build_citation_bundle(
                question,
                assembled_context,
            )
        except CitationConstructionError as exc:
            raise RAGServiceError(
                "citation_construction",
                "Could not construct citations from assembled evidence.",
            ) from exc
        except Exception as exc:
            raise RAGServiceError(
                "citation_construction",
                "An unexpected citation construction error occurred.",
            ) from exc

    async def _generate(
        self,
        request,
        *,
        diagnostics: GenerationCallDiagnostics | None = None,
    ):
        try:
            return await self._generation_service.generate(
                request,
                diagnostics=diagnostics,
            )
        except GenerationServiceError as exc:
            if isinstance(
                exc.__cause__,
                GenerationProviderNotConfiguredError,
            ):
                raise RAGServiceError(
                    "provider_unavailable",
                    "No generation provider is configured.",
                ) from exc

            raise RAGServiceError(
                "generation",
                "The generation service failed.",
            ) from exc
        except Exception as exc:
            if isinstance(exc, GenerationProviderNotConfiguredError):
                raise RAGServiceError(
                    "provider_unavailable",
                    "No generation provider is configured.",
                ) from exc

            raise RAGServiceError(
                "generation",
                "An unexpected generation error occurred.",
            ) from exc

    @staticmethod
    def _validate_citations(output, available_citations):
        try:
            return validate_generation_citations(
                output,
                available_citations,
            )
        except CitationValidationError as exc:
            raise RAGServiceError(
                "citation_validation",
                "Generated citations failed validation.",
            ) from exc
        except Exception as exc:
            raise RAGServiceError(
                "citation_validation",
                "An unexpected citation validation error occurred.",
            ) from exc

    @staticmethod
    def _build_response(
        question,
        generation_output,
        citations,
    ) -> QuestionAnswerResponse:
        try:
            if generation_output.insufficient_evidence:
                return QuestionAnswerResponse(
                    question=question,
                    answer=generation_output.answer,
                    status="insufficient_evidence",
                    citations=(),
                )

            return QuestionAnswerResponse(
                question=question,
                answer=generation_output.answer,
                status="answered",
                citations=tuple(citations),
            )
        except Exception as exc:
            raise RAGServiceError(
                "response",
                "Could not construct the final question-answer response.",
            ) from exc

    @staticmethod
    def _insufficient_evidence_response(
        question: str,
    ) -> QuestionAnswerResponse:
        return QuestionAnswerResponse(
            question=question,
            answer=INSUFFICIENT_EVIDENCE_ANSWER,
            status="insufficient_evidence",
            citations=(),
        )