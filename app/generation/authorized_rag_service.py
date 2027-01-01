"""Authorized document-to-answer service; not wired into the public question API."""

import logging
from collections.abc import Callable
from time import perf_counter
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.request_context import get_correlation_id
from app.generation.base import GenerationProviderNotConfiguredError
from app.generation.citations import (
    CitationBundle,
    build_citation_bundle,
    validate_generation_citations,
)
from app.generation.rag_service import (
    INSUFFICIENT_EVIDENCE_ANSWER,
    RAGServiceError,
    RAGStage,
)
from app.generation.schemas import (
    Citation,
    GenerationEvidence,
    GenerationOutput,
    GenerationRequest,
    QuestionAnswerResponse,
)
from app.generation.service import (
    GenerationCallDiagnostics,
    GenerationService,
    GenerationServiceError,
)
from app.retrieval.authorized_pipeline import (
    AuthorizedRetrievalPipelineResult,
    run_authorized_retrieval_pipeline,
)
from app.retrieval.authorized_search import RetrievalIntegrityError
from app.retrieval.context_assembly import ContextSource
from app.retrieval.pipeline import RetrievalPipelineConfig
from app.security.document_access import (
    DocumentAccessDeniedError,
    DocumentAccessUnavailableError,
)
from app.security.identity import SessionPrincipal

logger = logging.getLogger(__name__)

# A server-established, synchronous decision about the exact outgoing
# question and included sources. No production allow policy is installed.
TransferGate = Callable[
    [Session, SessionPrincipal, GenerationRequest, tuple[ContextSource, ...]], bool
]
AuthorizedRetrievalRunner = Callable[..., AuthorizedRetrievalPipelineResult]


def _selection(document_id, document_ids) -> tuple[UUID, ...] | None:
    if document_id is not None and document_ids is not None:
        raise DocumentAccessDeniedError()
    if document_id is not None:
        ids = (document_id,)
    elif document_ids is not None:
        if not isinstance(document_ids, (tuple, list)):
            raise DocumentAccessDeniedError()
        ids = tuple(document_ids)
    else:
        return None
    if (
        not ids
        or any(not isinstance(item, UUID) for item in ids)
        or len(ids) != len(set(ids))
    ):
        raise DocumentAccessDeniedError()
    return ids


def _expected_bundle(
    question: str, sources: tuple[ContextSource, ...]
) -> CitationBundle:
    """Independently bind citations to precisely the included canonical slices."""
    evidence = []
    citations = []
    seen = set()
    for source in sources:
        if (
            not isinstance(source, ContextSource)
            or source.chunk_id in seen
            or not isinstance(source.evidence, str)
            or not source.evidence.strip()
            or source.included_characters != len(source.evidence)
        ):
            raise RetrievalIntegrityError()
        seen.add(source.chunk_id)
        citation_id = f"C{len(citations) + 1}"
        evidence.append(
            GenerationEvidence(citation_id=citation_id, text=source.evidence)
        )
        citations.append(
            Citation(
                citation_id=citation_id,
                document_id=source.document_id,
                filename=source.filename,
                section_title=source.section_title,
                chunk_ids=(source.chunk_id,),
                page_start=source.page_start,
                page_end=source.page_end,
                evidence=source.evidence,
            )
        )
    return CitationBundle(
        request=GenerationRequest(question=question, evidence=tuple(evidence)),
        citations=tuple(citations),
    )


def _abstain(question: str) -> QuestionAnswerResponse:
    return QuestionAnswerResponse(
        question=question,
        answer=INSUFFICIENT_EVIDENCE_ANSWER,
        status="insufficient_evidence",
        citations=(),
    )


def _validate_output(output: GenerationOutput) -> GenerationOutput:
    """Revalidate mutable provider output; do not trust model_copy updates."""
    if not isinstance(output, GenerationOutput):
        raise RAGServiceError("citation_validation", "Generated output is invalid.")
    try:
        # Only answer-contract fields are needed for release. Never echo
        # provider-specific usage/error metadata into an authorized response.
        return GenerationOutput.model_validate(
            {
                "answer": output.answer,
                "citation_ids": output.citation_ids,
                "insufficient_evidence": output.insufficient_evidence,
            },
            strict=True,
        )
    except Exception:
        raise RAGServiceError(
            "citation_validation", "Generated output is invalid."
        ) from None


