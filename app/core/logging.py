
import json
import logging
from datetime import UTC, datetime

from app.core.request_context import get_correlation_id

SAFE_EXTRA_FIELDS = frozenset(
    {
        "event",
        "security_action",
        "reason_code",
        "actor_user_id",
        "status",
        "outcome",
        "stage",
        "failed_stage",
        "exception_type",
        "exception_chain",
        "method",
        "path",
        "document_id",
        "provider_status_code",
        "provider_request_id",
        "provider_error_code",
        "duration_ms",
        "total_ms",
        "retrieval_execution_ms",
        "retrieval_ms",
        "retrieval_pipeline_ms",
        "expansion_ms",
        "selection_ms",
        "assembly_ms",
        "citation_construction_ms",
        "generation_ms",
        "provider_call_ms",
        "citation_validation_ms",
        "response_construction_ms",
        "insufficient_evidence_reason",
        "llm_model",
        "llm_service_tier",
        "input_tokens",
        "output_tokens",
        "total_tokens",
        "cached_input_tokens",
        "cache_write_tokens",
        "cache_write_30m_tokens",
        "cache_write_12h_tokens",
        "reasoning_tokens",
        "pricing_model",
        "pricing_profile",
        "estimated_cost_usd",
        "cost_estimate_status",
        "service",
        "environment",
        "dependency",
        "postgres_status",
        "qdrant_status",
    }
)


class JSONFormatter(logging.Formatter):
    """Serialize approved logging metadata as one JSON object per record."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.fromtimestamp(
                record.created,
                tz=UTC,
            ).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        correlation_id = getattr(record, "correlation_id", None)
        if correlation_id is None:
            correlation_id = get_correlation_id()

        if correlation_id is not None:
            payload["correlation_id"] = correlation_id

        for field in SAFE_EXTRA_FIELDS:
            if hasattr(record, field):
                payload[field] = getattr(record, field)

        if record.exc_info and record.exc_info[0] is not None:
            payload["exception_type"] = record.exc_info[0].__name__

        return json.dumps(payload, default=str, separators=(",", ":"))


def configure_logging() -> None:
    """Configure application logging with the safe JSON formatter."""
    root_logger = logging.getLogger()

    if not root_logger.handlers:
        root_logger.addHandler(logging.StreamHandler())

    for handler in root_logger.handlers:
        handler.setFormatter(JSONFormatter())