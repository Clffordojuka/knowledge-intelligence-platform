import pytest

from app.analytics.loader import (
    ReportArtifactError,
    load_report_artifact,
    load_report_dataset,
)
from app.analytics.registry import get_report_spec
from app.analytics.retrieval import (
    load_evidence_retrieval_report,
    normalize_evidence_retrieval_report,
)

REPORT_ID = "retrieval-chunking-invariant"


@pytest.fixture
def detail():
    return load_evidence_retrieval_report(REPORT_ID)


@pytest.fixture
def raw_report():
    return (
        get_report_spec(REPORT_ID),
        load_report_artifact(REPORT_ID),
        load_report_dataset(REPORT_ID),
    )


def test_evidence_report_normalizes(detail):
    assert detail.summary.report_id == REPORT_ID
    assert detail.summary.metric_family == "evidence_retrieval"
    assert detail.summary.kind == "retrieval"
    assert detail.summary.coverage == "full_dataset"
    assert detail.summary.sample_count == 10
    assert detail.summary.generated_at is None


def test_both_chunking_variants_are_preserved(detail):
    assert len(detail.series) == 12

    assert {
        item.chunking_variant
        for item in detail.series
    } == {
        "character",
        "section_aware",
    }

    assert all(
        item.condition == "retrieved_chunks"
        for item in detail.series
    )

    assert all(
        item.assembly_budget_characters is None
        for item in detail.series
    )


def test_chunk_cutoffs_are_preserved(detail):
    for item in detail.series:
        assert [
            score.cutoff
            for score in item.metrics.recall_at_chunk_cutoffs
        ] == [5, 10, 20]

        assert [
            score.cutoff
            for score in item.metrics.hit_rate_at_chunk_cutoffs
        ] == [5]


def test_context_character_budgets_are_preserved(detail):
    for item in detail.series:
        assert [
            score.character_budget
            for score in item.metrics.recall_at_character_budgets
        ] == [1000, 2000, 4000]


def test_evidence_measurements_match_source_artifact(
    detail,
    raw_report,
):
    _, artifact, _ = raw_report

    for item in detail.series:
        metrics = artifact["aggregate_metrics"][
            item.chunking_variant
        ][item.strategy]

        for score in item.metrics.recall_at_chunk_cutoffs:
            assert score.value == metrics[
                f"evidence_recall_at_{score.cutoff}"
            ]

        for score in item.metrics.hit_rate_at_chunk_cutoffs:
            assert score.value == metrics[
                f"evidence_hit_rate_at_{score.cutoff}"
            ]

        for score in item.metrics.recall_at_character_budgets:
            assert score.value == metrics[
                f"evidence_recall_at_{score.character_budget}_characters"
            ]

        assert item.metrics.mean_reciprocal_rank == metrics[
            "evidence_mean_reciprocal_rank"
        ]


def test_historical_methodology_is_preserved(detail):
    assert detail.relevance_unit == "source_document_evidence_span"
    assert detail.methodology is not None
    assert detail.latency_methodology is not None
    assert detail.configuration is not None
    assert detail.configuration.retrieval_limit == 24


def test_raw_queries_and_evidence_are_not_exposed(detail):
    payload = detail.model_dump(mode="json")

    assert "query_results" not in payload
    assert "corpus_variants" not in payload
    assert "aggregate_metrics" not in payload

    for item in payload["series"]:
        assert "retrieved_chunks" not in item
        assert "evidence" not in item


def test_mismatched_comparison_query_sets_are_rejected(
    raw_report,
):
    spec, artifact, dataset = raw_report

    artifact["query_count"] = 2

    results = artifact["query_results"]

    results["character"] = results["character"][:2]
    results["section_aware"] = results["section_aware"][-2:]

    with pytest.raises(ReportArtifactError):
        normalize_evidence_retrieval_report(
            spec,
            artifact,
            dataset,
        )


def test_missing_comparison_variant_is_rejected(raw_report):
    spec, artifact, dataset = raw_report

    artifact["aggregate_metrics"].pop("character")

    with pytest.raises(ReportArtifactError):
        normalize_evidence_retrieval_report(
            spec,
            artifact,
            dataset,
        )


def test_unknown_query_identifier_is_rejected(raw_report):
    spec, artifact, dataset = raw_report

    artifact["query_results"]["character"][0][
        "query_id"
    ] = "unknown"

    with pytest.raises(ReportArtifactError):
        normalize_evidence_retrieval_report(
            spec,
            artifact,
            dataset,
        )


def test_duplicate_chunk_cutoffs_are_rejected(raw_report):
    spec, artifact, dataset = raw_report

    artifact["experiment"]["chunk_cutoffs"].append(5)

    with pytest.raises(ReportArtifactError):
        normalize_evidence_retrieval_report(
            spec,
            artifact,
            dataset,
        )


def test_invalid_character_budget_is_rejected(raw_report):
    spec, artifact, dataset = raw_report

    artifact["experiment"]["context_character_budgets"][0] = 0

    with pytest.raises(ReportArtifactError):
        normalize_evidence_retrieval_report(
            spec,
            artifact,
            dataset,
        )


def test_missing_required_evidence_score_is_rejected(
    raw_report,
):
    spec, artifact, dataset = raw_report

    artifact["aggregate_metrics"]["character"]["semantic"].pop(
        "evidence_recall_at_5"
    )

    with pytest.raises(ReportArtifactError):
        normalize_evidence_retrieval_report(
            spec,
            artifact,
            dataset,
        )


def test_invalid_evidence_score_is_rejected(raw_report):
    spec, artifact, dataset = raw_report

    artifact["aggregate_metrics"]["character"]["semantic"][
        "evidence_recall_at_5"
    ] = 2.0

    with pytest.raises(ReportArtifactError):
        normalize_evidence_retrieval_report(
            spec,
            artifact,
            dataset,
        )


def test_missing_comparison_strategy_is_rejected(raw_report):
    spec, artifact, dataset = raw_report

    artifact["aggregate_metrics"]["character"].pop("semantic")

    with pytest.raises(ReportArtifactError):
        normalize_evidence_retrieval_report(
            spec,
            artifact,
            dataset,
        )


def test_chunk_ranking_report_cannot_use_evidence_adapter():
    with pytest.raises(ReportArtifactError):
        load_evidence_retrieval_report("retrieval-v2")


def test_missing_latency_is_not_fabricated(raw_report):
    spec, artifact, dataset = raw_report

    metrics = artifact["aggregate_metrics"][
        "character"
    ]["semantic"]

    for key in (
        "mean_latency_ms",
        "median_latency_ms",
        "overall_trial_mean_latency_ms",
        "overall_trial_median_latency_ms",
    ):
        metrics.pop(key, None)

    detail = normalize_evidence_retrieval_report(
        spec,
        artifact,
        dataset,
    )

    series = next(
        item
        for item in detail.series
        if item.chunking_variant == "character"
        and item.strategy == "semantic"
    )

    assert series.latency is None


def test_zero_evidence_score_is_preserved(raw_report):
    spec, artifact, dataset = raw_report

    artifact["aggregate_metrics"]["character"]["semantic"][
        "evidence_recall_at_5"
    ] = 0.0

    detail = normalize_evidence_retrieval_report(
        spec,
        artifact,
        dataset,
    )

    series = next(
        item
        for item in detail.series
        if item.chunking_variant == "character"
        and item.strategy == "semantic"
    )

    assert series.metrics.recall_at_chunk_cutoffs[0].value == 0.0
