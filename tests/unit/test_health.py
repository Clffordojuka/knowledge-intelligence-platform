from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.routes import health as health_routes
from app.core.config import settings
from app.main import app
from app.security.http_policy import HTTPAuthPolicy
from app.security.identity import SessionPrincipal
from app.security.session_tokens import generate_session_token

client = TestClient(app)


@pytest.fixture
def administrator_headers(monkeypatch):
    now = datetime.now(UTC)
    token = generate_session_token()
    service = Mock()
    service.authenticate_session.return_value = SessionPrincipal(
        user_id=uuid4(),
        username="synthetic-admin",
        role="administrator",
        auth_version=1,
        session_id=uuid4(),
        idle_expires_at=now + timedelta(minutes=15),
        absolute_expires_at=now + timedelta(hours=8),
    )
    policy = HTTPAuthPolicy(
        allowed_origins=frozenset({"https://kip.example.test"}),
        secure_cookies=True,
    )
    monkeypatch.setattr(
        app.state, "auth_runtime", SimpleNamespace(policy=policy, service=service),
        raising=False,
    )
    return {"Cookie": f"{policy.session_cookie}={token}"}


@pytest.fixture(autouse=True)
def configured_health_metadata(monkeypatch):
    """Use deterministic metadata independently of runtime configuration."""
    monkeypatch.setattr(settings, "app_name", "KIP Test Service")
    monkeypatch.setattr(settings, "environment", "health-unit-test")


def test_health_endpoint_returns_success():
    response = client.get("/health")

    assert response.status_code == 200

    data = response.json()

    assert data == {"status": "ok"}
    assert response.headers["cache-control"] == "no-store"


def test_readiness_endpoint_returns_ready_when_dependencies_are_healthy(
    monkeypatch,
    administrator_headers,
):
    calls = []

    def postgres_check():
        calls.append("postgres")

    def qdrant_check():
        calls.append("qdrant")

    monkeypatch.setattr(
        health_routes,
        "check_postgres_connection",
        postgres_check,
    )
    monkeypatch.setattr(
        health_routes,
        "check_qdrant_connection",
        qdrant_check,
    )

    response = client.get("/health/ready", headers=administrator_headers)

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "service": "KIP Test Service",
        "environment": "health-unit-test",
        "dependencies": {
            "postgres": "healthy",
            "qdrant": "healthy",
        },
    }
    assert calls == ["postgres", "qdrant"]


@pytest.mark.parametrize(
    ("failed_dependency", "expected_statuses"),
    [
        (
            "postgres",
            {
                "postgres": "unavailable",
                "qdrant": "healthy",
            },
        ),
        (
            "qdrant",
            {
                "postgres": "healthy",
                "qdrant": "unavailable",
            },
        ),
        (
            "both",
            {
                "postgres": "unavailable",
                "qdrant": "unavailable",
            },
        ),
    ],
)
def test_readiness_endpoint_returns_not_ready_when_dependencies_fail(
    monkeypatch,
    failed_dependency,
    expected_statuses,
    administrator_headers,
):
    calls = []

    def postgres_check():
        calls.append("postgres")
        if failed_dependency in ("postgres", "both"):
            raise RuntimeError("postgres-secret-error")

    def qdrant_check():
        calls.append("qdrant")
        if failed_dependency in ("qdrant", "both"):
            raise RuntimeError("qdrant-secret-error")

    monkeypatch.setattr(
        health_routes,
        "check_postgres_connection",
        postgres_check,
    )
    monkeypatch.setattr(
        health_routes,
        "check_qdrant_connection",
        qdrant_check,
    )

    response = client.get("/health/ready", headers=administrator_headers)

    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "service": "KIP Test Service",
        "environment": "health-unit-test",
        "dependencies": expected_statuses,
    }

    # Both dependency checks must run, regardless of individual failures.
    assert calls == ["postgres", "qdrant"]

    # Exception messages must never be exposed in the response.
    assert "postgres-secret-error" not in response.text
    assert "qdrant-secret-error" not in response.text
