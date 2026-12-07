
from dataclasses import dataclass
from math import isfinite
from time import perf_counter
from typing import Literal
from uuid import UUID

from qdrant_client import QdrantClient
from sqlalchemy.orm import Session

from app.embeddings.service import EmbeddingService
from app.retrieval.context_assembly import (
    AssembledContext,
    assemble_expanded_contexts,
)
from app.retrieval.context_expansion import (
    ExpandedContext,
    expand_retrieved_context,
)
from app.retrieval.context_selection import select_expanded_contexts
from app.retrieval.fusion import HybridSearchResult
from app.retrieval.hybrid_search import search_hybrid_chunks

PipelineStage = Literal[
    "retrieval",
    "expansion",
    "selection",
    "assembly",
]


class RetrievalPipelineError(RuntimeError):
    """Raised when a retrieval pipeline stage fails."""

    def __init__(self, stage: PipelineStage, message: str) -> None:
        super().__init__(message)
        self.stage = stage


def _validate_positive_integer(value: int, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer.")


def _validate_non_negative_integer(value: int, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer.")


def _validate_positive_weight(value: float, name: str) -> None:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not isfinite(value)
        or value <= 0
    ):
        raise ValueError(f"{name} must be a finite positive number.")


@dataclass(frozen=True)
class RetrievalPipelineConfig:
    """Configuration for retrieval, expansion, selection, and assembly."""

    retrieval_limit: int = 10
    candidate_limit: int | None = 20
    semantic_weight: float = 1.0
    bm25_weight: float = 1.0
    rerank: bool = False

    expand_context: bool = True
    expansion_before: int = 1
    expansion_after: int = 1
    max_expanded_context_chars: int = 4000

    context_selection_enabled: bool = False
    selection_max_context_chars: int = 8000

    max_context_chars: int = 12000
    max_overlap_chars: int = 1000

    def __post_init__(self) -> None:
        _validate_positive_integer(
            self.retrieval_limit,
            "retrieval_limit",
        )

        if self.candidate_limit is not None:
            _validate_positive_integer(
                self.candidate_limit,
                "candidate_limit",
            )

            if self.candidate_limit < self.retrieval_limit:
                raise ValueError(
                    "candidate_limit must be greater than or equal to retrieval_limit."
                )

        _validate_positive_weight(
            self.semantic_weight,
            "semantic_weight",
        )
        _validate_positive_weight(
            self.bm25_weight,
            "bm25_weight",
        )

        if not isinstance(self.rerank, bool):
            raise ValueError("rerank must be a boolean.")

        if not isinstance(self.expand_context, bool):
            raise ValueError("expand_context must be a boolean.")

        if not isinstance(self.context_selection_enabled, bool):
            raise ValueError("context_selection_enabled must be a boolean.")

        _validate_non_negative_integer(
            self.expansion_before,
            "expansion_before",
        )
        _validate_non_negative_integer(
            self.expansion_after,
            "expansion_after",
        )

        _validate_positive_integer(
            self.max_expanded_context_chars,
            "max_expanded_context_chars",
        )
        _validate_positive_integer(
            self.selection_max_context_chars,
            "selection_max_context_chars",
        )
        _validate_positive_integer(
            self.max_context_chars,
            "max_context_chars",
        )
        _validate_positive_integer(
            self.max_overlap_chars,
            "max_overlap_chars",
        )


@dataclass(frozen=True)
class RetrievalPipelineTimings:
    """Elapsed time for each retrieval pipeline stage, in milliseconds."""

    retrieval_ms: float
    expansion_ms: float
    assembly_ms: float
    total_ms: float
    selection_ms: float = 0.0


@dataclass(frozen=True)
class RetrievalPipelineResult:
    """Complete retrieval output ready for grounded generation."""

    query: str
    retrieved_chunks: tuple[HybridSearchResult, ...]
    expanded_contexts: tuple[ExpandedContext, ...]
    assembled_context: AssembledContext
    timings: RetrievalPipelineTimings


def run_retrieval_pipeline(
    db: Session,
    query: str,
    *,
    config: RetrievalPipelineConfig | None = None,
    document_id: UUID | None = None,
    document_ids: list[UUID] | None = None,
    client: QdrantClient | None = None,
    embedding_service: EmbeddingService | None = None,
    reranker=None,
) -> RetrievalPipelineResult:
    """Run hybrid retrieval, expansion, optional selection, and assembly.

    Context selection is an opt-in experimental stage. When disabled,
    the expanded contexts pass directly to assembly as before.

    Operational failures are wrapped with the pipeline stage that failed.
    Invalid user input and configuration raise ValueError.
    """

    if not isinstance(query, str) or not query.strip():
        raise ValueError("query must be a non-empty string.")

    if config is None:
        config = RetrievalPipelineConfig()
    elif not isinstance(config, RetrievalPipelineConfig):
        raise ValueError("config must be a RetrievalPipelineConfig instance.")

    normalized_query = query.strip()
    total_started = perf_counter()

    # Stage 1: hybrid retrieval and optional reranking.
    retrieval_started = perf_counter()

    try:
        retrieved_chunks = search_hybrid_chunks(
            db=db,
            query=normalized_query,
            limit=config.retrieval_limit,
            candidate_limit=config.candidate_limit,
            document_id=document_id,
            document_ids=document_ids,
            client=client,
            embedding_service=embedding_service,
            rerank=config.rerank,
            reranker=reranker,
            semantic_weight=config.semantic_weight,
            bm25_weight=config.bm25_weight,
        )
    except Exception as exc:
        raise RetrievalPipelineError(
            "retrieval",
            "The retrieval stage failed.",
        ) from exc

    retrieval_ms = (perf_counter() - retrieval_started) * 1000

    # Stage 2: optional expansion of retrieved passages.
    expansion_started = perf_counter()
    expanded_contexts: list[ExpandedContext] = []

    if config.expand_context:
        for result in retrieved_chunks:
            try:
                expanded = expand_retrieved_context(
                    db=db,
                    result=result,
                    before=config.expansion_before,
                    after=config.expansion_after,
                    max_context_chars=config.max_expanded_context_chars,
                )
            except Exception as exc:
                raise RetrievalPipelineError(
                    "expansion",
                    (
                        "Context expansion failed for retrieved chunk "
                        f"{result.chunk_id}."
                    ),
                ) from exc

            expanded_contexts.append(expanded)
    else:
        for result in retrieved_chunks:
            expanded_contexts.append(
                ExpandedContext(
                    retrieval_result=result,
                    content=result.content,
                    chunk_ids=(result.chunk_id,),
                    section_title=result.section_title,
                )
            )

    expansion_ms = (perf_counter() - expansion_started) * 1000

    # Stage 3: optional question-aware context selection.
    selection_started = perf_counter()

    if config.context_selection_enabled:
        try:
            selected_contexts = select_expanded_contexts(
                normalized_query,
                expanded_contexts,
                max_context_chars=config.selection_max_context_chars,
            )
        except Exception as exc:
            raise RetrievalPipelineError(
                "selection",
                "Context selection failed.",
            ) from exc
    else:
        selected_contexts = tuple(expanded_contexts)

    selection_ms = (perf_counter() - selection_started) * 1000

    # Stage 4: deduplication, overlap removal, provenance, and global budget.
    assembly_started = perf_counter()

    try:
        assembled_context = assemble_expanded_contexts(
            db=db,
            expanded_contexts=list(selected_contexts),
            max_context_chars=config.max_context_chars,
            max_overlap_chars=config.max_overlap_chars,
        )
    except Exception as exc:
        raise RetrievalPipelineError(
            "assembly",
            "Context assembly failed.",
        ) from exc

    assembly_ms = (perf_counter() - assembly_started) * 1000
    total_ms = (perf_counter() - total_started) * 1000

    return RetrievalPipelineResult(
        query=normalized_query,
        retrieved_chunks=tuple(retrieved_chunks),
        expanded_contexts=tuple(selected_contexts),
        assembled_context=assembled_context,
        timings=RetrievalPipelineTimings(
            retrieval_ms=retrieval_ms,
            expansion_ms=expansion_ms,
            selection_ms=selection_ms,
            assembly_ms=assembly_ms,
            total_ms=total_ms,
        ),
    )