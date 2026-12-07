from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.retrieval import pipeline
from app.retrieval.context_assembly import AssembledContext
from app.retrieval.context_expansion import ExpandedContext
from app.retrieval.pipeline import (
    RetrievalPipelineConfig,
    RetrievalPipelineError,
    run_retrieval_pipeline,
)


def make_retrieval_result():
    return SimpleNamespace(
        chunk_id=uuid4(),
        document_id=uuid4(),
        chunk_index=0,
        content="The borrower must provide identification.",
        filename="credit_policy.txt",
        page_start=1,
        page_end=1,
        section_title="Identification Requirements",
    )


def make_expanded_context(result):
    return ExpandedContext(
        retrieval_result=result,
        content=result.content,
        chunk_ids=(result.chunk_id,),
        section_title=result.section_title,
    )


def make_assembled_context():
    return AssembledContext(
        content="Document: credit_policy.txt\n\n"
        "Section: Identification Requirements\n\n"
        "The borrower must provide identification.",
        sources=(),
        max_context_chars=12000,
        total_source_characters=43,
        included_content_characters=43,
        separator_and_label_characters=0,
        duplicate_chunk_count=0,
        removed_overlap_characters=0,
        unique_chunk_count=1,
        included_chunk_count=1,
        truncated=False,
    )


def test_pipeline_coordinates_retrieval_expansion_and_assembly(monkeypatch):
    result = make_retrieval_result()
    expanded = make_expanded_context(result)
    assembled = make_assembled_context()

    calls = []

    def fake_search(**kwargs):
        calls.append("retrieval")
        assert kwargs["query"] == "What identification is required?"
        assert kwargs["limit"] == 10
        assert kwargs["candidate_limit"] == 20
        assert kwargs["rerank"] is False
        return [result]

    def fake_expand(**kwargs):
        calls.append("expansion")
        assert kwargs["result"] is result
        assert kwargs["before"] == 1
        assert kwargs["after"] == 1
        return expanded

    def fake_assemble(**kwargs):
        calls.append("assembly")
        assert kwargs["expanded_contexts"] == [expanded]
        return assembled

    monkeypatch.setattr(pipeline, "search_hybrid_chunks", fake_search)
    monkeypatch.setattr(
        pipeline,
        "expand_retrieved_context",
        fake_expand,
    )
    monkeypatch.setattr(
        pipeline,
        "assemble_expanded_contexts",
        fake_assemble,
    )

    output = run_retrieval_pipeline(
        db=object(),
        query="  What identification is required?  ",
    )

    assert calls == ["retrieval", "expansion", "assembly"]
    assert output.query == "What identification is required?"
    assert output.retrieved_chunks == (result,)
    assert output.expanded_contexts == (expanded,)
    assert output.assembled_context is assembled
    assert output.timings.total_ms >= 0
    assert output.timings.retrieval_ms >= 0
    assert output.timings.expansion_ms >= 0
    assert output.timings.assembly_ms >= 0


def test_pipeline_passes_document_filters_and_reranking(monkeypatch):
    result = make_retrieval_result()
    assembled = make_assembled_context()

    document_ids = [uuid4(), uuid4()]
    calls = {}

    def fake_search(**kwargs):
        calls.update(kwargs)
        return [result]

    monkeypatch.setattr(pipeline, "search_hybrid_chunks", fake_search)
    monkeypatch.setattr(
        pipeline,
        "expand_retrieved_context",
        lambda **kwargs: make_expanded_context(kwargs["result"]),
    )
    monkeypatch.setattr(
        pipeline,
        "assemble_expanded_contexts",
        lambda **kwargs: assembled,
    )

    config = RetrievalPipelineConfig(
        retrieval_limit=5,
        candidate_limit=15,
        rerank=True,
        expand_context=False,
    )

    run_retrieval_pipeline(
        db=object(),
        query="credit requirements",
        config=config,
        document_ids=document_ids,
    )

    assert calls["document_ids"] == document_ids
    assert calls["rerank"] is True
    assert calls["limit"] == 5
    assert calls["candidate_limit"] == 15


