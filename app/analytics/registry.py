"""Explicit registry of supported evaluation artifacts."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

ReportKind = Literal["answer_quality", "retrieval"]

MetricFamily = Literal[
    "deterministic_answer_quality",
    "chunk_ranking",
    "evidence_retrieval",
]


class ReportNotFoundError(LookupError):
    """Raised when an analytics report is not registered."""


@dataclass(frozen=True, slots=True)
class ReportSpec:
    """Metadata identifying a supported evaluation snapshot."""

    report_id: str
    title: str
    artifact_filename: str
    dataset_filename: str
    metric_family: MetricFamily

    @property
    def kind(self) -> ReportKind:
        if self.metric_family == "deterministic_answer_quality":
            return "answer_quality"

        return "retrieval"


DEFAULT_REPORT_ID = "answer-quality-baseline"

ANSWER_DATASET = "answer_quality_dataset_v1.json"
RETRIEVAL_DATASET = "retrieval_dataset_v2.json"


_REPORT_SPECS = (
    ReportSpec(
        report_id="answer-quality-baseline",
        title="Answer quality: full dataset baseline",
        artifact_filename=(
            "answer_quality_results_section_aware_full30_baseline_v1.json"
        ),
        dataset_filename=ANSWER_DATASET,
        metric_family="deterministic_answer_quality",
    ),
    ReportSpec(
        report_id="answer-quality-post-cleanup",
        title="Answer quality: post-cleanup diagnostic",
        artifact_filename=(
            "answer_quality_results_section_aware_post_cleanup_v1.json"
        ),
        dataset_filename=ANSWER_DATASET,
        metric_family="deterministic_answer_quality",
    ),
    ReportSpec(
        report_id="answer-quality-context-selection",
        title="Answer quality: context selection experiment",
        artifact_filename=(
            "answer_quality_results_section_aware_context_selection"
            "_aq016_aq017_v1.json"
        ),
        dataset_filename=ANSWER_DATASET,
        metric_family="deterministic_answer_quality",
    ),
    ReportSpec(
        report_id="answer-quality-rrf-equal",
        title="Answer quality: equal-weight RRF",
        artifact_filename=(
            "answer_quality_rrf_equal_1_1_aq016_aq017.json"
        ),
        dataset_filename=ANSWER_DATASET,
        metric_family="deterministic_answer_quality",
    ),
    ReportSpec(
        report_id="answer-quality-rrf-weighted",
        title="Answer quality: weighted RRF",
        artifact_filename=(
            "answer_quality_rrf_semantic_2_bm25_0_5_aq016_aq017.json"
        ),
        dataset_filename=ANSWER_DATASET,
        metric_family="deterministic_answer_quality",
    ),
    ReportSpec(
        report_id="retrieval-v2",
        title="Multidocument retrieval baseline",
        artifact_filename="retrieval_results_v2.json",
        dataset_filename=RETRIEVAL_DATASET,
        metric_family="chunk_ranking",
    ),
    ReportSpec(
        report_id="retrieval-reliability",
        title="Retrieval reliability experiment",
        artifact_filename=(
            "retrieval_results_reliability_experiment.json"
        ),
        dataset_filename=RETRIEVAL_DATASET,
        metric_family="chunk_ranking",
    ),
    ReportSpec(
        report_id="retrieval-section-aware",
        title="Section-aware chunk ranking comparison",
        artifact_filename="retrieval_results_section_aware.json",
        dataset_filename=RETRIEVAL_DATASET,
        metric_family="chunk_ranking",
    ),
    ReportSpec(
        report_id="retrieval-chunking-invariant",
        title="Chunking-invariant evidence retrieval",
        artifact_filename=(
            "retrieval_results_chunking_invariant.json"
        ),
        dataset_filename=RETRIEVAL_DATASET,
        metric_family="evidence_retrieval",
    ),
)


REPORT_REGISTRY = MappingProxyType({
    spec.report_id: spec
    for spec in _REPORT_SPECS
})


if len(REPORT_REGISTRY) != len(_REPORT_SPECS):
    raise RuntimeError("Duplicate analytics report identifiers.")


if DEFAULT_REPORT_ID not in REPORT_REGISTRY:
    raise RuntimeError("Default analytics report is not registered.")


def list_report_specs() -> tuple[ReportSpec, ...]:
    """Return the supported snapshots in display order."""

    return _REPORT_SPECS


def get_report_spec(report_id: str) -> ReportSpec:
    """Resolve a public report identifier through the allowlist."""

    try:
        return REPORT_REGISTRY[report_id]
    except KeyError as exc:
        raise ReportNotFoundError(
            "Analytics report not found."
        ) from exc
