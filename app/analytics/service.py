"""Unified read-only evaluation report service."""

from pathlib import Path

from app.analytics.answer_quality import load_answer_quality_report
from app.analytics.loader import EVALUATION_ROOT, ReportArtifactError
from app.analytics.registry import (
    DEFAULT_REPORT_ID,
    get_report_spec,
    list_report_specs,
)
from app.analytics.retrieval import (
    load_chunk_ranking_report,
    load_evidence_retrieval_report,
)
from app.api.schemas.analytics import (
    EvaluationReportDetail,
    EvaluationReportList,
)


def get_report_detail(
    report_id: str,
    *,
    root: Path = EVALUATION_ROOT,
) -> EvaluationReportDetail:
    """Dispatch a registered report to its normalization adapter."""

    spec = get_report_spec(report_id)

    if spec.metric_family == "deterministic_answer_quality":
        return load_answer_quality_report(
            report_id,
            root=root,
        )

    if spec.metric_family == "chunk_ranking":
        return load_chunk_ranking_report(
            report_id,
            root=root,
        )

    if spec.metric_family == "evidence_retrieval":
        return load_evidence_retrieval_report(
            report_id,
            root=root,
        )

    raise ReportArtifactError(
        "Unsupported analytics report family."
    )


def list_evaluation_reports(
    *,
    root: Path = EVALUATION_ROOT,
) -> EvaluationReportList:
    """Build a catalog from validated report snapshots."""

    items = [
        get_report_detail(
            spec.report_id,
            root=root,
        ).summary
        for spec in list_report_specs()
    ]

    return EvaluationReportList(
        items=items,
        default_report_id=DEFAULT_REPORT_ID,
    )