def test_pipeline_skips_expansion_when_disabled(monkeypatch):
    result = make_retrieval_result()
    assembled = make_assembled_context()
    expansion_calls = []

    monkeypatch.setattr(
        pipeline,
        "search_hybrid_chunks",
        lambda **kwargs: [result],
    )

    def fake_expand(**kwargs):
        expansion_calls.append(kwargs)
        raise AssertionError("Expansion should not be called.")

    monkeypatch.setattr(
        pipeline,
        "expand_retrieved_context",
        fake_expand,
    )

    captured = {}

    def fake_assemble(**kwargs):
        captured.update(kwargs)
        return assembled

    monkeypatch.setattr(
        pipeline,
        "assemble_expanded_contexts",
        fake_assemble,
    )

    output = run_retrieval_pipeline(
        db=object(),
        query="credit requirements",
        config=RetrievalPipelineConfig(expand_context=False),
    )

    assert expansion_calls == []
    assert len(output.expanded_contexts) == 1
    assert output.expanded_contexts[0].content == result.content
    assert output.expanded_contexts[0].chunk_ids == (result.chunk_id,)
    assert captured["expanded_contexts"] == list(output.expanded_contexts)


def test_pipeline_handles_empty_retrieval_results(monkeypatch):
    assembled = AssembledContext(
        content="",
        sources=(),
        max_context_chars=12000,
        total_source_characters=0,
        included_content_characters=0,
        separator_and_label_characters=0,
        duplicate_chunk_count=0,
        removed_overlap_characters=0,
        unique_chunk_count=0,
        included_chunk_count=0,
        truncated=False,
    )

    monkeypatch.setattr(
        pipeline,
        "search_hybrid_chunks",
        lambda **kwargs: [],
    )

    def fake_assemble(**kwargs):
        assert kwargs["expanded_contexts"] == []
        return assembled

    monkeypatch.setattr(
        pipeline,
        "assemble_expanded_contexts",
        fake_assemble,
    )

    output = run_retrieval_pipeline(
        db=object(),
        query="unmatched question",
    )

    assert output.retrieved_chunks == ()
    assert output.expanded_contexts == ()
    assert output.assembled_context is assembled


@pytest.mark.parametrize(
    ("query", "match"),
    [
        ("", "non-empty"),
        ("   ", "non-empty"),
        (None, "non-empty"),
        (123, "non-empty"),
    ],
)
def test_rejects_invalid_query(query, match):
    with pytest.raises(ValueError, match=match):
        run_retrieval_pipeline(db=object(), query=query)


def test_rejects_invalid_config_type():
    with pytest.raises(ValueError, match="RetrievalPipelineConfig"):
        run_retrieval_pipeline(
            db=object(),
            query="credit requirements",
            config=object(),
        )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"retrieval_limit": 0},
        {"retrieval_limit": -1},
        {"candidate_limit": 0},
        {"candidate_limit": 5, "retrieval_limit": 10},
        {"rerank": "true"},
        {"expand_context": 1},
        {"expansion_before": -1},
        {"expansion_after": -1},
        {"max_expanded_context_chars": 0},
        {"max_context_chars": 0},
        {"max_overlap_chars": 0},
    ],
)
def test_rejects_invalid_pipeline_configuration(kwargs):
    with pytest.raises(ValueError):
        RetrievalPipelineConfig(**kwargs)


def test_wraps_retrieval_failure(monkeypatch):
    def fail(**kwargs):
        raise RuntimeError("retrieval unavailable")

    monkeypatch.setattr(pipeline, "search_hybrid_chunks", fail)

    with pytest.raises(RetrievalPipelineError) as exc_info:
        run_retrieval_pipeline(
            db=object(),
            query="credit requirements",
        )

    assert exc_info.value.stage == "retrieval"
    assert isinstance(exc_info.value.__cause__, RuntimeError)


