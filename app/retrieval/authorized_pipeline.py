"""Live-scoped context processing, isolated from trusted evaluation retrieval."""

from dataclasses import dataclass, field
from time import perf_counter
from uuid import UUID

from qdrant_client import QdrantClient
from sqlalchemy.orm import Session

from app.embeddings.service import EmbeddingService
from app.retrieval.authorized_search import (
    AuthorizedHybridResult,
    RetrievalIntegrityError,
    search_authorized_hybrid_chunks,
)
from app.retrieval.context_assembly import (
    AssembledContext,
    _assemble_contexts,
    _ChunkRecord,
)
from app.retrieval.context_expansion import (
    ExpandedContext,
    _expand_candidate_chunks,
    _merge_chunk_content,
)
from app.retrieval.context_selection import select_expanded_contexts
from app.retrieval.fusion import HybridSearchResult
from app.retrieval.pipeline import (
    PipelineStage,
    RetrievalPipelineConfig,
    RetrievalPipelineError,
    RetrievalPipelineResult,
    RetrievalPipelineTimings,
)
from app.security.document_access import (
    DocumentAccessDeniedError,
    DocumentAccessUnavailableError,
)
from app.security.identity import SessionPrincipal
from app.security.retrieval_access import AuthorizedRetrievalScope


@dataclass(frozen=True)
class _EvidenceRecord(_ChunkRecord):
    """Immutable canonical text, source metadata and expansion offsets."""

    char_start: int | None
    char_end: int | None

    @property
    def id(self) -> UUID:
        return self.chunk_id


def _snapshot(rows) -> dict[UUID, _EvidenceRecord]:
    records = {}
    for chunk, filename in rows:
        if chunk.id in records:
            raise RetrievalIntegrityError()
        records[chunk.id] = _EvidenceRecord(
            chunk_id=chunk.id,
            document_id=chunk.document_id,
            filename=filename,
            section_title=chunk.section_title,
            chunk_index=chunk.chunk_index,
            content=chunk.content,
            page_start=chunk.page_start,
            page_end=chunk.page_end,
            char_start=chunk.char_start,
            char_end=chunk.char_end,
        )
    return records


def _verify_anchor(anchor: HybridSearchResult, record: _EvidenceRecord) -> None:
    for name in (
        "chunk_id", "document_id", "filename", "section_title",
        "chunk_index", "content", "page_start", "page_end",
    ):
        if getattr(anchor, name) != getattr(record, name):
            raise RetrievalIntegrityError()


def _load_records(
    db: Session, scope: AuthorizedRetrievalScope, ids: tuple[UUID, ...]
) -> dict[UUID, _EvidenceRecord]:
    if not ids:
        scope.require_current(db)
        return {}
    records = _snapshot(scope.chunk_rows(db, chunk_ids=ids))
    if set(records) != set(ids):
        raise RetrievalIntegrityError()
    return records


def _require_unchanged(
    db: Session,
    scope: AuthorizedRetrievalScope,
    records: dict[UUID, _EvidenceRecord],
) -> None:
    if _load_records(db, scope, tuple(records)) != records:
        raise RetrievalIntegrityError()


