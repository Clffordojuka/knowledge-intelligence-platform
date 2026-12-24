"""Normalize historical answer-quality evaluation artifacts."""

from pathlib import Path
from typing import Any

from app.analytics.loader import (
    EVALUATION_ROOT,
    ReportArtifactError,
    load_report_artifact,
    load_report_dataset,
)
from app.analytics.registry import ReportSpec, get_report_spec
from app.api.schemas.analytics import (
    AnswerQualityReportDetail,
    RetrievalConfigSnapshot,
)

QUALITY_METRICS = (
    "lexical_fact_coverage",
    "source_precision",
    "source_recall",
    "evidence_coverage",
)


def _object(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("Expected an object.")

    return value


def _array(value: Any) -> list[Any]:
    if not isinstance(value, list):
        raise ValueError("Expected an array.")

    return value


def _case_ids(
    cases: list[Any],
    *,
    id_field: str,
) -> set[str]:
    identifiers: set[str] = set()

    for item in cases:
        case_id = _object(item)[id_field]

        if not isinstance(case_id, str) or not case_id.strip():
            raise ValueError("Invalid evaluation case identifier.")

        if case_id in identifiers:
            raise ValueError("Duplicate evaluation case identifier.")

        identifiers.add(case_id)

    if not identifiers:
        raise ValueError("Evaluation cases cannot be empty.")

    return identifiers


def _determine_coverage(
    experiment: dict[str, Any],
    cases: list[Any],
    dataset: dict[str, Any],
) -> str:
    """Verify coverage using dataset identity and exact case IDs."""

    if (
        experiment["dataset_name"] != dataset["dataset_name"]
        or experiment["dataset_version"] != dataset["version"]
    ):
        raise ValueError("Evaluation dataset identity mismatch.")

    observed_ids = _case_ids(cases, id_field="case_id")
    dataset_ids = _case_ids(
        _array(dataset["cases"]),
        id_field="id",
    )

    if not observed_ids.issubset(dataset_ids):
        raise ValueError("Report contains unknown evaluation cases.")

    if observed_ids == dataset_ids:
        return "full_dataset"

    return "focused_subset"


def _normalize_aggregate(
    value: Any,
) -> dict[str, Any]:
    aggregate = _object(value)
    raw_metrics = _object(aggregate["quality_metrics"])

    quality_metrics: dict[str, Any] = {}

    for name in QUALITY_METRICS:
        raw_metric = raw_metrics.get(name)

        if raw_metric is None:
            quality_metrics[name] = None
            continue

        metric = _object(raw_metric)

        quality_metrics[name] = {
            "mean": metric["mean"],
            "count": metric["count"],
        }

    return {
        "case_count": aggregate["case_count"],
        "assessable_behavior_count": (
            aggregate["assessable_behavior_count"]
        ),
        "unassessable_behavior_count": (
            aggregate["unassessable_behavior_count"]
        ),
        "behavior_accuracy": aggregate["behavior_accuracy"],
        "quality_metrics": quality_metrics,
    }


def _normalize_case(value: Any) -> dict[str, Any]:
    case = _object(value)
    metrics = _object(case["metrics"])

    for field in (
        "case_id",
        "expected_behavior",
        "actual_status",
    ):
        if metrics[field] != case[field]:
            raise ValueError("Evaluation case metadata mismatch.")

    normalized = {
        "case_id": case["case_id"],
        "category": case["category"],
        "difficulty": case["difficulty"],
        "expected_behavior": case["expected_behavior"],
        "actual_status": case["actual_status"],
        "behavior_correct": metrics["behavior_correct"],
        "latency_ms": case.get("latency_ms"),
        "citation_count": len(_array(case["citations"])),
        "expected_sources_found_count": len(
            _array(metrics["expected_sources_found"])
        ),
        "unexpected_sources_count": len(
            _array(metrics["unexpected_sources"])
        ),
        "missing_evidence_count": len(
            _array(metrics["missing_evidence"])
        ),
    }

    for name in QUALITY_METRICS:
        normalized[name] = metrics.get(name)

    return normalized


def _normalize_operational_metrics(
    value: Any,
) -> dict[str, Any]:
    operational = _object(value)
    latency = _object(operational["request_latency"])

    if (
        operational.get("token_usage") is not None
        or operational.get("api_cost") is not None
    ):
        raise ValueError(
            "Unsupported operational measurement format."
        )

    return {
        "request_latency": {
            "count": latency["count"],
            "mean_ms": latency["mean_ms"],
            "median_ms": latency["median_ms"],
            "min_ms": latency["min_ms"],
            "max_ms": latency["max_ms"],
        },
        "token_usage": None,
        "api_cost": None,
        "token_and_cost_note": operational.get(
            "token_and_cost_note"
        ),
    }


def _normalize_retrieval_config(
    value: Any,
) -> dict[str, Any] | None:
    if value is None:
        return None

    config = _object(value)

    return {
        name: config[name]
        for name in RetrievalConfigSnapshot.model_fields
        if name in config
    }


def normalize_answer_quality_report(
    spec: ReportSpec,
    artifact: dict[str, Any],
    dataset: dict[str, Any],
) -> AnswerQualityReportDetail:
    """Project a stored evaluation into its public analytics contract."""

    try:
        if spec.metric_family != "deterministic_answer_quality":
            raise ValueError("Invalid answer-quality report family.")

        experiment = _object(artifact["experiment"])
        aggregate = _object(artifact["aggregate_metrics"])
        cases = _array(artifact["case_results"])

        case_count = experiment["case_count"]

        if type(case_count) is not int or case_count != len(cases):
            raise ValueError("Evaluation case count mismatch.")

        coverage = _determine_coverage(
            experiment,
            cases,
            dataset,
        )

        by_category = _object(aggregate["by_category"])

        return AnswerQualityReportDetail.model_validate({
            "summary": {
                "report_id": spec.report_id,
                "title": spec.title,
                "kind": spec.kind,
                "metric_family": spec.metric_family,
                "source_artifact": spec.artifact_filename,
                "dataset_name": experiment["dataset_name"],
                "dataset_version": experiment["dataset_version"],
                "generated_at": experiment.get("generated_at"),
                "sample_count": case_count,
                "coverage": coverage,
            },
            "method": experiment["method"],
            "chunking_strategy": experiment.get(
                "chunking_strategy"
            ),
            "corpus_document_count": (
                experiment["corpus_document_count"]
            ),
            "retrieval_config": _normalize_retrieval_config(
                experiment.get("retrieval_config")
            ),
            "quality_methodology": (
                experiment["quality_methodology"]
            ),
            "metric_definitions": experiment.get(
                "metric_definitions",
                {},
            ),
            "unimplemented_quality_dimensions": experiment.get(
                "unimplemented_quality_dimensions",
                {},
            ),
            "clarification_handling": (
                experiment["clarification_handling"]
            ),
            "operational_measurements": (
                experiment["operational_measurements"]
            ),
            "overall": _normalize_aggregate(
                aggregate["overall"]
            ),
            "by_category": {
                category: _normalize_aggregate(value)
                for category, value in by_category.items()
            },
            "operational_metrics": (
                _normalize_operational_metrics(
                    artifact["operational_metrics"]
                )
            ),
            "cases": [
                _normalize_case(case)
                for case in cases
            ],
        })

    except (KeyError, TypeError, ValueError) as exc:
        raise ReportArtifactError(
            "Answer-quality report is invalid or unsupported."
        ) from exc


def load_answer_quality_report(
    report_id: str,
    *,
    root: Path = EVALUATION_ROOT,
) -> AnswerQualityReportDetail:
    """Load and validate a registered answer-quality snapshot."""

    spec = get_report_spec(report_id)

    if spec.metric_family != "deterministic_answer_quality":
        raise ReportArtifactError(
            "Report is not an answer-quality snapshot."
        )

    return normalize_answer_quality_report(
        spec,
        load_report_artifact(report_id, root=root),
        load_report_dataset(report_id, root=root),
    )