def test_wraps_expansion_failure(monkeypatch):
    result = make_retrieval_result()

    monkeypatch.setattr(
        pipeline,
        "search_hybrid_chunks",
        lambda **kwargs: [result],
    )

    def fail(**kwargs):
        raise RuntimeError("expansion unavailable")

    monkeypatch.setattr(
        pipeline,
        "expand_retrieved_context",
        fail,
    )

    with pytest.raises(RetrievalPipelineError) as exc_info:
        run_retrieval_pipeline(
            db=object(),
            query="credit requirements",
        )

    assert exc_info.value.stage == "expansion"
    assert isinstance(exc_info.value.__cause__, RuntimeError)


def test_wraps_assembly_failure(monkeypatch):
    result = make_retrieval_result()

    monkeypatch.setattr(
        pipeline,
        "search_hybrid_chunks",
        lambda **kwargs: [result],
    )
    monkeypatch.setattr(
        pipeline,
        "expand_retrieved_context",
        lambda **kwargs: make_expanded_context(kwargs["result"]),
    )

    def fail(**kwargs):
        raise RuntimeError("assembly unavailable")

    monkeypatch.setattr(
        pipeline,
        "assemble_expanded_contexts",
        fail,
    )

    with pytest.raises(RetrievalPipelineError) as exc_info:
        run_retrieval_pipeline(
            db=object(),
            query="credit requirements",
        )

    assert exc_info.value.stage == "assembly"
    assert isinstance(exc_info.value.__cause__, RuntimeError)



def test_context_selection_is_skipped_by_default(monkeypatch):
    result = make_retrieval_result()
    expanded = make_expanded_context(result)
    assembled = make_assembled_context()
    captured = {}

    monkeypatch.setattr(
        pipeline,
        "search_hybrid_chunks",
        lambda **kwargs: [result],
    )
    monkeypatch.setattr(
        pipeline,
        "expand_retrieved_context",
        lambda **kwargs: expanded,
    )

    def unexpected_selection(**kwargs):
        raise AssertionError("Selection should be disabled by default.")

    monkeypatch.setattr(
        pipeline,
        "select_expanded_contexts",
        unexpected_selection,
    )

    def fake_assemble(**kwargs):
        captured.update(kwargs)
        return assembled

    monkeypatch.setattr(
        pipeline,
        "assemble_expanded_contexts",
        fake_assemble,
    )

    output = run_retrieval_pipeline(
        db=object(),
        query="What identification is required?",
    )

    assert output.expanded_contexts == (expanded,)
    assert captured["expanded_contexts"] == [expanded]
    assert output.assembled_context is assembled
    assert output.timings.selection_ms >= 0


def test_context_selection_runs_before_assembly_when_enabled(monkeypatch):
    result = make_retrieval_result()
    first = make_expanded_context(result)

    second_result = make_retrieval_result()
    second = make_expanded_context(second_result)

    selected = (second,)
    assembled = make_assembled_context()
    selection_calls = {}
    assembly_calls = {}

    monkeypatch.setattr(
        pipeline,
        "search_hybrid_chunks",
        lambda **kwargs: [result],
    )
    monkeypatch.setattr(
        pipeline,
        "expand_retrieved_context",
        lambda **kwargs: first,
    )

    def fake_select(query, expanded_contexts, *, max_context_chars):
        selection_calls["query"] = query
        selection_calls["expanded_contexts"] = expanded_contexts
        selection_calls["max_context_chars"] = max_context_chars
        return selected

    monkeypatch.setattr(
        pipeline,
        "select_expanded_contexts",
        fake_select,
    )

    def fake_assemble(**kwargs):
        assembly_calls.update(kwargs)
        return assembled

    monkeypatch.setattr(
        pipeline,
        "assemble_expanded_contexts",
        fake_assemble,
    )

    config = RetrievalPipelineConfig(
        context_selection_enabled=True,
        selection_max_context_chars=6000,
    )

    output = run_retrieval_pipeline(
        db=object(),
        query="  What identification is required?  ",
        config=config,
    )

    assert selection_calls["query"] == "What identification is required?"
    assert selection_calls["expanded_contexts"] == [first]
    assert selection_calls["max_context_chars"] == 6000
    assert assembly_calls["expanded_contexts"] == [second]
    assert output.expanded_contexts == selected
    assert output.assembled_context is assembled
    assert output.timings.selection_ms >= 0


