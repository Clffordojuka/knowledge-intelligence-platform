"""Permission-aware retrieval entry point; no provider or HTTP access here."""

from dataclasses import dataclass
from math import isfinite
from uuid import UUID

from qdrant_client import QdrantClient
from qdrant_client.models import FieldCondition, Filter, HasIdCondition, MatchAny
from sqlalchemy.orm import Session

from app.core.config import settings
from app.embeddings.service import EmbeddingService, get_embedding_service
from app.retrieval.bm25_search import BM25SearchResult, rank_bm25_rows, tokenize
from app.retrieval.fusion import HybridSearchResult, reciprocal_rank_fusion
from app.retrieval.hybrid_search import HybridRetrievalError
from app.retrieval.reranking import rerank_candidates
from app.retrieval.semantic_search import SearchResult
from app.security.document_access import (
    DocumentAccessDeniedError,
    DocumentAccessUnavailableError,
)
from app.security.identity import SessionPrincipal
from app.security.retrieval_access import (
    AuthorizedRetrievalScope,
    resolve_retrieval_scope,
)
from app.vector_store.client import get_qdrant_client


class RetrievalIntegrityError(HybridRetrievalError):
    """A candidate cannot be verified against the authorized relational data."""

    def __init__(self) -> None:
        super().__init__("Retrieved evidence could not be verified.")


@dataclass(frozen=True)
class AuthorizedHybridResult:
    """A request-local scope and validated ranked candidates, not an answer."""

    scope: AuthorizedRetrievalScope
    chunks: tuple[HybridSearchResult, ...]


def _canonical_fields(chunk, filename):
    return {
        "chunk_id": chunk.id,
        "document_id": chunk.document_id,
        "chunk_index": chunk.chunk_index,
        "content": chunk.content,
        "filename": filename,
        "page_start": chunk.page_start,
        "page_end": chunk.page_end,
        "section_title": chunk.section_title,
    }


def _semantic_candidates(
    db: Session,
    query: str,
    scope: AuthorizedRetrievalScope,
    *,
    limit: int,
    client: QdrantClient | None,
    embedding_service: EmbeddingService | None,
) -> list[SearchResult]:
    if not scope.chunk_identities(db):
        return []

    embedder = (
        get_embedding_service() if embedding_service is None else embedding_service
    )
    vector = embedder.embed_query(query)
    if len(vector) != settings.embedding_dimension:
        raise HybridRetrievalError("Query embedding dimension does not match.")

    # The embedding step may take time. Refresh the identity filter using
    # live permissions immediately before querying the vector store.
    identities = scope.chunk_identities(db)
    if not identities:
        return []
    vector_client = get_qdrant_client() if client is None else client
    response = vector_client.query_points(
        collection_name=settings.qdrant_collection_name,
        query=vector,
        query_filter=Filter(
            must=[
                FieldCondition(
                    key="document_id",
                    match=MatchAny(any=[str(item) for item in scope.document_ids]),
                ),
                HasIdCondition(has_id=[str(item) for item in identities]),
            ]
        ),
        limit=limit,
        # Qdrant is an index, not the authoritative content/ACL store.
        with_payload=["chunk_id", "document_id"],
        with_vectors=False,
    )

    scores: dict[UUID, float] = {}
    for point in response.points:
        try:
            point_id = UUID(str(point.id))
            payload = point.payload or {}
            chunk_id = UUID(str(payload["chunk_id"]))
            document_id = UUID(str(payload["document_id"]))
            if isinstance(point.score, bool):
                raise ValueError()
            score = float(point.score)
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
            raise RetrievalIntegrityError() from None

        if (
            point_id != chunk_id
            or chunk_id in scores
            or identities.get(chunk_id) != document_id
            or not isfinite(score)
        ):
            raise RetrievalIntegrityError()
        scores[chunk_id] = score

    if len(scores) > limit:
        raise RetrievalIntegrityError()
    if not scores:
        scope.require_current(db)
        return []

    # Do not use content, names, offsets, section metadata or ACLs from
    # vector payloads, even if the store unexpectedly returned those fields.
    rows = scope.chunk_rows(db, chunk_ids=tuple(scores))
    canonical = {chunk.id: (chunk, filename) for chunk, filename in rows}
    if set(canonical) != set(scores):
        raise RetrievalIntegrityError()

    results = []
    for chunk_id, score in scores.items():
        chunk, filename = canonical[chunk_id]
        if chunk.document_id != identities[chunk_id]:
            raise RetrievalIntegrityError()
        results.append(SearchResult(score=score, **_canonical_fields(chunk, filename)))
    return results


