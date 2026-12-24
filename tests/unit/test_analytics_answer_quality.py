import pytest

from app.analytics.answer_quality import (
    load_answer_quality_report,
    normalize_answer_quality_report,
)
from app.analytics.loader import (
    ReportArtifactError,
    load_report_artifact,
    load_report_dataset,
)
from app.analytics.registry import (
    DEFAULT_REPORT_ID,
    get_report_spec,
    list_report_specs,
)

ANSWER_REPORT_IDS = [
    spec.report_id
    for spec in list_report_specs()
    if spec.kind == "answer_quality"
]


@pytest.fixture
def baseline():
    return load_answer_quality_report(DEFAULT_REPORT_ID)


@pytest.fixture
def raw_baseline():
    return (
        get_report_spec(DEFAULT_REPORT_ID),
        load_report_artifact(DEFAULT_REPORT_ID),
        load_report_dataset(DEFAULT_REPORT_ID),
    )


@pytest.mark.parametrize("report_id", ANSWER_REPORT_IDS)
def test_registered_answer_quality_reports_normalize(report_id):
    detail = load_answer_quality_report(report_id)

    assert detail.summary.report_id == report_id
    assert detail.summary.kind == "answer_quality"
    assert detail.summary.sample_count == len(detail.cases)
    assert detail.overall.case_count == len(detail.cases)


def test_baseline_coverage_is_full_dataset(baseline):
    assert baseline.summary.coverage == "full_dataset"
    assert baseline.summary.sample_count == 30


def test_baseline_behavior_accuracy(baseline):
    assert baseline.overall.behavior_accuracy == 1.0
    assert baseline.overall.assessable_behavior_count == 25
    assert baseline.overall.unassessable_behavior_count == 5


def test_baseline_quality_metric_denominators(baseline):
    quality = baseline.overall.quality_metrics

    assert quality.lexical_fact_coverage.count == 19
    assert quality.source_precision.count == 19
    assert quality.source_recall.count == 19
    assert quality.evidence_coverage.count == 19


def test_baseline_quality_measurements(baseline):
    quality = baseline.overall.quality_metrics

    assert quality.lexical_fact_coverage.mean == pytest.approx(
        0.257895,
        abs=0.000001,
    )

    assert quality.source_recall.mean == pytest.approx(
        0.973684,
        abs=0.000001,
    )

    assert quality.evidence_coverage.mean == pytest.approx(
        0.947368,
        abs=0.000001,
    )


def test_baseline_operational_measurements(baseline):
    operational = baseline.operational_metrics

    assert operational.request_latency.count == 30
    assert operational.request_latency.mean_ms > 0
    assert operational.token_usage is None
    assert operational.api_cost is None


def test_unassessable_behavior_is_not_zero(baseline):
    ambiguous = baseline.by_category["ambiguous"]

    assert ambiguous.case_count == 5
    assert ambiguous.assessable_behavior_count == 0
    assert ambiguous.behavior_accuracy is None


@pytest.mark.parametrize(
    "report_id",
    [
        report_id
        for report_id in ANSWER_REPORT_IDS
        if report_id != DEFAULT_REPORT_ID
    ],
)
def test_focused_reports_are_not_full_dataset(report_id):
    detail = load_answer_quality_report(report_id)

    assert detail.summary.coverage == "focused_subset"
    assert detail.summary.sample_count < 30


def test_historical_retrieval_configuration_is_preserved(
    baseline,
):
    assert baseline.retrieval_config is not None
    assert baseline.retrieval_config.retrieval_limit == 10
    assert baseline.retrieval_config.candidate_limit == 20
    assert baseline.retrieval_config.rerank is False


def test_public_cases_omit_raw_answers_and_citations(
    baseline,
):
    payload = baseline.model_dump(mode="json")

    assert "corpus_documents" not in payload
    assert "source_filename_mapping" not in payload

    for case in payload["cases"]:
        assert "answer" not in case
        assert "citations" not in case
        assert "expected_sources_found" not in case
        assert "missing_evidence" not in case
        assert "unexpected_sources" not in case

        assert "citation_count" in case
        assert "missing_evidence_count" in case


