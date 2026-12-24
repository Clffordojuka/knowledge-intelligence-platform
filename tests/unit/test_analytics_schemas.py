"""Regression coverage for public analytics contracts."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.api.schemas.analytics import (
    AnswerQualityAggregate,
    EvaluationReportList,
    EvaluationReportSummary,
    RequestLatencySummary,
    ScoreSummary,
)


def test_preserves_measured_zero_and_missing_measurements():
    zero = ScoreSummary(mean=0.0, count=5)
    missing = ScoreSummary(mean=None, count=0)

    assert zero.mean == 0
    assert missing.mean is None


@pytest.mark.parametrize(
    ("mean", "count"),
    [
        (-0.1, 1),
        (1.1, 1),
        (float("nan"), 1),
        (float("inf"), 1),
        (True, 1),
        (0.5, 0),
        (None, 1),
        (0.5, -1),
    ],
)
def test_rejects_invalid_score_measurements(mean, count):
    with pytest.raises(ValidationError):
        ScoreSummary(mean=mean, count=count)


def test_validates_existing_full_answer_quality_baseline():
    root = Path(__file__).resolve().parents[2]

    path = (
        root
        / "data"
        / "evaluation"
        / "answer_quality_results_section_aware_full30_baseline_v1.json"
    )

    report = json.loads(path.read_text(encoding="utf-8-sig"))

    overall = report["aggregate_metrics"]["overall"]

    # The legacy field is not duplicated in the public contract.
    overall["quality_metrics"].pop("required_fact_coverage")

    aggregate = AnswerQualityAggregate.model_validate(overall)

    assert aggregate.case_count == 30
    assert aggregate.assessable_behavior_count == 25
    assert aggregate.unassessable_behavior_count == 5
    assert aggregate.behavior_accuracy == 1

    assert aggregate.quality_metrics.lexical_fact_coverage.count == 19


def test_rejects_inconsistent_assessment_counts():
    with pytest.raises(ValidationError):
        AnswerQualityAggregate(
            case_count=10,
            assessable_behavior_count=8,
            unassessable_behavior_count=3,
            behavior_accuracy=1.0,
            quality_metrics={},
        )


def test_preserves_unassessable_behavior():
    result = AnswerQualityAggregate(
        case_count=5,
        assessable_behavior_count=0,
        unassessable_behavior_count=5,
        behavior_accuracy=None,
        quality_metrics={},
    )

    assert result.behavior_accuracy is None


def test_rejects_out_of_order_latency_measurements():
    with pytest.raises(ValidationError):
        RequestLatencySummary(
            count=10,
            mean_ms=250,
            median_ms=300,
            min_ms=100,
            max_ms=200,
        )


def test_accepts_valid_latency_measurements():
    result = RequestLatencySummary(
        count=10,
        mean_ms=250,
        median_ms=200,
        min_ms=100,
        max_ms=400,
    )

    assert result.mean_ms == 250


def report_summary(**changes):
    values = {
        "report_id": "answer-quality-baseline",
        "title": "Answer quality baseline",
        "kind": "answer_quality",
        "metric_family": "deterministic_answer_quality",
        "source_artifact": "baseline.json",
        "dataset_name": "benchmark",
        "dataset_version": "1.0",
        "sample_count": 30,
        "coverage": "full_dataset",
    }

    values.update(changes)

    return EvaluationReportSummary.model_validate(values)


def test_rejects_incompatible_report_metric_family():
    with pytest.raises(ValidationError):
        report_summary(metric_family="chunk_ranking")


def test_rejects_filesystem_paths_in_artifact_metadata():
    with pytest.raises(ValidationError):
        report_summary(source_artifact="../baseline.json")


def test_rejects_duplicate_report_identifiers():
    item = report_summary()

    with pytest.raises(ValidationError):
        EvaluationReportList(items=[item, item])


def test_rejects_unknown_default_report():
    with pytest.raises(ValidationError):
        EvaluationReportList(
            items=[report_summary()],
            default_report_id="missing",
        )


def test_accepts_valid_report_catalog():
    item = report_summary()

    catalog = EvaluationReportList(
        items=[item],
        default_report_id=item.report_id,
    )

    assert len(catalog.items) == 1