def _verify_candidates(
    db: Session,
    scope: AuthorizedRetrievalScope,
    results,
    allowed_chunk_ids: set[UUID] | None,
    *,
    result_type: type,
    limit: int,
):
    """Refuse altered text, injected candidates, and stale provenance."""
    if not isinstance(results, (tuple, list)) or len(results) > limit:
        raise RetrievalIntegrityError()
    if any(not isinstance(item, result_type) for item in results):
        raise RetrievalIntegrityError()
    ids = tuple(item.chunk_id for item in results)
    if (
        any(not isinstance(item, UUID) for item in ids)
        or len(ids) != len(set(ids))
        or (allowed_chunk_ids is not None and not set(ids).issubset(allowed_chunk_ids))
    ):
        raise RetrievalIntegrityError()

    rows = scope.chunk_rows(db, chunk_ids=ids)
    canonical = {
        chunk.id: _canonical_fields(chunk, filename) for chunk, filename in rows
    }
    if set(canonical) != set(ids):
        raise RetrievalIntegrityError()
    for result in results:
        if any(
            getattr(result, key, None) != value
            for key, value in canonical[result.chunk_id].items()
        ):
            raise RetrievalIntegrityError()

    scope.require_current(db)
    return tuple(results)


def search_authorized_hybrid_chunks(
    db: Session,
    principal: SessionPrincipal,
    query: str,
    *,
    document_id: UUID | None = None,
    document_ids: list[UUID] | tuple[UUID, ...] | None = None,
    limit: int = 10,
    candidate_limit: int | None = None,
    semantic_weight: float = 1.0,
    bm25_weight: float = 1.0,
    rerank: bool = False,
    reranker=None,
    client: QdrantClient | None = None,
    embedding_service: EmbeddingService | None = None,
) -> AuthorizedHybridResult:
    """Rank only the live eligible scope of a server-established identity.

    This is intentionally separate from trusted internal evaluation retrieval.
    No caller-supplied ID is treated as a permission, and an empty scope cannot
    become an unrestricted search.
    """
    if not isinstance(query, str) or not query.strip():
        raise ValueError("Search query must be a non-empty string.")
    if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
        raise ValueError("Result limit must be a positive integer.")
    if candidate_limit is None:
        candidate_limit = max(limit * 2, 10)
    if (
        isinstance(candidate_limit, bool)
        or not isinstance(candidate_limit, int)
        or candidate_limit < limit
    ):
        raise ValueError("Candidate limit cannot be smaller than result limit.")
    if not isinstance(rerank, bool):
        raise ValueError("Rerank must be a boolean.")
    for weight in (semantic_weight, bm25_weight):
        if (
            isinstance(weight, bool)
            or not isinstance(weight, (int, float))
            or not isfinite(weight)
            or weight <= 0
        ):
            raise ValueError("Retrieval weights must be finite positive numbers.")

    scope = resolve_retrieval_scope(
        db, principal, document_id=document_id, document_ids=document_ids
    )
    if not scope.document_ids:
        return AuthorizedHybridResult(scope=scope, chunks=())

    try:
        normalized_query = query.strip()
        semantic = _semantic_candidates(
            db, normalized_query, scope, limit=candidate_limit,
            client=client, embedding_service=embedding_service,
        )
        semantic = _verify_candidates(
            db, scope, semantic, None,
            result_type=SearchResult, limit=candidate_limit,
        )
        query_tokens = tokenize(normalized_query)
        if query_tokens:
            corpus = scope.chunk_rows(db)
            keyword = rank_bm25_rows(corpus, query_tokens, candidate_limit)
            keyword = _verify_candidates(
                db, scope, keyword, {chunk.id for chunk, _ in corpus},
                result_type=BM25SearchResult, limit=candidate_limit,
            )
        else:
            keyword = ()
        scope.require_current(db)
        allowed_ids = {item.chunk_id for item in (*semantic, *keyword)}
        if not allowed_ids:
            return AuthorizedHybridResult(scope=scope, chunks=())

        fusion_limit = candidate_limit if rerank else limit
        fused = reciprocal_rank_fusion(
            semantic_results=list(semantic),
            bm25_results=list(keyword),
            limit=fusion_limit,
            semantic_weight=semantic_weight,
            bm25_weight=bm25_weight,
        )
        checked = _verify_candidates(
            db, scope, fused, allowed_ids,
            result_type=HybridSearchResult, limit=fusion_limit,
        )
        if rerank and checked:
            ranked = rerank_candidates(
                query=normalized_query,
                candidates=list(checked),
                top_k=limit,
                reranker=reranker,
            )
            checked = _verify_candidates(
                db, scope, ranked, {item.chunk_id for item in checked},
                result_type=HybridSearchResult, limit=limit,
            )

        return AuthorizedHybridResult(scope=scope, chunks=checked)
    except (DocumentAccessDeniedError, DocumentAccessUnavailableError):
        raise
    except HybridRetrievalError:
        raise
    except Exception:
        # Never expose store/provider error text or retry with wider scope.
        raise HybridRetrievalError("Authorized hybrid retrieval failed.") from None
