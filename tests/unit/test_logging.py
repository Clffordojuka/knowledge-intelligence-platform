import json
import logging

from app.core.logging import JSONFormatter
from app.core.request_context import reset_correlation_id, set_correlation_id


def test_json_formatter_emits_standard_fields():
    record = logging.LogRecord(
        name="app.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=10,
        msg="Request completed",
        args=(),
        exc_info=None,
    )

    result = json.loads(JSONFormatter().format(record))

    assert result["level"] == "INFO"
    assert result["logger"] == "app.test"
    assert result["message"] == "Request completed"
    assert "timestamp" in result


def test_json_formatter_includes_safe_extra_fields():
    record = logging.LogRecord(
        name="app.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=10,
        msg="RAG request completed",
        args=(),
        exc_info=None,
    )
    record.event = "rag_request_completed"
    record.total_ms = 125.5
    record.input_tokens = 100
    record.question = "Sensitive question"
    record.answer = "Sensitive answer"

    result = json.loads(JSONFormatter().format(record))

    assert result["event"] == "rag_request_completed"
    assert result["total_ms"] == 125.5
    assert result["input_tokens"] == 100
    assert "question" not in result
    assert "answer" not in result
    assert "Sensitive question" not in JSONFormatter().format(record)


def test_json_formatter_includes_current_correlation_id():
    token = set_correlation_id("test-request-123")

    try:
        record = logging.LogRecord(
            name="app.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=10,
            msg="Request completed",
            args=(),
            exc_info=None,
        )

        result = json.loads(JSONFormatter().format(record))
        assert result["correlation_id"] == "test-request-123"
    finally:
        reset_correlation_id(token)


def test_json_formatter_does_not_serialize_arbitrary_extra_fields():
    record = logging.LogRecord(
        name="app.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=10,
        msg="Request completed",
        args=(),
        exc_info=None,
    )
    record.api_key = "secret-key"
    record.prompt = "private prompt"

    result = json.loads(JSONFormatter().format(record))

    assert "api_key" not in result
    assert "prompt" not in result


def test_json_formatter_includes_safe_readiness_fields():
    record = logging.LogRecord(
        name="app.api.routes.health",
        level=logging.WARNING,
        pathname=__file__,
        lineno=10,
        msg="Readiness check failed.",
        args=(),
        exc_info=None,
    )
    record.event = "readiness_check"
    record.status = "not_ready"
    record.postgres_status = "unavailable"
    record.qdrant_status = "healthy"
    record.duration_ms = 125.5
    record.dependency = "postgres"
    record.exception_type = "OperationalError"
    record.exception_message = "database-secret-error"
    record.connection_url = "postgresql://private"

    result = json.loads(JSONFormatter().format(record))

    assert result["event"] == "readiness_check"
    assert result["status"] == "not_ready"
    assert result["postgres_status"] == "unavailable"
    assert result["qdrant_status"] == "healthy"
    assert result["duration_ms"] == 125.5
    assert result["dependency"] == "postgres"
    assert result["exception_type"] == "OperationalError"

    assert "exception_message" not in result
    assert "connection_url" not in result
    assert "database-secret-error" not in json.dumps(result)
    assert "postgresql://private" not in json.dumps(result)