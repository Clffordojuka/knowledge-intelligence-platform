
from collections.abc import Callable, Sequence
from typing import Literal
from uuid import UUID

from sqlalchemy.orm import Session

from app.generation.base import GenerationProviderNotConfiguredError
from app.generation.citations import (
    CitationConstructionError,
    CitationValidationError,
    build_citation_bundle,
    validate_generation_citations,
)
from app.generation.schemas import QuestionAnswerResponse
from app.generation.service import (
    GenerationService,
    GenerationServiceError,
)
from app.retrieval.pipeline import (
    RetrievalPipelineConfig,
    RetrievalPipelineError,
    RetrievalPipelineResult,
    run_retrieval_pipeline,
)

RAGStage = Literal[
    "retrieval",
    "citation_construction",
    "generation",
    "provider_unavailable",
    "citation_validation",
    "response",
]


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

        if (
            pipeline_config is not None
            and not isinstance(pipeline_config, RetrievalPipelineConfig)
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

        if not isinstance(question, str) or not question.strip():
            raise ValueError("question must be a non-empty string.")

        normalized_question = question.strip()

        retrieval_result = self._retrieve(
            normalized_question,
            document_id=document_id,
            document_ids=document_ids,
        )

        assembled_context = retrieval_result.assembled_context

        if not retrieval_result.retrieved_chunks:
            return self._insufficient_evidence_response(
                normalized_question
            )

        if not any(
            source.included_characters > 0
            for source in assembled_context.sources
        ):
            return self._insufficient_evidence_response(
                normalized_question
            )

        citation_bundle = self._build_citations(
            normalized_question,
            assembled_context,
        )

        generation_output = await self._generate(
            citation_bundle.request
        )

        validated_citations = self._validate_citations(
            generation_output,
            citation_bundle.citations,
        )

        return self._build_response(
            normalized_question,
            generation_output,
            validated_citations,
        )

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

    async def _generate(self, request):
        try:
            return await self._generation_service.generate(request)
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
