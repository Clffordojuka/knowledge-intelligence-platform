
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.request_context import get_correlation_id
from app.main import app, handle_unhandled_exception


def test_request_without_correlation_header_gets_generated_id():
    with TestClient(app) as client:
        response = client.get("/health")

    correlation_id = response.headers["x-correlation-id"]

    assert response.status_code == 200
    assert len(correlation_id) == 32
    assert all(character in "0123456789abcdef" for character in correlation_id)


def test_request_with_valid_correlation_header_preserves_id():
    with TestClient(app) as client:
        response = client.get(
            "/health",
            headers={"X-Correlation-ID": "client-request-123"},
        )

    assert response.status_code == 200
    assert response.headers["x-correlation-id"] == "client-request-123"


def test_invalid_correlation_header_is_replaced():
    with TestClient(app) as client:
        response = client.get(
            "/health",
            headers={"X-Correlation-ID": "invalid value with spaces"},
        )

    correlation_id = response.headers["x-correlation-id"]

    assert response.status_code == 200
    assert correlation_id != "invalid value with spaces"
    assert len(correlation_id) == 32


def test_correlation_context_is_reset_after_request():
    with TestClient(app) as client:
        client.get("/health")

    assert get_correlation_id() is None


def test_unhandled_exception_response_preserves_correlation_id():
    test_app = FastAPI()
    test_app.add_exception_handler(Exception, handle_unhandled_exception)

    from app.core.request_context import RequestCorrelationMiddleware

    test_app.add_middleware(RequestCorrelationMiddleware)

    @test_app.get("/failure")
    def trigger_failure():
        raise RuntimeError("private exception detail")

    with TestClient(test_app, raise_server_exceptions=False) as client:
        response = client.get(
            "/failure",
            headers={"X-Correlation-ID": "failure-request-123"},
        )

    assert response.status_code == 500
    assert response.headers["x-correlation-id"] == "failure-request-123"
    assert response.json() == {
        "detail": "An unexpected internal server error occurred."
    }
    assert "private exception detail" not in response.text
