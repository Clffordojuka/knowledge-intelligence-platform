"""Exercise the production route composition and fail-closed application gate."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from app.api.dependencies import get_rag_service
from app.database.dependencies import get_db
from app.main import app
from app.security.application_boundary import (
    ApplicationBoundaryMiddleware,
    guarded_route_inventory,
    register_guarded_router,
)
from app.security.authentication import (
    AuthenticationUnavailableError,
    InvalidSessionError,
)
from app.security.document_access import (
    DocumentAccessDeniedError,
    DocumentAccessUnavailableError,
)
from app.security.http_policy import CSRF_HEADER, HTTPAuthPolicy
from app.security.identity import SessionPrincipal
from app.security.request_authorization import AuthorizedAPIRoute
from app.security.route_policy import ENDPOINT_POLICIES, EndpointAccess
from app.security.session_tokens import generate_session_token

ORIGIN = "https://kip.example.test"
DOCUMENT_ID = "8beed12a-b9b0-46de-bfad-6afcfdcbadbe"
DOCUMENT_READ_OPERATIONS = (
    ("GET", "/documents"),
    ("GET", f"/documents/{DOCUMENT_ID}"),
)
LOCKED_OPERATIONS = (
    ("POST", "/documents"),
    ("POST", f"/documents/{DOCUMENT_ID}/index"),
    ("POST", "/questions/ask"),
    ("GET", "/analytics/reports"),
    ("GET", "/analytics/reports/synthetic"),
)
PROTECTED_OPERATIONS = (
    *DOCUMENT_READ_OPERATIONS,
    *LOCKED_OPERATIONS,
    ("GET", "/health/ready"),
)


def principal(role):
    now = datetime.now(UTC)
    return SessionPrincipal(
        user_id=uuid4(),
        username="synthetic-user",
        role=role,
        auth_version=1,
        session_id=uuid4(),
        idle_expires_at=now + timedelta(minutes=15),
        absolute_expires_at=now + timedelta(hours=8),
    )


@pytest.fixture
def secured_client(monkeypatch):
    policy = HTTPAuthPolicy(frozenset({ORIGIN}), secure_cookies=True)
    service = Mock()
    service.authenticate_session.return_value = principal("administrator")
    service.authenticate_session_with_csrf.return_value = principal("administrator")
    monkeypatch.setattr(
        app.state, "auth_runtime", SimpleNamespace(policy=policy, service=service),
        raising=False,
    )

    # A denied request must not reach a protected dependency.
    forbidden = Mock(side_effect=AssertionError("Protected dependency executed"))
    monkeypatch.setitem(app.dependency_overrides, get_db, forbidden)
    monkeypatch.setitem(app.dependency_overrides, get_rag_service, forbidden)

    token = generate_session_token()
    csrf = generate_session_token()
    headers = {
        "Cookie": (
            f"{policy.session_cookie}={token}; {policy.csrf_cookie}={csrf}"
        ),
        "Origin": ORIGIN,
        CSRF_HEADER: csrf,
    }
    # Deliberately avoid starting the lifespan: inject only the session service
    # double. The production route guard and actual HTTP transport remain active.
    client = TestClient(app, base_url=ORIGIN)
    try:
        yield client, service, headers
    finally:
        client.close()
        forbidden.assert_not_called()


def test_every_production_route_is_guarded_and_explicitly_classified():
    expected = {
        key for key, access in ENDPOINT_POLICIES.items()
        if access != EndpointAccess.DISABLED
    }
    assert guarded_route_inventory(app) == expected
    assert all(type(route) is AuthorizedAPIRoute for route in app.router.routes)


@pytest.mark.parametrize(("method", "path"), PROTECTED_OPERATIONS)
def test_protected_routes_require_a_session(secured_client, method, path):
    client, service, _ = secured_client
    response = client.request(
        method, path, headers={"X-Role": "administrator"},
    )
    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"
    service.authenticate_session.assert_not_called()
    service.authenticate_session_with_csrf.assert_not_called()


@pytest.mark.parametrize(("method", "path"), LOCKED_OPERATIONS)
def test_even_administrator_cannot_access_ungranted_resources(
    secured_client, method, path
):
    client, service, headers = secured_client
    # Invalid payloads must not be parsed until the operation is authorized.
    response = client.request(method, path, headers=headers, content=b"not json")
    assert response.status_code == 403
    assert response.json() == {"detail": "Access denied."}
    assert response.headers["cache-control"] == "no-store"
    if method == "POST":
        service.authenticate_session_with_csrf.assert_called_once()
        service.authenticate_session.assert_not_called()
    else:
        service.authenticate_session.assert_called_once()


@pytest.mark.parametrize(("method", "path"), DOCUMENT_READ_OPERATIONS)
def test_document_reads_reject_unrecognized_role_before_dependencies(
    secured_client, method, path
):
    client, service, headers = secured_client
    service.authenticate_session.return_value = principal("unexpected")
    response = client.request(method, path, headers=headers)
    assert response.status_code == 403
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("role", ["reader", "contributor", "unexpected"])
def test_readiness_rejects_nonadministrators(secured_client, role):
    client, service, headers = secured_client
    service.authenticate_session.return_value = principal(role)
    response = client.get("/health/ready", headers=headers)
    assert response.status_code == 403
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    ("error", "status"),
    [(InvalidSessionError, 401), (AuthenticationUnavailableError, 503)],
)
def test_session_validation_failure_is_closed(secured_client, error, status):
    client, service, headers = secured_client
    service.authenticate_session.side_effect = error()
    response = client.get("/documents", headers=headers)
    assert response.status_code == status
    assert response.headers["cache-control"] == "no-store"


def test_missing_runtime_never_opens_private_endpoints(secured_client, monkeypatch):
    client, _, headers = secured_client
    app.state.auth_runtime = None
    for method, path in PROTECTED_OPERATIONS:
        response = client.request(method, path, headers=headers)
        assert response.status_code == 503
        assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    "path", ["/docs", "/redoc", "/docs/oauth2-redirect", "/openapi.json", "/missing"]
)
def test_no_public_documentation_or_unregistered_endpoint(secured_client, path):
    client, _, headers = secured_client
    response = client.get(path, headers=headers)
    assert response.status_code == 404
    assert response.headers["cache-control"] == "no-store"


def test_liveness_exposes_no_runtime_metadata(secured_client):
    client, service, _ = secured_client
    response = client.get("/health", headers={"X-Correlation-ID": "security-live"})
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["X-Correlation-ID"] == "security-live"
    service.authenticate_session.assert_not_called()


def test_unsafe_operation_requires_trusted_origin_and_csrf(secured_client):
    client, service, headers = secured_client
    for invalid_headers in (
        {**headers, "Origin": "https://other.example.test"},
        {key: value for key, value in headers.items() if key != CSRF_HEADER},
    ):
        response = client.post("/documents", headers=invalid_headers)
        assert response.status_code == 403
        assert response.json() == {"detail": "Request verification failed."}
        assert response.headers["cache-control"] == "no-store"
    service.authenticate_session_with_csrf.assert_not_called()


@pytest.mark.parametrize("query", ["", "?group_id=invalid", "?group_id=a&group_id=b"])
def test_contributor_requires_unambiguous_upload_destination(
    secured_client, monkeypatch, query
):
    client, service, headers = secured_client
    service.authenticate_session_with_csrf.return_value = principal("contributor")
    preflight = Mock(side_effect=AssertionError("Unexpected database access"))
    monkeypatch.setattr(
        "app.security.request_authorization.preflight_upload", preflight
    )
    response = client.post("/documents" + query, headers=headers, content=b"invalid")
    assert response.status_code == 400
    assert response.json() == {"detail": "Exactly one valid group_id is required."}
    preflight.assert_not_called()


@pytest.mark.parametrize(
    ("error", "status"),
    [(DocumentAccessDeniedError, 403), (DocumentAccessUnavailableError, 503)],
)
def test_upload_preflight_denies_before_body_parsing(
    secured_client, monkeypatch, error, status
):
    client, service, headers = secured_client
    actor = principal("contributor")
    service.authenticate_session_with_csrf.return_value = actor
    group = uuid4()
    preflight = Mock(side_effect=error())
    monkeypatch.setattr(
        "app.security.request_authorization.preflight_upload", preflight
    )
    response = client.post(
        f"/documents?group_id={group}", headers=headers, content=b"invalid"
    )
    assert response.status_code == status
    assert response.headers["cache-control"] == "no-store"
    preflight.assert_called_once_with(actor, group)


@pytest.mark.parametrize("role", ["reader", "administrator", "unexpected"])
def test_reindex_refuses_noncontributor_before_dependencies(secured_client, role):
    client, service, headers = secured_client
    service.authenticate_session_with_csrf.return_value = principal(role)
    response = client.post(f"/documents/{DOCUMENT_ID}/index", headers=headers)
    assert response.status_code == 403
    assert response.json() == {"detail": "Access denied."}
    assert response.headers["cache-control"] == "no-store"


def test_contributor_reindex_requires_trusted_origin_and_csrf(secured_client):
    client, service, headers = secured_client
    service.authenticate_session_with_csrf.return_value = principal("contributor")
    for invalid in (
        {**headers, "Origin": "https://other.example.test"},
        {key: value for key, value in headers.items() if key != CSRF_HEADER},
    ):
        response = client.post(f"/documents/{DOCUMENT_ID}/index", headers=invalid)
        assert response.status_code == 403
        assert response.json() == {"detail": "Request verification failed."}
        assert response.headers["cache-control"] == "no-store"
    service.authenticate_session_with_csrf.assert_not_called()


def boundary_app():
    application = FastAPI(
        docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False
    )
    application.router.route_class = AuthorizedAPIRoute
    application.add_middleware(ApplicationBoundaryMiddleware)
    return application


def test_new_guarded_endpoint_without_policy_cannot_execute():
    application = boundary_app()
    handler = Mock()

    @application.get("/future", include_in_schema=False)
    def future():
        handler()
        return {}

    with TestClient(application) as client:
        response = client.get("/future")
    assert response.status_code == 403
    assert response.headers["cache-control"] == "no-store"
    handler.assert_not_called()


def test_accidentally_mounted_unguarded_router_fails_closed():
    application = boundary_app()
    source = APIRouter()
    handler = Mock()

    @source.get("/health")
    def public_looking_route():
        handler()
        return {}

    # An ordinary include_router call must not silently turn into a bypass.
    application.include_router(source)
    with TestClient(application) as client:
        response = client.get("/health")
    assert response.status_code == 503
    assert response.headers["cache-control"] == "no-store"
    handler.assert_not_called()


def test_registration_preserves_route_metadata_and_applies_the_guard():
    application = boundary_app()
    source = APIRouter()

    @source.get("/health", tags=["Test"], responses={422: {"description": "Test"}})
    def live():
        return {"status": "ok"}

    register_guarded_router(application, source)
    assert guarded_route_inventory(application) == {("GET", "/health")}
    assert application.openapi()["paths"]["/health"]["get"]["tags"] == ["Test"]
    with TestClient(application) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"


def test_unmatched_methods_and_redirects_never_reach_handler(secured_client):
    client, service, headers = secured_client
    assert client.post("/health", headers=headers).status_code == 405
    response = client.get("/health/", headers=headers, follow_redirects=False)
    assert response.status_code == 404
    assert response.headers["cache-control"] == "no-store"
    service.authenticate_session.assert_not_called()
    service.authenticate_session_with_csrf.assert_not_called()