def _expand(
    db: Session,
    scope: AuthorizedRetrievalScope,
    anchors: tuple[HybridSearchResult, ...],
    config: RetrievalPipelineConfig,
) -> tuple[tuple[ExpandedContext, ...], dict[UUID, _EvidenceRecord]]:
    ids = tuple(anchor.chunk_id for anchor in anchors)
    records = _load_records(db, scope, ids)
    expanded = []
    for anchor in anchors:
        _verify_anchor(anchor, records[anchor.chunk_id])
        if config.expand_context:
            candidates = _snapshot(
                scope.neighbor_rows(
                    db,
                    document_id=anchor.document_id,
                    lower_index=max(0, anchor.chunk_index - config.expansion_before),
                    upper_index=anchor.chunk_index + config.expansion_after,
                    section_title=anchor.section_title,
                )
            )
            if candidates.get(anchor.chunk_id) != records[anchor.chunk_id]:
                raise RetrievalIntegrityError()
            context = _expand_candidate_chunks(
                anchor,
                list(candidates.values()),
                before=config.expansion_before,
                after=config.expansion_after,
                max_context_chars=config.max_expanded_context_chars,
            )
            if (
                not isinstance(context, ExpandedContext)
                or context.retrieval_result != anchor
                or context.section_title != anchor.section_title
                or not isinstance(context.chunk_ids, tuple)
                or anchor.chunk_id not in context.chunk_ids
                or len(set(context.chunk_ids)) != len(context.chunk_ids)
            ):
                raise RetrievalIntegrityError()
            selected_records = []
            for chunk_id in context.chunk_ids:
                candidate = candidates.get(chunk_id)
                if candidate is None:
                    raise RetrievalIntegrityError()
                if chunk_id in records and records[chunk_id] != candidate:
                    raise RetrievalIntegrityError()
                records[chunk_id] = candidate
                selected_records.append(candidate)
            indexes = [item.chunk_index for item in selected_records]
            if (
                indexes != sorted(set(indexes))
                or context.content != _merge_chunk_content(selected_records)
            ):
                raise RetrievalIntegrityError()
        else:
            context = ExpandedContext(
                retrieval_result=anchor,
                content=records[anchor.chunk_id].content,
                chunk_ids=(anchor.chunk_id,),
                section_title=anchor.section_title,
            )
        expanded.append(context)
    _require_unchanged(db, scope, records)
    return tuple(expanded), records


def _verify_selection(
    proposed, approved: tuple[ExpandedContext, ...]
) -> tuple[ExpandedContext, ...]:
    """Selection may omit contexts, but may not edit, inject or reorder them."""
    if not isinstance(proposed, (list, tuple)) or (approved and not proposed):
        raise RetrievalIntegrityError()
    positions = {item.retrieval_result.chunk_id: i for i, item in enumerate(approved)}
    previous = -1
    selected = []
    for item in proposed:
        if not isinstance(item, ExpandedContext):
            raise RetrievalIntegrityError()
        position = positions.get(item.retrieval_result.chunk_id, -1)
        if position <= previous or item != approved[position]:
            raise RetrievalIntegrityError()
        # Return our original snapshot, not the selector's object.
        selected.append(approved[position])
        previous = position
    return tuple(selected)


def _assemble(
    contexts: tuple[ExpandedContext, ...],
    records: dict[UUID, _EvidenceRecord],
    config: RetrievalPipelineConfig,
) -> AssembledContext:
    def load(ids):
        if not set(ids).issubset(records):
            raise RetrievalIntegrityError()
        return {chunk_id: records[chunk_id] for chunk_id in ids}

    # No database handle is passed to the assembler. In particular it cannot
    # invoke the unscoped loader used by the trusted evaluation pipeline.
    return _assemble_contexts(
        contexts,
        load_chunks=load,
        max_context_chars=config.max_context_chars,
        max_overlap_chars=config.max_overlap_chars,
    )


@dataclass(frozen=True)
class AuthorizedRetrievalPipelineResult(RetrievalPipelineResult):
    """Request-local verified context; not a durable access grant."""

    scope: AuthorizedRetrievalScope = field(repr=False)
    _records: tuple[_EvidenceRecord, ...] = field(repr=False)
    _config: RetrievalPipelineConfig = field(repr=False)
    _approved: tuple[ExpandedContext, ...] = field(repr=False)

    def require_current(self, db: Session) -> None:
        """Revalidate permission, canonical evidence and rendered assembly."""
        records = {item.chunk_id: item for item in self._records}
        _require_unchanged(db, self.scope, records)
        if self.retrieved_chunks != tuple(
            item.retrieval_result for item in self._approved
        ):
            raise RetrievalIntegrityError()
        _verify_selection(self.expanded_contexts, self._approved)
        if self.assembled_context != _assemble(
            self.expanded_contexts, records, self._config
        ):
            raise RetrievalIntegrityError()
        self.scope.require_current(db)