class AuthorizedRAGService:
    """Fail-closed RAG for a server-established, live session principal.

    The trusted evaluation RAGService is deliberately not a fallback.
    A caller must install a server-side transfer policy before any provider
    call. This milestone supplies no production transfer approval.
    """

    def __init__(
        self,
        db: Session,
        generation_service: GenerationService,
        *,
        transfer_gate: TransferGate | None = None,
        pipeline_config: RetrievalPipelineConfig | None = None,
        retrieval_runner: AuthorizedRetrievalRunner = run_authorized_retrieval_pipeline,
    ) -> None:
        if db is None or not isinstance(generation_service, GenerationService):
            raise ValueError("A database and GenerationService are required.")
        if transfer_gate is not None and not callable(transfer_gate):
            raise ValueError("A transfer gate must be callable.")
        if pipeline_config is not None and not isinstance(
            pipeline_config, RetrievalPipelineConfig
        ):
            raise ValueError("Invalid retrieval pipeline configuration.")
        if not callable(retrieval_runner):
            raise ValueError("A retrieval runner must be callable.")
        self._db = db
        self._generation_service = generation_service
        self._transfer_gate = transfer_gate
        self._pipeline_config = pipeline_config
        self._retrieval_runner = retrieval_runner

    async def answer(
        self,
        principal: SessionPrincipal,
        question: str,
        *,
        document_id: UUID | None = None,
        document_ids: list[UUID] | tuple[UUID, ...] | None = None,
    ) -> QuestionAnswerResponse:
        """Release only answers and citations derived from current evidence."""
        started = perf_counter()
        stage: RAGStage = "validation"
        outcome = "failed"
        actor_id = None
        timings = {}
        try:
            if not isinstance(principal, SessionPrincipal):
                raise DocumentAccessDeniedError()
            actor_id = str(principal.user_id)
            if not isinstance(question, str) or not question.strip():
                raise ValueError("question must be a non-empty string.")
            if len(question) > 4000:
                raise ValueError("question exceeds the allowed length.")
            normalized = question.strip()
            requested = _selection(document_id, document_ids)

            stage = "retrieval"
            retrieval_started = perf_counter()
            result = self._retrieval_runner(
                self._db,
                principal,
                normalized,
                config=self._pipeline_config,
                document_id=document_id,
                document_ids=requested if document_id is None else None,
            )
            if (
                not isinstance(result, AuthorizedRetrievalPipelineResult)
                or result.scope.principal != principal
                or result.query != normalized
                or (requested is not None and result.scope.document_ids != requested)
            ):
                raise RetrievalIntegrityError()

            stage = "authorization"
            result.require_current(self._db)
            timings["retrieval_execution_ms"] = (
                perf_counter() - retrieval_started
            ) * 1000
            sources = result.assembled_context.sources
            if not result.retrieved_chunks or not sources:
                if sources:
                    raise RetrievalIntegrityError()
                outcome = "insufficient_evidence"
                return _abstain(normalized)

            stage = "citation_construction"
            citation_started = perf_counter()
            if any(
                source.document_id not in result.scope.document_ids
                for source in sources
            ):
                raise RetrievalIntegrityError()
            expected = _expected_bundle(normalized, sources)
            proposed = build_citation_bundle(normalized, result.assembled_context)
            if not isinstance(proposed, CitationBundle) or proposed != expected:
                raise RetrievalIntegrityError()
            timings["citation_construction_ms"] = (
                perf_counter() - citation_started
            ) * 1000

            stage = "transfer_policy"
            # The gate gets a detached request, not the private citation registry.
            # It must explicitly approve; missing, false or malformed decisions
            # never invoke generation. Classification/provider policy follows
            # in a later milestone; no blanket approval is installed here.
            result.require_current(self._db)
            if self._transfer_gate is None:
                raise RAGServiceError(
                    "transfer_policy", "Generation transfer is not approved."
                )
            gate_request = expected.request.model_copy(deep=True)
            approved = self._transfer_gate(self._db, principal, gate_request, sources)
            if approved is not True:
                raise RAGServiceError(
                    "transfer_policy", "Generation transfer is not approved."
                )
            if gate_request != expected.request:
                raise RetrievalIntegrityError()

            # No await or policy callback between this live check and
            # invocation. The existing GenerationService calls its provider.
            stage = "authorization"
            result.require_current(self._db)
            provider_request = expected.request.model_copy(deep=True)
            stage = "generation"
            generation_started = perf_counter()
            call_diagnostics = GenerationCallDiagnostics()
            try:
                output = await self._generation_service.generate(
                    provider_request, diagnostics=call_diagnostics
                )
            except GenerationServiceError as exc:
                if isinstance(exc.__cause__, GenerationProviderNotConfiguredError):
                    raise RAGServiceError(
                        "provider_unavailable", "No generation provider is configured."
                    ) from None
                raise RAGServiceError(
                    "generation", "Authorized generation failed."
                ) from None
            finally:
                timings["provider_call_ms"] = call_diagnostics.provider_call_ms
                timings["generation_ms"] = (
                    perf_counter() - generation_started
                ) * 1000

            # Reject the entire response after a committed revocation, even
            # when the provider abstains or does not cite the revoked source.
            stage = "authorization"
            result.require_current(self._db)
            if provider_request != expected.request:
                raise RetrievalIntegrityError()

            stage = "citation_validation"
            validation_started = perf_counter()
            checked = _validate_output(output)
            # The registry cannot be supplied by the provider. Reconstruct
            # it from the same immutable source slices, not provider metadata.
            canonical = _expected_bundle(normalized, sources)
            if canonical != expected:
                raise RetrievalIntegrityError()
            registry = {item.citation_id: item for item in expected.citations}
            if any(item not in registry for item in checked.citation_ids):
                raise RAGServiceError(
                    "citation_validation", "Generated citations are invalid."
                )
            expected_selected = tuple(registry[item] for item in checked.citation_ids)
            validation_input = checked.model_copy(deep=True)
            selected = validate_generation_citations(
                validation_input, canonical.citations
            )
            if validation_input != checked or selected != expected_selected:
                raise RetrievalIntegrityError()
            timings["citation_validation_ms"] = (
                perf_counter() - validation_started
            ) * 1000

            stage = "response"
            if checked.insufficient_evidence:
                # An abstention has no approved claims. Do not return arbitrary
                # provider prose under the insufficient-evidence label.
                response = _abstain(normalized)
            else:
                response = QuestionAnswerResponse(
                    question=normalized,
                    answer=checked.answer,
                    status="answered",
                    citations=expected_selected,
                )
            stage = "authorization"
            result.require_current(self._db)
            outcome = response.status
            return response
        except (
            DocumentAccessDeniedError,
            DocumentAccessUnavailableError,
            RetrievalIntegrityError,
        ):
            raise
        except RAGServiceError as exc:
            # A dependency or transfer policy may itself raise a RAG error
            # with sensitive detail. Release only the stage and fixed text.
            if stage == "generation" and exc.stage == "provider_unavailable":
                stage = "provider_unavailable"
            message = {
                "transfer_policy": "Generation transfer is not approved.",
                "provider_unavailable": "No generation provider is configured.",
            }.get(stage, "Authorized question answering failed.")
            raise RAGServiceError(stage, message) from None
        except ValueError:
            if stage == "validation":
                raise
            raise RAGServiceError(
                stage, "Authorized question answering failed."
            ) from None
        except Exception:
            raise RAGServiceError(
                stage, "Authorized question answering failed."
            ) from None
        finally:
            # Fixed strings and locally measured timing only. No provider
            # error body, answer, question, evidence, filenames or citation IDs.
            level = logging.ERROR if outcome == "failed" else logging.INFO
            logger.log(
                level,
                "Authorized RAG request completed.",
                extra={
                    "event": "authorized_rag_request_completed",
                    "correlation_id": get_correlation_id(),
                    "actor_user_id": actor_id,
                    "outcome": outcome,
                    "status": "error" if outcome == "failed" else "success",
                    "failed_stage": stage if outcome == "failed" else None,
                    "total_ms": (perf_counter() - started) * 1000,
                    **timings,
                },
            )
