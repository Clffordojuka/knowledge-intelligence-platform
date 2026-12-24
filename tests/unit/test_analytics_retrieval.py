import pytest

from app.analytics.loader import (
    ReportArtifactError,
    load_report_artifact,
    load_report_dataset,
)
from app.analytics.registry import (
    get_report_spec,
    list_report_specs,
)
from app.analytics.retrieval import (
    load_chunk_ranking_report,
    normalize_chunk_ranking_report,
)

RANKING_REPORT_IDS = [
    spec.report_id
    for spec in list_report_specs()
    if spec.metric_family == "chunk_ranking"
]


@pytest.fixture
def raw_baseline():
    report_id = "retrieval-v2"

    return (
        get_report_spec(report_id),
        load_report_artifact(report_id),
        load_report_dataset(report_id),
    )


@pytest.mark.parametrize("report_id", RANKING_REPORT_IDS)
def test_registered_ranking_reports_normalize(report_id):
    detail = load_chunk_ranking_report(report_id)

    assert detail.summary.report_id == report_id
    assert detail.summary.kind == "retrieval"
    assert detail.summary.metric_family == "chunk_ranking"
    assert detail.summary.coverage == "full_dataset"
    assert detail.summary.sample_count == 10
    assert detail.evaluation_cutoff == 5
    assert detail.summary.generated_at is None


def test_baseline_strategies_are_preserved():
    detail = load_chunk_ranking_report("retrieval-v2")

    assert len(detail.series) == 4

    assert {series.strategy for series in detail.series} == {
        "semantic",
        "bm25",
        "hybrid",
        "hybrid_reranked",
    }


def test_baseline_ranking_metrics_are_preserved():
    detail = load_chunk_ranking_report("retrieval-v2")

    strategies = {
        item.strategy: item
        for item in detail.series
    }

    assert strategies["semantic"].metrics.precision_at_k == 0.26
    assert strategies["semantic"].metrics.recall_at_k == 1.0
    assert strategies["semantic"].metrics.mrr == 0.9

    assert strategies[
        "hybrid_reranked"
    ].metrics.ndcg_at_k == pytest.approx(
        0.9630929753571458
    )

    assert strategies[
        "bm25"
    ].latency.mean_latency_ms == pytest.approx(8.2034)


def test_unrecorded_baseline_metadata_remains_unavailable():
    detail = load_chunk_ranking_report("retrieval-v2")

    assert detail.configuration is None
    assert detail.latency_methodology is None

    for item in detail.series:
        assert item.chunking_variant is None
        assert item.latency.median_latency_ms is None


def test_reliability_experiment_configuration():
    detail = load_chunk_ranking_report(
        "retrieval-reliability"
    )

    assert len(detail.series) == 6

    configuration = detail.configuration

    assert configuration is not None
    assert configuration.warmup_runs_per_strategy == 1
    assert configuration.measured_trials_per_strategy == 5
    assert configuration.random_seed == 42
    assert configuration.randomized_order is True
    assert configuration.top_k == 5
    assert detail.latency_methodology is not None


def test_repeated_trial_latency_metrics_are_preserved():
    detail = load_chunk_ranking_report(
        "retrieval-reliability"
    )

    for item in detail.series:
        assert item.latency.mean_latency_ms is not None
        assert item.latency.median_latency_ms is not None

        assert (
            item.latency.overall_trial_mean_latency_ms
            is not None
        )

        assert (
            item.latency.overall_trial_median_latency_ms
            is not None
        )


def test_chunking_comparison_preserves_both_variants():
    detail = load_chunk_ranking_report(
        "retrieval-section-aware"
    )

    assert len(detail.series) == 12

    character = {
        item.strategy
        for item in detail.series
        if item.chunking_variant == "character"
    }

    section_aware = {
        item.strategy
        for item in detail.series
        if item.chunking_variant == "section_aware"
    }

    assert len(character) == 6
    assert character == section_aware


def test_chunking_comparison_preserves_recorded_metrics():
    report_id = "retrieval-section-aware"

    detail = load_chunk_ranking_report(report_id)
    raw = load_report_artifact(report_id)

    for item in detail.series:
        key = (
            "baseline_aggregate_metrics"
            if item.chunking_variant == "character"
            else "section_aware_aggregate_metrics"
        )

        metrics = raw[key][item.strategy]

        assert item.metrics.mrr == metrics["mrr"]
        assert item.metrics.ndcg_at_k == metrics["ndcg_at_5"]


