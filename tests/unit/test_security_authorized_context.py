"""Verify the permission boundary beyond hybrid candidate retrieval."""

from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, delete, update
from sqlalchemy.orm import Session

from app.database.base import Base
from app.database.models import Chunk, Document, GroupMembership
from app.retrieval import authorized_pipeline
from app.retrieval.authorized_search import (
    AuthorizedHybridResult,
    RetrievalIntegrityError,
)
from app.retrieval.fusion import HybridSearchResult
from app.retrieval.pipeline import RetrievalPipelineConfig
from app.security.document_access import DocumentAccessDeniedError
from app.security.retrieval_access import resolve_retrieval_scope

PRIVATE = "PRIVATE-SYNTHETIC-CONTENT"


@pytest.fixture
def corpus(upload_identity_factory, monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            group, actor = upload_identity_factory(db)
            foreign_group, _ = upload_identity_factory(db)

            def add_document(owner, name, passages):
                doc = Document(
                    id=uuid4(),
                    group_id=owner,
                    filename=name,
                    content_type="text/plain",
                    file_size_bytes=100,
                    sha256=uuid4().hex + uuid4().hex,
                    storage_path=f"synthetic/{name}",
                    status="completed",
                    indexing_status="completed",
                )
                db.add(doc)
                db.flush()
                chunks = []
                for index, (content, section, start, end) in enumerate(passages):
                    chunk = Chunk(
                        id=uuid4(),
                        document_id=doc.id,
                        chunk_index=index,
                        content=content,
                        section_title=section,
                        char_start=start,
                        char_end=end,
                    )
                    db.add(chunk)
                    chunks.append(chunk)
                db.flush()
                return doc, chunks

            doc, chunks = add_document(
                group, "allowed.txt",
                [
                    ("ABC overlap", "A", 0, 11),
                    ("overlap DEF", "A", 4, 15),
                    ("Other section", "B", 16, 29),
                ],
            )
            other, other_chunks = add_document(
                group, "other.txt", [("Other allowed", "A", None, None)]
            )
            foreign, foreign_chunks = add_document(
                foreign_group, "foreign.txt", [(PRIVATE, "A", None, None)]
            )
            db.commit()

            def candidate(doc, chunk):
                return HybridSearchResult(
                    chunk_id=chunk.id,
                    document_id=doc.id,
                    chunk_index=chunk.chunk_index,
                    content=chunk.content,
                    filename=doc.filename,
                    page_start=chunk.page_start,
                    page_end=chunk.page_end,
                    section_title=chunk.section_title,
                    rrf_score=0.03,
                    semantic_score=0.5,
                    bm25_score=1.0,
                )

            anchor = candidate(doc, chunks[1])
            second = candidate(other, other_chunks[0])
            forbidden = candidate(foreign, foreign_chunks[0])
            scope = resolve_retrieval_scope(db, actor)
            search = Mock(return_value=AuthorizedHybridResult(scope, (anchor, second)))
            monkeypatch.setattr(
                authorized_pipeline, "search_authorized_hybrid_chunks", search
            )
            # Any accidental use of legacy unscoped entry points fails the test.
            def forbidden_loader(*args, **kwargs):
                pytest.fail("Trusted evaluation loader called by authorized pipeline")

            monkeypatch.setattr(
                "app.retrieval.context_assembly._load_chunks", forbidden_loader
            )
            monkeypatch.setattr(
                "app.retrieval.context_expansion.expand_retrieved_context",
                forbidden_loader,
            )
            yield SimpleNamespace(
                db=db, actor=actor, group=group, scope=scope, search=search,
                doc=doc.id, first=chunks[0].id, anchor=anchor, second=second,
                forbidden=forbidden, different_section=chunks[2].id,
                foreign_group=foreign_group,
            )
    finally:
        engine.dispose()


def _run(corpus, **options):
    return authorized_pipeline.run_authorized_retrieval_pipeline(
        corpus.db, corpus.actor, "overlap", **options
    )


def test_expansion_stays_in_section_and_assembly_preserves_exact_evidence(corpus):
    result = _run(corpus)
    assert result.expanded_contexts[0].chunk_ids == (
        corpus.first, corpus.anchor.chunk_id
    )
    assert result.expanded_contexts[0].content == "ABC overlap DEF"
    sources = result.assembled_context.sources
    assert [item.chunk_id for item in sources] == [
        corpus.first, corpus.anchor.chunk_id, corpus.second.chunk_id
    ]
    assert sources[0].evidence == "ABC overlap"
    assert sources[1].evidence == " DEF"
    assert sources[1].removed_overlap_characters == 7
    assert sources[1].primary_retrieval_ranks == (1,)
    assert sources[0].primary_retrieval_ranks == ()
    assert PRIVATE not in result.assembled_context.content
    assert corpus.different_section not in {item.chunk_id for item in sources}
    result.require_current(corpus.db)


def test_disabled_expansion_still_uses_canonical_records(corpus):
    result = _run(corpus, config=RetrievalPipelineConfig(expand_context=False))
    assert result.expanded_contexts[0].chunk_ids == (corpus.anchor.chunk_id,)
    assert result.assembled_context.sources[0].evidence == corpus.anchor.content


def test_global_budget_and_real_selection_remain_supported(corpus):
    result = _run(
        corpus,
        config=RetrievalPipelineConfig(
            context_selection_enabled=True,
            selection_max_context_chars=16,
            max_context_chars=35,
        ),
    )
    assert len(result.expanded_contexts) == 1
    assert len(result.assembled_context.content) <= 35
    assert result.assembled_context.truncated
    assert result.assembled_context.sources
    result.require_current(corpus.db)


@pytest.mark.parametrize("kind", ["foreign", "text", "filename", "duplicate"])
def test_invalid_anchor_fails_closed_before_selection(corpus, monkeypatch, kind):
    anchor = corpus.anchor
    if kind == "foreign":
        results = (corpus.forbidden,)
    elif kind == "text":
        results = (replace(anchor, content=PRIVATE),)
    elif kind == "filename":
        results = (replace(anchor, filename="forged.txt"),)
    else:
        results = (anchor, anchor)
    corpus.search.return_value = AuthorizedHybridResult(corpus.scope, results)
    selector = Mock()
    monkeypatch.setattr(authorized_pipeline, "select_expanded_contexts", selector)
    with pytest.raises(RetrievalIntegrityError):
        _run(corpus, config=RetrievalPipelineConfig(context_selection_enabled=True))
    selector.assert_not_called()


@pytest.mark.parametrize("kind", ["text", "foreign", "reorder", "duplicate", "empty"])
def test_selection_cannot_inject_or_change_evidence(corpus, monkeypatch, kind):
    def alter(_query, contexts, **_kwargs):
        first, second = contexts
        if kind == "text":
            return (replace(first, content=PRIVATE),)
        if kind == "foreign":
            return (replace(first, chunk_ids=(corpus.forbidden.chunk_id,)),)
        if kind == "reorder":
            return (second, first)
        if kind == "duplicate":
            return (first, first)
        return ()

    monkeypatch.setattr(authorized_pipeline, "select_expanded_contexts", alter)
    with pytest.raises(RetrievalIntegrityError):
        _run(corpus, config=RetrievalPipelineConfig(context_selection_enabled=True))


@pytest.mark.parametrize("kind", ["grant", "indexing", "content", "offset"])
def test_live_changes_during_selection_fail_closed(corpus, monkeypatch, kind):
    def change(_query, contexts, **_kwargs):
        if kind == "grant":
            corpus.db.execute(
                delete(GroupMembership).where(GroupMembership.group_id == corpus.group)
            )
        elif kind == "indexing":
            corpus.db.execute(
                update(Document).where(Document.id == corpus.doc)
                .values(indexing_status="pending")
            )
        else:
            values = {"content": PRIVATE} if kind == "content" else {"char_end": 12}
            corpus.db.execute(
                update(Chunk).where(Chunk.id == corpus.first).values(**values)
            )
        corpus.db.commit()
        return contexts

    monkeypatch.setattr(authorized_pipeline, "select_expanded_contexts", change)
    error = (
        DocumentAccessDeniedError if kind in ("grant", "indexing")
        else RetrievalIntegrityError
    )
    with pytest.raises(error):
        _run(corpus, config=RetrievalPipelineConfig(context_selection_enabled=True))


def test_empty_scope_skips_neighbor_reads_and_selection(corpus, monkeypatch):
    corpus.db.execute(
        delete(GroupMembership).where(GroupMembership.group_id == corpus.group)
    )
    corpus.db.commit()
    scope = resolve_retrieval_scope(corpus.db, corpus.actor)
    assert scope.document_ids == ()
    corpus.search.return_value = AuthorizedHybridResult(scope, ())
    neighbors = Mock(side_effect=AssertionError("unexpected neighbor query"))
    selector = Mock(side_effect=AssertionError("unexpected selection"))
    monkeypatch.setattr(type(scope), "neighbor_rows", neighbors)
    monkeypatch.setattr(authorized_pipeline, "select_expanded_contexts", selector)
    result = _run(
        corpus, config=RetrievalPipelineConfig(context_selection_enabled=True)
    )
    assert result.assembled_context.content == ""
    assert result.assembled_context.sources == ()
    assert result.retrieved_chunks == ()
    neighbors.assert_not_called()
    selector.assert_not_called()


def test_result_reverification_rejects_modified_rendered_text(corpus):
    result = _run(corpus)
    tampered = replace(
        result,
        assembled_context=replace(result.assembled_context, content=PRIVATE),
    )
    with pytest.raises(RetrievalIntegrityError):
        tampered.require_current(corpus.db)


def test_result_reverification_rejects_modified_selected_lineage(corpus):
    result = _run(corpus)
    tampered = replace(
        result,
        expanded_contexts=(replace(result.expanded_contexts[0], content=PRIVATE),),
    )
    with pytest.raises(RetrievalIntegrityError):
        tampered.require_current(corpus.db)


def test_new_grant_during_selection_does_not_expand_request_scope(corpus, monkeypatch):
    def grant(_query, contexts, **_kwargs):
        corpus.db.add(
            GroupMembership(
                group_id=corpus.foreign_group,
                user_id=corpus.actor.user_id,
                access_level="read",
            )
        )
        corpus.db.commit()
        return contexts

    monkeypatch.setattr(authorized_pipeline, "select_expanded_contexts", grant)
    result = _run(
        corpus, config=RetrievalPipelineConfig(context_selection_enabled=True)
    )
    assert corpus.forbidden.document_id not in result.scope.document_ids
    assert PRIVATE not in result.assembled_context.content
    result.require_current(corpus.db)


@pytest.mark.parametrize("kind", ["text", "foreign", "missing_anchor", "reverse"])
def test_expansion_output_cannot_inject_or_change_evidence(corpus, monkeypatch, kind):
    expand = authorized_pipeline._expand_candidate_chunks

    def alter(*args, **kwargs):
        context = expand(*args, **kwargs)
        if kind == "text":
            return replace(context, content=PRIVATE)
        if kind == "foreign":
            return replace(
                context, chunk_ids=(*context.chunk_ids, corpus.forbidden.chunk_id)
            )
        if kind == "missing_anchor":
            return replace(context, chunk_ids=(corpus.first,))
        return replace(context, chunk_ids=tuple(reversed(context.chunk_ids)))

    monkeypatch.setattr(authorized_pipeline, "_expand_candidate_chunks", alter)
    with pytest.raises(RetrievalIntegrityError):
        _run(corpus)