def test_case_citation_counts_match_artifact(
    baseline,
    raw_baseline,
):
    _, artifact, _ = raw_baseline

    raw_cases = {
        case["case_id"]: case
        for case in artifact["case_results"]
    }

    for case in baseline.cases:
        assert case.citation_count == len(
            raw_cases[case.case_id]["citations"]
        )


def test_dataset_identity_mismatch_is_rejected(raw_baseline):
    spec, artifact, dataset = raw_baseline

    dataset["version"] = "invalid-version"

    with pytest.raises(ReportArtifactError):
        normalize_answer_quality_report(
            spec,
            artifact,
            dataset,
        )


def test_unknown_case_identifier_is_rejected(raw_baseline):
    spec, artifact, dataset = raw_baseline

    case = artifact["case_results"][0]
    case["case_id"] = "unknown-case"
    case["metrics"]["case_id"] = "unknown-case"

    with pytest.raises(ReportArtifactError):
        normalize_answer_quality_report(
            spec,
            artifact,
            dataset,
        )


def test_duplicate_case_identifier_is_rejected(raw_baseline):
    spec, artifact, dataset = raw_baseline

    artifact["case_results"][1] = artifact["case_results"][0]

    with pytest.raises(ReportArtifactError):
        normalize_answer_quality_report(
            spec,
            artifact,
            dataset,
        )


def test_duplicate_dataset_identifier_is_rejected(
    raw_baseline,
):
    spec, artifact, dataset = raw_baseline

    dataset["cases"].append(dataset["cases"][0])

    with pytest.raises(ReportArtifactError):
        normalize_answer_quality_report(
            spec,
            artifact,
            dataset,
        )


def test_inconsistent_case_count_is_rejected(raw_baseline):
    spec, artifact, dataset = raw_baseline

    artifact["experiment"]["case_count"] = 31

    with pytest.raises(ReportArtifactError):
        normalize_answer_quality_report(
            spec,
            artifact,
            dataset,
        )


def test_invalid_quality_score_is_rejected(raw_baseline):
    spec, artifact, dataset = raw_baseline

    artifact["aggregate_metrics"]["overall"][
        "quality_metrics"
    ]["source_recall"]["mean"] = 1.5

    with pytest.raises(ReportArtifactError):
        normalize_answer_quality_report(
            spec,
            artifact,
            dataset,
        )


def test_inconsistent_case_metadata_is_rejected(raw_baseline):
    spec, artifact, dataset = raw_baseline

    artifact["case_results"][0]["metrics"][
        "case_id"
    ] = "different-case"

    with pytest.raises(ReportArtifactError):
        normalize_answer_quality_report(
            spec,
            artifact,
            dataset,
        )


def test_unsupported_cost_measurements_are_not_discarded(
    raw_baseline,
):
    spec, artifact, dataset = raw_baseline

    artifact["operational_metrics"]["api_cost"] = {
        "total_cost": 0.01,
    }

    with pytest.raises(ReportArtifactError):
        normalize_answer_quality_report(
            spec,
            artifact,
            dataset,
        )


def test_missing_lexical_metric_is_not_replaced_by_alias(
    raw_baseline,
):
    spec, artifact, dataset = raw_baseline

    for aggregate in [
        artifact["aggregate_metrics"]["overall"],
        *artifact["aggregate_metrics"]["by_category"].values(),
    ]:
        aggregate["quality_metrics"].pop(
            "lexical_fact_coverage",
            None,
        )

    for case in artifact["case_results"]:
        case["metrics"].pop("lexical_fact_coverage", None)

    detail = normalize_answer_quality_report(
        spec,
        artifact,
        dataset,
    )

    assert detail.overall.quality_metrics.lexical_fact_coverage is None

    assert all(
        case.lexical_fact_coverage is None
        for case in detail.cases
    )


def test_retrieval_report_cannot_use_answer_quality_adapter():
    with pytest.raises(ReportArtifactError):
        load_answer_quality_report("retrieval-v2")
