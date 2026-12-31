"""Authorized candidate search, including corrupt vector and ranking outputs."""

from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from qdrant_client.models import FieldCondition, HasIdCondition
from sqlalchemy import create_engine, delete, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.base import Base
from app.database.models import (
    AccessGroup,
    AuthSession,
    Chunk,
    Document,
    GroupMembership,
    UserAccount,
)
from app.retrieval import authorized_search
from app.retrieval.authorized_search import (
    RetrievalIntegrityError,
    search_authorized_hybrid_chunks,
)
from app.security.document_access import (
    DocumentAccessDeniedError,
    DocumentAccessUnavailableError,
)
from app.security.retrieval_access import resolve_retrieval_scope


@pytest.fixture
def corpus(upload_identity_factory):
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            group, actor = upload_identity_factory(db)
            other_group, other_actor = upload_identity_factory(db)
            docs, chunks, texts = {}, {}, {}
            for name, owner, status, indexed in (
                ("alpha", group, "completed", "completed"),
                ("beta", group, "completed", "completed"),
                ("gamma", group, "completed", "completed"),
                ("pending", group, "completed", "pending"),
                ("failed", group, "completed", "failed"),
                ("processing", group, "processing", "completed"),
                ("private", other_group, "completed", "completed"),
                ("legacy", None, "completed", "completed"),
            ):
                doc_id, chunk_id = uuid4(), uuid4()
                docs[name], chunks[name] = doc_id, chunk_id
                texts[name] = f"{name} unique synthetic evidence"
                db.add(
                    Document(
                        id=doc_id,
                        group_id=owner,
                        filename=f"{name}.txt",
                        content_type="text/plain",
                        file_size_bytes=10,
                        sha256=uuid4().hex + uuid4().hex,
                        storage_path=f"synthetic-{name}.txt",
                        status=status,
                        indexing_status=indexed,
                    )
                )
                db.flush()
                db.add(
                    Chunk(
                        id=chunk_id,
                        document_id=doc_id,
                        chunk_index=0,
                        section_title="Synthetic section",
                        content=texts[name],
                        page_start=1,
                        page_end=1,
                    )
                )
            db.commit()
            yield SimpleNamespace(
                db=db, actor=actor, other_actor=other_actor, group=group,
                other_group=other_group, docs=docs, chunks=chunks, texts=texts,
            )
    finally:
        engine.dispose()


def _point(corpus, name, **overrides):
    return SimpleNamespace(
        id=str(corpus.chunks[name]),
        score=0.95,
        payload={
            "chunk_id": str(corpus.chunks[name]),
            "document_id": str(corpus.docs[name]),
            # These are deliberately false. Only PostgreSQL content is trusted.
            "content": "FORGED PRIVATE MARKER",
            "filename": "forged.txt",
            "chunk_index": 999,
            **overrides,
        },
    )


@pytest.fixture
def vector(corpus):
    client = Mock()
    client.query_points.return_value = SimpleNamespace(
        points=[_point(corpus, "alpha")]
    )
    embedding = Mock()
    embedding.embed_query.return_value = [0.1] * settings.embedding_dimension
    return SimpleNamespace(client=client, embedding=embedding)


def _search(corpus, vector, **kwargs):
    return search_authorized_hybrid_chunks(
        corpus.db, corpus.actor, "alpha",
        client=vector.client, embedding_service=vector.embedding, **kwargs,
    )


@pytest.mark.parametrize("role", ["reader", "contributor", "administrator"])
def test_role_has_no_corpus_wide_bypass(corpus, role):
    corpus.db.execute(
        update(UserAccount)
        .where(UserAccount.id == corpus.actor.user_id)
        .values(role=role)
    )
    corpus.db.commit()
    actor = replace(corpus.actor, role=role)
    scope = resolve_retrieval_scope(corpus.db, actor)
    assert set(scope.document_ids) == {
        corpus.docs[name] for name in ("alpha", "beta", "gamma")
    }