def test_wraps_context_selection_failure(monkeypatch):
    result = make_retrieval_result()

    monkeypatch.setattr(
        pipeline,
        "search_hybrid_chunks",
        lambda **kwargs: [result],
    )
    monkeypatch.setattr(
        pipeline,
        "expand_retrieved_context",
        lambda **kwargs: make_expanded_context(kwargs["result"]),
    )

    def fail(*args, **kwargs):
        raise RuntimeError("selection unavailable")

    monkeypatch.setattr(
        pipeline,
        "select_expanded_contexts",
        fail,
    )

    config = RetrievalPipelineConfig(
        context_selection_enabled=True,
    )

    with pytest.raises(RetrievalPipelineError) as exc_info:
        run_retrieval_pipeline(
            db=object(),
            query="credit requirements",
            config=config,
        )

    assert exc_info.value.stage == "selection"
    assert isinstance(exc_info.value.__cause__, RuntimeError)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"context_selection_enabled": 1},
        {"context_selection_enabled": "true"},
        {"selection_max_context_chars": 0},
        {"selection_max_context_chars": -1},
        {"selection_max_context_chars": True},
    ],
)
def test_rejects_invalid_context_selection_configuration(kwargs):
    with pytest.raises(ValueError):
        RetrievalPipelineConfig(**kwargs)


def test_pipeline_forwards_default_weights_to_hybrid_search(monkeypatch):
    result = make_retrieval_result()
    assembled = make_assembled_context()
    captured = {}

    def fake_search(**kwargs):
        captured.update(kwargs)
        return [result]

    monkeypatch.setattr(pipeline, "search_hybrid_chunks", fake_search)
    monkeypatch.setattr(
        pipeline,
        "expand_retrieved_context",
        lambda **kwargs: make_expanded_context(kwargs["result"]),
    )
    monkeypatch.setattr(
        pipeline,
        "assemble_expanded_contexts",
        lambda **kwargs: assembled,
    )

    run_retrieval_pipeline(
        db=object(),
        query="credit requirements",
    )

    assert captured["semantic_weight"] == 1.0
    assert captured["bm25_weight"] == 1.0


def test_pipeline_forwards_custom_weights_to_hybrid_search(monkeypatch):
    result = make_retrieval_result()
    assembled = make_assembled_context()
    captured = {}

    def fake_search(**kwargs):
        captured.update(kwargs)
        return [result]

    monkeypatch.setattr(pipeline, "search_hybrid_chunks", fake_search)
    monkeypatch.setattr(
        pipeline,
        "expand_retrieved_context",
        lambda **kwargs: make_expanded_context(kwargs["result"]),
    )
    monkeypatch.setattr(
        pipeline,
        "assemble_expanded_contexts",
        lambda **kwargs: assembled,
    )

    config = RetrievalPipelineConfig(
        semantic_weight=2.0,
        bm25_weight=0.5,
    )

    run_retrieval_pipeline(
        db=object(),
        query="credit requirements",
        config=config,
    )

    assert captured["semantic_weight"] == 2.0
    assert captured["bm25_weight"] == 0.5


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("semantic_weight", 0),
        ("semantic_weight", -1),
        ("semantic_weight", float("nan")),
        ("semantic_weight", float("inf")),
        ("semantic_weight", float("-inf")),
        ("semantic_weight", True),
        ("semantic_weight", "2.0"),
        ("bm25_weight", 0),
        ("bm25_weight", -1),
        ("bm25_weight", float("nan")),
        ("bm25_weight", float("inf")),
        ("bm25_weight", float("-inf")),
        ("bm25_weight", True),
        ("bm25_weight", "2.0"),
    ],
)
def test_rejects_invalid_retrieval_weights(field, value):
    with pytest.raises(
        ValueError,
        match=f"{field} must be a finite positive number",
    ):
        RetrievalPipelineConfig(**{field: value})
