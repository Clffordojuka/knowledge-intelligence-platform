"""Regression tests for retrieval report contracts."""

import pytest
from pydantic import ValidationError

from app.api.schemas.analytics import (
    ChunkRankingMetrics,
    ChunkRankingReportDetail,
    ChunkRankingSeries,
    EvaluationReportSummary,
    EvidenceRetrievalMetrics,
    EvidenceRetrievalReportDetail,
    EvidenceRetrievalSeries,
    RetrievalLatencyMetrics,
)


def summary(family="chunk_ranking"):
    return EvaluationReportSummary(
        report_id="retrieval-benchmark",
        title="Retrieval benchmark",
        kind="retrieval",
        metric_family=family,
        source_artifact="retrieval_results.json",
        dataset_name="benchmark",
        dataset_version="2.0",
        sample_count=10,
        coverage="full_dataset",
    )


def ranking_series(variant=None):
    return ChunkRankingSeries(
        strategy="hybrid",
        chunking_variant=variant,
        metrics=ChunkRankingMetrics(
            precision_at_k=0.26,
            recall_at_k=1.0,
            mrr=0.95,
            ndcg_at_k=0.955,
        ),
    )


def evidence_metrics():
    return EvidenceRetrievalMetrics(
        recall_at_chunk_cutoffs=[
            {"cutoff": 5, "value": 0.8},
            {"cutoff": 10, "value": 1.0},
        ],
        hit_rate_at_chunk_cutoffs=[
            {"cutoff": 5, "value": 0.9},
        ],
        recall_at_character_budgets=[
            {"character_budget": 1000, "value": 0.7},
        ],
        mean_reciprocal_rank=0.85,
    )


def evidence_series(**changes):
    values = {
        "strategy": "hybrid",
        "chunking_variant": "section_aware",
        "condition": "retrieved_chunks",
        "metrics": evidence_metrics(),
    }

    values.update(changes)

    return EvidenceRetrievalSeries.model_validate(values)


def test_accepts_chunk_ranking_report():
    report = ChunkRankingReportDetail(
        summary=summary(),
        evaluation_cutoff=5,
        series=[ranking_series()],
    )

    assert report.evaluation_cutoff == 5
    assert report.series[0].metrics.recall_at_k == 1


def test_allows_comparison_between_chunking_variants():
    report = ChunkRankingReportDetail(
        summary=summary(),
        evaluation_cutoff=5,
        series=[
            ranking_series("character"),
            ranking_series("section_aware"),
        ],
    )

    assert len(report.series) == 2


def test_rejects_duplicate_ranking_series():
    with pytest.raises(ValidationError):
        ChunkRankingReportDetail(
            summary=summary(),
            evaluation_cutoff=5,
            series=[ranking_series(), ranking_series()],
        )


def test_rejects_incompatible_metric_family():
    with pytest.raises(ValidationError):
        ChunkRankingReportDetail(
            summary=summary("evidence_retrieval"),
            evaluation_cutoff=5,
            series=[ranking_series()],
        )


@pytest.mark.parametrize("cutoff", [0, -1, True])
def test_rejects_invalid_ranking_cutoff(cutoff):
    with pytest.raises(ValidationError):
        ChunkRankingReportDetail(
            summary=summary(),
            evaluation_cutoff=cutoff,
            series=[ranking_series()],
        )


def test_preserves_unavailable_latency():
    metrics = RetrievalLatencyMetrics(
        mean_latency_ms=25.0,
    )

    assert metrics.mean_latency_ms == 25
    assert metrics.median_latency_ms is None


def test_rejects_negative_latency():
    with pytest.raises(ValidationError):
        RetrievalLatencyMetrics(mean_latency_ms=-1)


def test_accepts_evidence_metrics():
    metrics = evidence_metrics()

    assert len(metrics.recall_at_chunk_cutoffs) == 2
    assert metrics.mean_reciprocal_rank == 0.85


def test_rejects_empty_evidence_measurements():
    with pytest.raises(ValidationError):
        EvidenceRetrievalMetrics()


def test_preserves_measured_zero_evidence_score():
    metrics = EvidenceRetrievalMetrics(
        mean_reciprocal_rank=0,
    )

    assert metrics.mean_reciprocal_rank == 0


def test_rejects_duplicate_chunk_cutoffs():
    with pytest.raises(ValidationError):
        EvidenceRetrievalMetrics(
            recall_at_chunk_cutoffs=[
                {"cutoff": 5, "value": 0.8},
                {"cutoff": 5, "value": 0.9},
            ],
        )


def test_rejects_duplicate_character_budgets():
    with pytest.raises(ValidationError):
        EvidenceRetrievalMetrics(
            recall_at_character_budgets=[
                {"character_budget": 1000, "value": 0.8},
                {"character_budget": 1000, "value": 0.9},
            ],
        )


def test_accepts_assembled_context_with_budget():
    result = evidence_series(
        condition="assembled_context",
        assembly_budget_characters=4000,
    )

    assert result.assembly_budget_characters == 4000


def test_rejects_assembled_context_without_budget():
    with pytest.raises(ValidationError):
        evidence_series(condition="assembled_context")


def test_rejects_budget_for_nonassembled_context():
    with pytest.raises(ValidationError):
        evidence_series(assembly_budget_characters=4000)


def test_accepts_evidence_retrieval_report():
    report = EvidenceRetrievalReportDetail(
        summary=summary("evidence_retrieval"),
        relevance_unit="evidence",
        series=[evidence_series()],
    )

    assert len(report.series) == 1


def test_rejects_duplicate_evidence_series():
    with pytest.raises(ValidationError):
        EvidenceRetrievalReportDetail(
            summary=summary("evidence_retrieval"),
            relevance_unit="evidence",
            series=[evidence_series(), evidence_series()],
        )
