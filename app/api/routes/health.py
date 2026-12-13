
import logging
from time import perf_counter

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.health.checks import check_postgres_connection
from app.vector_store.service import check_qdrant_connection

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Health"])


@router.get("/health/ready")
def readiness_check():
    """Report whether required application dependencies are reachable."""

    start_time = perf_counter()

    dependency_checks = {
        "postgres": check_postgres_connection,
        "qdrant": check_qdrant_connection,
    }

    dependency_statuses = {}
    dependency_exceptions = {}

    for dependency, check in dependency_checks.items():
        try:
            check()
            dependency_statuses[dependency] = "healthy"
        except Exception as exception:
            dependency_statuses[dependency] = "unavailable"
            dependency_exceptions[dependency] = type(exception).__name__

    ready = all(
        status == "healthy"
        for status in dependency_statuses.values()
    )

    duration_ms = round((perf_counter() - start_time) * 1000, 2)

    log_metadata = {
        "event": "readiness_check",
        "status": "ready" if ready else "not_ready",
        "postgres_status": dependency_statuses["postgres"],
        "qdrant_status": dependency_statuses["qdrant"],
        "duration_ms": duration_ms,
    }

    for dependency, exception_type in dependency_exceptions.items():
        logger.warning(
            "Readiness dependency check failed.",
            extra={
                "event": "readiness_dependency_failed",
                "dependency": dependency,
                "exception_type": exception_type,
            },
        )

    if ready:
        logger.info("Readiness check completed.", extra=log_metadata)
    else:
        logger.warning("Readiness check failed.", extra=log_metadata)

    return JSONResponse(
        status_code=200 if ready else 503,
        content={
            "status": "ready" if ready else "not_ready",
            "service": settings.app_name,
            "environment": settings.environment,
            "dependencies": dependency_statuses,
        },
    )
