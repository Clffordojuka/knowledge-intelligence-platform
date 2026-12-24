"""Normalize historical retrieval evaluation artifacts."""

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
    ChunkRankingReportDetail,
    EvidenceRetrievalReportDetail,
    RetrievalExperimentConfig,
    RetrievalLatencyMetrics,
)


def _object(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("Expected an object.")

    return value


def _query_ids(
    rows: Any,
    *,
    id_field: str,
) -> set[str]:
    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected non-empty evaluation queries.")

    identifiers: set[str] = set()

    for row in rows:
        query_id = _object(row)[id_field]

        if not isinstance(query_id, str) or not query_id.strip():
            raise ValueError("Invalid evaluation query identifier.")

        if query_id in identifiers:
            raise ValueError("Duplicate evaluation query identifier.")

        identifiers.add(query_id)

    return identifiers


def _determine_coverage(
    artifact: dict[str, Any],
    dataset: dict[str, Any],
    query_results: Any,
) -> str:
    if (
        artifact["dataset_name"] != dataset["dataset_name"]
        or artifact["dataset_version"] != dataset["version"]
    ):
        raise ValueError("Retrieval dataset identity mismatch.")

    expected_ids = _query_ids(
        dataset["queries"],
        id_field="id",
    )

    observed_ids = _query_ids(
        query_results,
        id_field="query_id",
    )

    query_count = artifact["query_count"]

    if (
        type(query_count) is not int
        or query_count != len(observed_ids)
    ):
        raise ValueError("Retrieval query count mismatch.")

    if not observed_ids.issubset(expected_ids):
        raise ValueError("Unknown evaluation query identifier.")

    if observed_ids == expected_ids:
        return "full_dataset"

    return "focused_subset"


def _validate_query_strategies(
    query_results: list[Any],
    expected_strategies: set[str],
) -> None:
    for row in query_results:
        strategies = _object(
            _object(row)["strategies"]
        )

        if set(strategies) != expected_strategies:
            raise ValueError("Retrieval strategy coverage mismatch.")


def _normalize_configuration(
    experiment: dict[str, Any],
) -> dict[str, Any] | None:
    configuration = {
        name: experiment[name]
        for name in RetrievalExperimentConfig.model_fields
        if name in experiment
    }

    return configuration or None


def _normalize_latency(
    metrics: dict[str, Any],
) -> dict[str, Any] | None:
    measurements = {
        name: metrics[name]
        for name in RetrievalLatencyMetrics.model_fields
        if name in metrics and metrics[name] is not None
    }

    return measurements or None


def _report_summary(
    spec: ReportSpec,
    artifact: dict[str, Any],
    coverage: str,
) -> dict[str, Any]:
    return {
        "report_id": spec.report_id,
        "title": spec.title,
        "kind": spec.kind,
        "metric_family": spec.metric_family,
        "source_artifact": spec.artifact_filename,
        "dataset_name": artifact["dataset_name"],
        "dataset_version": artifact["dataset_version"],
        "generated_at": artifact.get("generated_at"),
        "sample_count": artifact["query_count"],
        "coverage": coverage,
    }


def _normalize_ranking_series(
    aggregates: dict[str, Any],
    *,
    cutoff: int,
    chunking_variant: str | None,
) -> list[dict[str, Any]]:
    series = []

    for strategy, value in aggregates.items():
        metrics = _object(value)

        series.append({
            "strategy": strategy,
            "chunking_variant": chunking_variant,
            "metrics": {
                "precision_at_k": metrics[
                    f"precision_at_{cutoff}"
                ],
                "recall_at_k": metrics[
                    f"recall_at_{cutoff}"
                ],
                "mrr": metrics["mrr"],
                "ndcg_at_k": metrics[
                    f"ndcg_at_{cutoff}"
                ],
            },
            "latency": _normalize_latency(metrics),
        })

    if not series:
        raise ValueError("Retrieval metrics cannot be empty.")

    return series


def normalize_chunk_ranking_report(
    spec: ReportSpec,
    artifact: dict[str, Any],
    dataset: dict[str, Any],
) -> ChunkRankingReportDetail:
    """Project chunk-ranking experiments into the public contract."""

    try:
        if spec.metric_family != "chunk_ranking":
            raise ValueError("Invalid chunk-ranking report family.")

        experiment = _object(
            artifact.get("experiment", {})
        )

        cutoff = artifact["evaluation_cutoff"]

        if type(cutoff) is not int or cutoff <= 0:
            raise ValueError("Invalid ranking evaluation cutoff.")

        if (
            "top_k" in experiment
            and experiment["top_k"] != cutoff
        ):
            raise ValueError("Ranking cutoff metadata mismatch.")

        query_results = artifact["query_results"]

        coverage = _determine_coverage(
            artifact,
            dataset,
            query_results,
        )

        if spec.report_id == "retrieval-section-aware":
            baseline = _object(
                artifact["baseline_aggregate_metrics"]
            )

            section_aware = _object(
                artifact["section_aware_aggregate_metrics"]
            )

            if set(baseline) != set(section_aware):
                raise ValueError(
                    "Comparison strategies do not match."
                )

            if (
                experiment["baseline_chunking_strategy"]
                != "character"
                or experiment["chunking_strategy"]
                != "section_aware"
            ):
                raise ValueError("Invalid chunking comparison.")

            expected_strategies = set(section_aware)

            series = [
                *_normalize_ranking_series(
                    baseline,
                    cutoff=cutoff,
                    chunking_variant="character",
                ),
                *_normalize_ranking_series(
                    section_aware,
                    cutoff=cutoff,
                    chunking_variant="section_aware",
                ),
            ]

        else:
            aggregates = _object(
                artifact["aggregate_metrics"]
            )

            expected_strategies = set(aggregates)

            series = _normalize_ranking_series(
                aggregates,
                cutoff=cutoff,
                chunking_variant=experiment.get(
                    "chunking_strategy"
                ),
            )

        if "strategies" in experiment:
            declared = experiment["strategies"]

            if (
                not isinstance(declared, list)
                or len(declared) != len(expected_strategies)
                or set(declared) != expected_strategies
            ):
                raise ValueError(
                    "Declared retrieval strategies do not match."
                )

        _validate_query_strategies(
            query_results,
            expected_strategies,
        )

        return ChunkRankingReportDetail.model_validate({
            "summary": _report_summary(
                spec,
                artifact,
                coverage,
            ),
            "evaluation_cutoff": cutoff,
            "methodology": experiment.get("purpose"),
            "latency_methodology": experiment.get(
                "latency_methodology"
            ),
            "configuration": _normalize_configuration(
                experiment
            ),
            "series": series,
        })

    except (KeyError, TypeError, ValueError) as exc:
        raise ReportArtifactError(
            "Chunk-ranking report is invalid or unsupported."
        ) from exc


def load_chunk_ranking_report(
    report_id: str,
    *,
    root: Path = EVALUATION_ROOT,
) -> ChunkRankingReportDetail:
    """Load and validate a registered chunk-ranking snapshot."""

    spec = get_report_spec(report_id)

    if spec.metric_family != "chunk_ranking":
        raise ReportArtifactError(
            "Report is not a chunk-ranking snapshot."
        )

    return normalize_chunk_ranking_report(
        spec,
        load_report_artifact(report_id, root=root),
        load_report_dataset(report_id, root=root),
    )

def _positive_integer_values(value: Any) -> list[int]:
    if not isinstance(value, list) or not value:
        raise ValueError("Expected non-empty evaluation cutoffs.")

    if any(
        type(item) is not int or item <= 0
        for item in value
    ):
        raise ValueError("Invalid evaluation cutoff or budget.")

    if len(set(value)) != len(value):
        raise ValueError("Duplicate evaluation cutoff or budget.")

    return sorted(value)


def _normalize_evidence_metrics(
    value: Any,
    *,
    cutoffs: list[int],
    character_budgets: list[int],
) -> dict[str, Any]:
    metrics = _object(value)

    return {
        "recall_at_chunk_cutoffs": [
            {
                "cutoff": cutoff,
                "value": metrics[
                    f"evidence_recall_at_{cutoff}"
                ],
            }
            for cutoff in cutoffs
        ],
        "hit_rate_at_chunk_cutoffs": [
            {
                "cutoff": cutoff,
                "value": metrics[
                    f"evidence_hit_rate_at_{cutoff}"
                ],
            }
            for cutoff in cutoffs
            if f"evidence_hit_rate_at_{cutoff}" in metrics
        ],
        "recall_at_character_budgets": [
            {
                "character_budget": budget,
                "value": metrics[
                    f"evidence_recall_at_{budget}_characters"
                ],
            }
            for budget in character_budgets
        ],
        "mean_reciprocal_rank": metrics[
            "evidence_mean_reciprocal_rank"
        ],
    }


def normalize_evidence_retrieval_report(
    spec: ReportSpec,
    artifact: dict[str, Any],
    dataset: dict[str, Any],
) -> EvidenceRetrievalReportDetail:
    """Normalize a chunking-invariant evidence retrieval snapshot."""

    try:
        if spec.metric_family != "evidence_retrieval":
            raise ValueError("Invalid evidence report family.")

        experiment = _object(artifact["experiment"])

        relevance_unit = experiment["relevance_unit"]

        if relevance_unit != "source_document_evidence_span":
            raise ValueError("Unsupported evidence relevance unit.")

        cutoffs = _positive_integer_values(
            experiment["chunk_cutoffs"]
        )

        character_budgets = _positive_integer_values(
            experiment["context_character_budgets"]
        )

        aggregates = _object(
            artifact["aggregate_metrics"]
        )

        query_results = _object(
            artifact["query_results"]
        )

        expected_variants = {
            "character",
            "section_aware",
        }

        if (
            set(aggregates) != expected_variants
            or set(query_results) != expected_variants
        ):
            raise ValueError("Invalid corpus comparison variants.")

        declared_strategies = experiment["strategies"]

        if (
            not isinstance(declared_strategies, list)
            or not declared_strategies
            or len(set(declared_strategies))
            != len(declared_strategies)
        ):
            raise ValueError("Invalid declared strategies.")

        expected_strategies = set(declared_strategies)

        reference_ids = None
        coverage = None
        series: list[dict[str, Any]] = []

        for variant in ("character", "section_aware"):
            variant_results = query_results[variant]

            variant_coverage = _determine_coverage(
                artifact,
                dataset,
                variant_results,
            )

            variant_ids = _query_ids(
                variant_results,
                id_field="query_id",
            )

            if reference_ids is None:
                reference_ids = variant_ids
                coverage = variant_coverage
            elif (
                variant_ids != reference_ids
                or variant_coverage != coverage
            ):
                raise ValueError(
                    "Corpus comparison query sets do not match."
                )

            variant_aggregates = _object(
                aggregates[variant]
            )

            if set(variant_aggregates) != expected_strategies:
                raise ValueError(
                    "Corpus comparison strategies do not match."
                )

            _validate_query_strategies(
                variant_results,
                expected_strategies,
            )

            for strategy, value in variant_aggregates.items():
                metrics = _object(value)

                series.append({
                    "strategy": strategy,
                    "chunking_variant": variant,
                    "condition": "retrieved_chunks",
                    "assembly_budget_characters": None,
                    "metrics": _normalize_evidence_metrics(
                        metrics,
                        cutoffs=cutoffs,
                        character_budgets=character_budgets,
                    ),
                    "latency": _normalize_latency(metrics),
                })

        if coverage is None:
            raise ValueError("Missing evidence evaluation coverage.")

        return EvidenceRetrievalReportDetail.model_validate({
            "summary": _report_summary(
                spec,
                artifact,
                coverage,
            ),
            "relevance_unit": relevance_unit,
            "methodology": experiment.get("purpose"),
            "latency_methodology": experiment.get(
                "latency_methodology"
            ),
            "configuration": _normalize_configuration(
                experiment
            ),
            "series": series,
        })

    except (KeyError, TypeError, ValueError) as exc:
        raise ReportArtifactError(
            "Evidence retrieval report is invalid or unsupported."
        ) from exc


def load_evidence_retrieval_report(
    report_id: str,
    *,
    root: Path = EVALUATION_ROOT,
) -> EvidenceRetrievalReportDetail:
    """Load and validate a registered evidence retrieval snapshot."""

    spec = get_report_spec(report_id)

    if spec.metric_family != "evidence_retrieval":
        raise ReportArtifactError(
            "Report is not an evidence retrieval snapshot."
        )

    return normalize_evidence_retrieval_report(
        spec,
        load_report_artifact(report_id, root=root),
        load_report_dataset(report_id, root=root),
    )