def test_scope_and_canonical_content_before_reranking(corpus, vector, monkeypatch):
    names = ("alpha", "beta", "gamma")
    scoped_docs = {corpus.docs[name] for name in names}
    scoped_chunks = {corpus.chunks[name] for name in names}
    rank = authorized_search.rank_bm25_rows
    rerank = Mock(side_effect=lambda **kw: kw["candidates"][:kw["top_k"]])

    def inspect_corpus(rows, tokens, limit):
        assert {chunk.id for chunk, _ in rows} == scoped_chunks
        return rank(rows, tokens, limit)

    monkeypatch.setattr(authorized_search, "rank_bm25_rows", inspect_corpus)
    monkeypatch.setattr(authorized_search, "rerank_candidates", rerank)
    result = _search(corpus, vector, rerank=True, limit=2)
    assert set(result.scope.document_ids) == scoped_docs
    kwargs = vector.client.query_points.call_args.kwargs
    conditions = kwargs["query_filter"].must
    doc_condition = next(c for c in conditions if isinstance(c, FieldCondition))
    id_condition = next(c for c in conditions if isinstance(c, HasIdCondition))
    assert set(doc_condition.match.any) == {str(item) for item in scoped_docs}
    assert set(id_condition.has_id) == {str(item) for item in scoped_chunks}
    assert kwargs["with_payload"] == ["chunk_id", "document_id"]
    assert kwargs["with_vectors"] is False
    candidates = rerank.call_args.kwargs["candidates"]
    for item in (*candidates, *result.chunks):
        assert item.document_id in scoped_docs
        assert item.content in {corpus.texts[name] for name in names}
        assert item.filename != "forged.txt"
        assert item.chunk_index == 0
    assert result.chunks
    assert any(item.content == corpus.texts["alpha"] for item in result.chunks)


@pytest.mark.parametrize("multi", [False, True])
def test_explicit_scope_never_widens(corpus, vector, multi):
    requested = (corpus.docs["alpha"], corpus.docs["beta"]) if multi else (
        corpus.docs["alpha"],
    )
    params = (
        {"document_ids": requested} if multi else {"document_id": requested[0]}
    )
    result = _search(corpus, vector, **params)
    assert result.scope.document_ids == requested
    assert all(item.document_id in requested for item in result.chunks)
    condition = vector.client.query_points.call_args.kwargs["query_filter"].must[0]
    assert set(condition.match.any) == {str(item) for item in requested}


@pytest.mark.parametrize(
    "name", ["private", "legacy", "pending", "failed", "processing", "missing"]
)
def test_mixed_selection_is_rejected_before_retrieval(corpus, vector, name):
    with pytest.raises(DocumentAccessDeniedError):
        _search(
            corpus, vector,
            document_ids=[corpus.docs["alpha"], corpus.docs.get(name, uuid4())],
        )
    vector.embedding.embed_query.assert_not_called()
    vector.client.query_points.assert_not_called()


@pytest.mark.parametrize("shape", ["empty", "duplicates", "both", "malformed"])
def test_invalid_explicit_selection_never_becomes_all_sources(corpus, vector, shape):
    doc = corpus.docs["alpha"]
    params = {
        "empty": {"document_ids": []},
        "duplicates": {"document_ids": [doc, doc]},
        "both": {"document_id": doc, "document_ids": [doc]},
        "malformed": {"document_ids": [str(doc)]},
    }
    with pytest.raises(DocumentAccessDeniedError):
        _search(corpus, vector, **params[shape])
    vector.embedding.embed_query.assert_not_called()
    vector.client.query_points.assert_not_called()


def test_empty_scope_calls_neither_retrieval_branch(corpus, vector, monkeypatch):
    corpus.db.execute(
        delete(GroupMembership).where(GroupMembership.group_id == corpus.group)
    )
    corpus.db.commit()
    bm25 = Mock(side_effect=AssertionError("Empty scope must not rank"))
    monkeypatch.setattr(authorized_search, "rank_bm25_rows", bm25)
    result = _search(corpus, vector)
    assert result.scope.document_ids == ()
    assert result.chunks == ()
    assert result.scope.chunk_rows(corpus.db) == []
    vector.embedding.embed_query.assert_not_called()
    vector.client.query_points.assert_not_called()
    bm25.assert_not_called()


@pytest.mark.parametrize(
    "corruption", ["outside", "forged_document", "orphan", "wrong_point", "duplicates"]
)
def test_corrupt_vector_identity_fails_before_fusion(
    corpus, vector, monkeypatch, corruption
):
    point = _point(corpus, "alpha")
    points = [point]
    if corruption == "outside":
        points = [_point(corpus, "private")]
    elif corruption == "forged_document":
        points = [_point(corpus, "private", document_id=str(corpus.docs["alpha"]))]
    elif corruption == "orphan":
        orphan = str(uuid4())
        point.id = point.payload["chunk_id"] = orphan
    elif corruption == "wrong_point":
        point.id = str(corpus.chunks["private"])
    else:
        points = [point, point]
    vector.client.query_points.return_value.points = points
    fusion = Mock(side_effect=AssertionError("Corrupt hit reached fusion"))
    monkeypatch.setattr(authorized_search, "reciprocal_rank_fusion", fusion)
    with pytest.raises(RetrievalIntegrityError):
        _search(corpus, vector)
    fusion.assert_not_called()