def test_public_report_omits_raw_retrieval_results():
    detail = load_chunk_ranking_report("retrieval-v2")
    payload = detail.model_dump(mode="json")

    assert "query_results" not in payload
    assert "corpus_documents" not in payload
    assert "aggregate_metrics" not in payload

    for item in payload["series"]:
        assert "retrieved_chunk_ids" not in item
        assert "retrieved_document_ids" not in item


def test_focused_query_subset_is_identified(raw_baseline):
    spec, artifact, dataset = raw_baseline

    artifact["query_results"] = artifact["query_results"][:2]
    artifact["query_count"] = 2

    detail = normalize_chunk_ranking_report(
        spec,
        artifact,
        dataset,
    )

    assert detail.summary.coverage == "focused_subset"
    assert detail.summary.sample_count == 2


def test_unknown_query_is_rejected(raw_baseline):
    spec, artifact, dataset = raw_baseline

    artifact["query_results"][0]["query_id"] = "unknown"

    with pytest.raises(ReportArtifactError):
        normalize_chunk_ranking_report(
            spec,
            artifact,
            dataset,
        )


def test_duplicate_query_is_rejected(raw_baseline):
    spec, artifact, dataset = raw_baseline

    artifact["query_results"][1]["query_id"] = (
        artifact["query_results"][0]["query_id"]
    )

    with pytest.raises(ReportArtifactError):
        normalize_chunk_ranking_report(
            spec,
            artifact,
            dataset,
        )


def test_duplicate_dataset_query_is_rejected(raw_baseline):
    spec, artifact, dataset = raw_baseline

    dataset["queries"].append(dataset["queries"][0])

    with pytest.raises(ReportArtifactError):
        normalize_chunk_ranking_report(
            spec,
            artifact,
            dataset,
        )


def test_dataset_identity_mismatch_is_rejected(raw_baseline):
    spec, artifact, dataset = raw_baseline

    dataset["version"] = "invalid"

    with pytest.raises(ReportArtifactError):
        normalize_chunk_ranking_report(
            spec,
            artifact,
            dataset,
        )


def test_query_count_mismatch_is_rejected(raw_baseline):
    spec, artifact, dataset = raw_baseline

    artifact["query_count"] = 11

    with pytest.raises(ReportArtifactError):
        normalize_chunk_ranking_report(
            spec,
            artifact,
            dataset,
        )


def test_missing_query_strategy_is_rejected(raw_baseline):
    spec, artifact, dataset = raw_baseline

    artifact["query_results"][0]["strategies"].pop("bm25")

    with pytest.raises(ReportArtifactError):
        normalize_chunk_ranking_report(
            spec,
            artifact,
            dataset,
        )


def test_invalid_ranking_measurement_is_rejected(raw_baseline):
    spec, artifact, dataset = raw_baseline

    artifact["aggregate_metrics"]["semantic"]["mrr"] = 1.5

    with pytest.raises(ReportArtifactError):
        normalize_chunk_ranking_report(
            spec,
            artifact,
            dataset,
        )


def test_missing_ranking_measurement_is_rejected(raw_baseline):
    spec, artifact, dataset = raw_baseline

    artifact["aggregate_metrics"]["semantic"].pop(
        "precision_at_5"
    )

    with pytest.raises(ReportArtifactError):
        normalize_chunk_ranking_report(
            spec,
            artifact,
            dataset,
        )


def test_missing_latency_remains_unavailable(raw_baseline):
    spec, artifact, dataset = raw_baseline

    artifact["aggregate_metrics"]["semantic"].pop(
        "mean_latency_ms"
    )

    detail = normalize_chunk_ranking_report(
        spec,
        artifact,
        dataset,
    )

    semantic = next(
        item
        for item in detail.series
        if item.strategy == "semantic"
    )

    assert semantic.latency is None


def test_zero_latency_is_preserved(raw_baseline):
    spec, artifact, dataset = raw_baseline

    artifact["aggregate_metrics"]["semantic"][
        "mean_latency_ms"
    ] = 0.0

    detail = normalize_chunk_ranking_report(
        spec,
        artifact,
        dataset,
    )

    semantic = next(
        item
        for item in detail.series
        if item.strategy == "semantic"
    )

    assert semantic.latency.mean_latency_ms == 0.0


def test_inconsistent_comparison_strategies_are_rejected():
    report_id = "retrieval-section-aware"

    artifact = load_report_artifact(report_id)

    artifact["baseline_aggregate_metrics"].pop("semantic")

    with pytest.raises(ReportArtifactError):
        normalize_chunk_ranking_report(
            get_report_spec(report_id),
            artifact,
            load_report_dataset(report_id),
        )


def test_evidence_report_cannot_use_chunk_ranking_adapter():
    with pytest.raises(ReportArtifactError):
        load_chunk_ranking_report(
            "retrieval-chunking-invariant"
        )