def run_authorized_retrieval_pipeline(
    db: Session,
    principal: SessionPrincipal,
    query: str,
    *,
    config: RetrievalPipelineConfig | None = None,
    document_id: UUID | None = None,
    document_ids: list[UUID] | tuple[UUID, ...] | None = None,
    client: QdrantClient | None = None,
    embedding_service: EmbeddingService | None = None,
    reranker=None,
) -> AuthorizedRetrievalPipelineResult:
    """Retrieve and assemble only verified evidence within the fixed scope.

    This service has no generation or HTTP integration. A failure never
    invokes trusted retrieval or broadens the scope.
    """
    if not isinstance(query, str) or not query.strip():
        raise ValueError("query must be a non-empty string.")
    if config is None:
        config = RetrievalPipelineConfig()
    elif not isinstance(config, RetrievalPipelineConfig):
        raise ValueError("config must be a RetrievalPipelineConfig instance.")

    normalized_query = query.strip()
    total_started = started = perf_counter()
    stage: PipelineStage = "retrieval"
    try:
        result = search_authorized_hybrid_chunks(
            db, principal, normalized_query,
            document_id=document_id,
            document_ids=document_ids,
            limit=config.retrieval_limit,
            candidate_limit=config.candidate_limit,
            semantic_weight=config.semantic_weight,
            bm25_weight=config.bm25_weight,
            rerank=config.rerank,
            reranker=reranker,
            client=client,
            embedding_service=embedding_service,
        )
        if (
            not isinstance(result, AuthorizedHybridResult)
            or result.scope.principal != principal
            or not isinstance(result.chunks, tuple)
            or len(result.chunks) > config.retrieval_limit
            or any(not isinstance(item, HybridSearchResult) for item in result.chunks)
        ):
            raise RetrievalIntegrityError()
        scope = result.scope
        requested = (document_id,) if document_id is not None else document_ids
        if requested is not None and tuple(requested) != scope.document_ids:
            raise RetrievalIntegrityError()
        ids = tuple(item.chunk_id for item in result.chunks)
        if (
            any(not isinstance(item, UUID) for item in ids)
            or len(set(ids)) != len(ids)
        ):
            raise RetrievalIntegrityError()
        scope.require_current(db)
        retrieval_ms = (perf_counter() - started) * 1000

        stage = "expansion"
        started = perf_counter()
        expanded, records = _expand(db, scope, result.chunks, config)
        expansion_ms = (perf_counter() - started) * 1000

        stage = "selection"
        started = perf_counter()
        if expanded and config.context_selection_enabled:
            selected = _verify_selection(
                select_expanded_contexts(
                    normalized_query,
                    expanded,
                    max_context_chars=config.selection_max_context_chars,
                ),
                expanded,
            )
        else:
            selected = expanded
        _require_unchanged(db, scope, records)
        selection_ms = (perf_counter() - started) * 1000

        stage = "assembly"
        started = perf_counter()
        assembled = _assemble(selected, records, config)
        _require_unchanged(db, scope, records)
        assembly_ms = (perf_counter() - started) * 1000
        total_ms = (perf_counter() - total_started) * 1000
        return AuthorizedRetrievalPipelineResult(
            query=normalized_query,
            retrieved_chunks=result.chunks,
            expanded_contexts=selected,
            assembled_context=assembled,
            timings=RetrievalPipelineTimings(
                retrieval_ms=retrieval_ms,
                expansion_ms=expansion_ms,
                selection_ms=selection_ms,
                assembly_ms=assembly_ms,
                total_ms=total_ms,
            ),
            scope=scope,
            _records=tuple(records.values()),
            _config=config,
            _approved=expanded,
        )
    except (
        DocumentAccessDeniedError,
        DocumentAccessUnavailableError,
        RetrievalIntegrityError,
    ):
        raise
    except Exception:
        raise RetrievalPipelineError(
            stage, "Authorized context processing failed."
        ) from None