def test_revocation_after_vector_query_rejects_entire_result(corpus, vector):
    def revoke(**_):
        corpus.db.execute(
            delete(GroupMembership).where(GroupMembership.group_id == corpus.group)
        )
        corpus.db.commit()
        return SimpleNamespace(points=[_point(corpus, "alpha")])

    vector.client.query_points.side_effect = revoke
    with pytest.raises(DocumentAccessDeniedError):
        _search(corpus, vector)


def test_revocation_during_embedding_never_queries_qdrant(corpus, vector):
    def revoke(_):
        corpus.db.execute(
            delete(GroupMembership).where(GroupMembership.group_id == corpus.group)
        )
        corpus.db.commit()
        return [0.1] * settings.embedding_dimension

    vector.embedding.embed_query.side_effect = revoke
    with pytest.raises(DocumentAccessDeniedError):
        _search(corpus, vector)
    vector.client.query_points.assert_not_called()


def test_permission_lookup_failure_does_not_search(corpus, vector, monkeypatch):
    monkeypatch.setattr(
        corpus.db, "scalars", Mock(side_effect=SQLAlchemyError("synthetic error"))
    )
    with pytest.raises(DocumentAccessUnavailableError):
        _search(corpus, vector)
    vector.embedding.embed_query.assert_not_called()
    vector.client.query_points.assert_not_called()


@pytest.mark.parametrize("stage", ["fusion", "reranking"])
def test_altered_candidate_content_cannot_leave_ranking(
    corpus, vector, monkeypatch, stage
):
    fusion = authorized_search.reciprocal_rank_fusion

    def corrupt_fusion(**kwargs):
        ranked = list(fusion(**kwargs))
        return [replace(ranked[0], content=corpus.texts["private"])]

    def corrupt_reranking(**kwargs):
        return [replace(kwargs["candidates"][0], content=corpus.texts["private"])]

    if stage == "fusion":
        monkeypatch.setattr(authorized_search, "reciprocal_rank_fusion", corrupt_fusion)
    else:
        monkeypatch.setattr(authorized_search, "rerank_candidates", corrupt_reranking)

    with pytest.raises(RetrievalIntegrityError):
        _search(corpus, vector, rerank=(stage == "reranking"))


def test_new_grant_never_widens_existing_scope(corpus):
    existing = resolve_retrieval_scope(corpus.db, corpus.actor)
    corpus.db.add(
        GroupMembership(
            group_id=corpus.other_group,
            user_id=corpus.actor.user_id,
            access_level="read",
        )
    )
    corpus.db.commit()
    existing.require_current(corpus.db)
    assert {chunk.document_id for chunk, _ in existing.chunk_rows(corpus.db)} == set(
        existing.document_ids
    )
    assert corpus.docs["private"] not in existing.document_ids
    current = resolve_retrieval_scope(corpus.db, corpus.actor)
    assert corpus.docs["private"] in current.document_ids


@pytest.mark.parametrize("reason", ["inactive_group", "revoked_session"])
def test_lost_live_access_denies_explicit_selection(corpus, vector, reason):
    if reason == "inactive_group":
        corpus.db.execute(
            update(AccessGroup)
            .where(AccessGroup.id == corpus.group)
            .values(is_active=False)
        )
    else:
        corpus.db.execute(
            update(AuthSession)
            .where(AuthSession.id == corpus.actor.session_id)
            .values(revoked_at=datetime.now(UTC))
        )
    corpus.db.commit()
    with pytest.raises(DocumentAccessDeniedError):
        _search(corpus, vector, document_id=corpus.docs["alpha"])
    vector.embedding.embed_query.assert_not_called()
    vector.client.query_points.assert_not_called()


def test_revocation_during_reranking_rejects_output(corpus, vector, monkeypatch):
    def revoke(**kwargs):
        corpus.db.execute(
            delete(GroupMembership).where(GroupMembership.group_id == corpus.group)
        )
        corpus.db.commit()
        return kwargs["candidates"][:kwargs["top_k"]]

    monkeypatch.setattr(authorized_search, "rerank_candidates", revoke)
    with pytest.raises(DocumentAccessDeniedError):
        _search(corpus, vector, rerank=True)
