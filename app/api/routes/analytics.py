"""Read-only endpoints for historical evaluation analytics."""

import logging

from fastapi import APIRouter, HTTPException, status

from app.analytics.loader import ReportArtifactError
from app.analytics.registry import ReportNotFoundError
from app.analytics.service import (
    get_report_detail,
    list_evaluation_reports,
)
from app.api.schemas.analytics import (
    EvaluationReportDetail,
    EvaluationReportList,
)

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/analytics",
    tags=["Analytics"],
)


@router.get(
    "/reports",
    response_model=EvaluationReportList,
    responses={
        503: {
            "description": "Evaluation reports unavailable",
        },
    },
)
def list_analytics_reports() -> EvaluationReportList:
    """List validated historical evaluation snapshots."""

    try:
        return list_evaluation_reports()

    except ReportArtifactError as exc:
        logger.warning(
            "Analytics report catalog is unavailable."
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Evaluation reports are temporarily unavailable.",
        ) from exc


@router.get(
    "/reports/{report_id}",
    response_model=EvaluationReportDetail,
    responses={
        404: {
            "description": "Evaluation report not found",
        },
        503: {
            "description": "Evaluation report unavailable",
        },
    },
)
def get_analytics_report(
    report_id: str,
) -> EvaluationReportDetail:
    """Retrieve a normalized historical evaluation report."""

    try:
        return get_report_detail(report_id)

    except ReportNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Evaluation report not found.",
        ) from exc

    except ReportArtifactError as exc:
        logger.warning(
            "Analytics report artifact is unavailable."
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Evaluation report is temporarily unavailable.",
        ) from exc
