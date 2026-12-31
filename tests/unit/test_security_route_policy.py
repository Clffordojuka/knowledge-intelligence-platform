"""Pure policy tests and a synthetic HTTP enforcement harness."""

import unittest
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

from fastapi import APIRouter, FastAPI, Request
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.security.authentication import (
    AuthenticationUnavailableError,
    CSRFValidationError,
    InvalidSessionError,
)
from app.security.http_policy import HTTPAuthPolicy
from app.security.identity import SessionPrincipal
from app.security.request_authorization import AuthorizedAPIRoute
from app.security.route_policy import (
    ENDPOINT_POLICIES,
    EndpointAccess,
    classify_endpoint,
    permits_platform_operation,
)
from app.security.session_tokens import generate_session_token

ROLES = ("reader", "contributor", "administrator", "unknown")
ORIGIN = "https://kip.example.test"


class RoutePolicyTests(unittest.TestCase):
    def test_exact_method_and_template_required(self):
        self.assertEqual(
            classify_endpoint("GET", "/documents/{document_id}"),
            EndpointAccess.DOCUMENT_READ,
        )
        for method, path in (
            ("GET", "/documents/arbitrary-id"),
            ("GET", "/health/extra"),
            ("GET", "/health/"),
            ("POST", "/health"),
            ("GET", "/auth/future"),
            ("GET", "/future"),
            ("DELETE", "/documents/{document_id}"),
            ("get", "/health"),
        ):
            with self.subTest(method=method, path=path):
                self.assertEqual(
                    classify_endpoint(method, path), EndpointAccess.DISABLED
                )

    def test_only_administrator_can_access_operational_readiness(self):
        for role in ROLES:
            with self.subTest(role=role):
                self.assertEqual(
                    permits_platform_operation(EndpointAccess.ADMIN_OPERATION, role),
                    role == "administrator",
                )

    def test_pending_resource_permissions_are_closed_for_all_roles(self):
        for access in (
            EndpointAccess.DOCUMENT_WRITE,
            EndpointAccess.QUESTION_ANSWER,
            EndpointAccess.ANALYTICS,
        ):
            for role in ROLES:
                with self.subTest(access=access, role=role):
                    self.assertFalse(permits_platform_operation(access, role))

    def test_only_known_roles_are_admitted_to_document_read_handlers(self):
        for role in ROLES:
            with self.subTest(role=role):
                self.assertEqual(
                    permits_platform_operation(EndpointAccess.DOCUMENT_READ, role),
                    role in ("reader", "contributor", "administrator"),
                )

    def test_upload_and_reindex_admit_only_contributors(self):
        self.assertEqual(
            classify_endpoint("POST", "/documents"), EndpointAccess.DOCUMENT_UPLOAD
        )
        self.assertEqual(
            classify_endpoint("POST", "/documents/{document_id}/index"),
            EndpointAccess.DOCUMENT_REINDEX,
        )
        for role in ROLES:
            with self.subTest(role=role):
                self.assertEqual(
                    permits_platform_operation(EndpointAccess.DOCUMENT_UPLOAD, role),
                    role == "contributor",
                )
                self.assertEqual(
                    permits_platform_operation(EndpointAccess.DOCUMENT_REINDEX, role),
                    role == "contributor",
                )

    def test_documentation_is_explicitly_disabled(self):
        for method in ("GET", "HEAD"):
            for path in ("/openapi.json", "/docs", "/redoc", "/docs/oauth2-redirect"):
                with self.subTest(method=method, path=path):
                    self.assertIn((method, path), ENDPOINT_POLICIES)
                    self.assertEqual(
                        classify_endpoint(method, path), EndpointAccess.DISABLED
                    )

    def test_only_exact_liveness_and_auth_routes_are_exempt_from_guard(self):
        exempt = {
            key for key, access in ENDPOINT_POLICIES.items()
            if access in (EndpointAccess.PUBLIC_LIVENESS, EndpointAccess.AUTH_ENDPOINT)
        }
        self.assertEqual(exempt, {
            ("GET", "/health"),
            ("POST", "/auth/login"),
            ("GET", "/auth/me"),
            ("POST", "/auth/logout"),
        })


class UploadBody(BaseModel):
    value: str


class RequestAuthorizationTests(unittest.TestCase):
    def setUp(self):
        self.handler = Mock()
        self.session_token = generate_session_token()
        self.csrf_token = generate_session_token()
        self.service = Mock()
        self.service.authenticate_session.return_value = self.principal(
            "administrator"
        )
        self.service.authenticate_session_with_csrf.return_value = (
            self.principal("administrator")
        )
        self.policy = HTTPAuthPolicy(
            allowed_origins=frozenset({ORIGIN}),
            secure_cookies=True,
        )
        self.app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
        self.app.state.auth_runtime = SimpleNamespace(
            policy=self.policy,
            service=self.service,
        )
        # Exercise route-class propagation through include_router, as used by KIP.
        router = APIRouter(route_class=AuthorizedAPIRoute)

        @router.get("/health")
        def liveness():
            return {"status": "ok"}

        @router.get("/health/ready")
        def readiness(request: Request):
            self.handler()
            return {"role": request.state.principal.role}

        @router.get("/auth/me")
        def self_managed_auth():
            # This synthetic endpoint stands in for the independently tested
            # authentication router; real auth endpoints do their own checks.
            return {"handled": True}

        @router.get("/documents/{document_id}")
        def detail(document_id: str, request: Request):
            # Admission only: the real document handler must enforce object scope.
            self.handler()
            return {"role": request.state.principal.role}

        @router.get("/analytics/reports")
        def analytics():
            self.handler()
            return {"reports": []}

        @router.post("/documents")
        def upload(body: UploadBody):
            self.handler()
            return {"value": body.value}

        @router.get("/new-private-route")
        def new_route():
            self.handler()
            return {"private": True}

        self.app.include_router(router)
        self.client = TestClient(self.app, base_url=ORIGIN)
        self.addCleanup(self.client.close)

    @staticmethod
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

    def headers(self, *, csrf=False, origin=ORIGIN):
        cookie = f"{self.policy.session_cookie}={self.session_token}"
        result = {"Cookie": cookie, "Origin": origin}
        if csrf:
            result["Cookie"] += f"; {self.policy.csrf_cookie}={self.csrf_token}"
            result["X-KIP-CSRF-Token"] = self.csrf_token
        return result

    def assert_denied(self, response, status):
        self.assertEqual(response.status_code, status)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.handler.assert_not_called()

    def test_public_liveness_and_self_managed_auth_do_not_use_guard_session(self):
        self.app.state.auth_runtime = None
        for path in ("/health", "/auth/me"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
        self.service.authenticate_session.assert_not_called()

    def test_unclassified_route_cannot_execute_even_with_cookie(self):
        self.assert_denied(
            self.client.get("/new-private-route", headers=self.headers()), 403
        )
        self.service.authenticate_session.assert_not_called()

    def test_unconfigured_runtime_fails_closed(self):
        self.app.state.auth_runtime = None
        self.assert_denied(self.client.get("/health/ready"), 503)

    def test_missing_cookie_and_forged_role_header_are_rejected(self):
        self.assert_denied(
            self.client.get("/health/ready", headers={"X-Role": "administrator"}),
            401,
        )
        self.service.authenticate_session.assert_not_called()

    def test_invalid_or_revoked_session_is_rejected(self):
        self.service.authenticate_session.side_effect = InvalidSessionError()
        self.assert_denied(
            self.client.get("/health/ready", headers=self.headers()), 401
        )

    def test_unavailable_auth_store_is_rejected(self):
        self.service.authenticate_session.side_effect = AuthenticationUnavailableError()
        self.assert_denied(
            self.client.get("/health/ready", headers=self.headers()), 503
        )

    def test_admin_receives_only_verified_identity_and_no_store(self):
        response = self.client.get("/health/ready", headers=self.headers())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"role": "administrator"})
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.service.authenticate_session.assert_called_once_with(self.session_token)
        self.handler.assert_called_once_with()

    def test_non_admin_cannot_access_readiness(self):
        for role in ("reader", "contributor", "unexpected"):
            with self.subTest(role=role):
                self.service.authenticate_session.return_value = self.principal(role)
                self.assert_denied(
                    self.client.get("/health/ready", headers=self.headers()), 403
                )

    def test_admin_role_does_not_grant_analytics_access(self):
        self.assert_denied(
            self.client.get("/analytics/reports", headers=self.headers()), 403
        )

    def test_document_read_handler_receives_verified_principal(self):
        for role in ("reader", "contributor", "administrator"):
            with self.subTest(role=role):
                self.handler.reset_mock()
                self.service.authenticate_session.return_value = self.principal(role)
                response = self.client.get(
                    "/documents/synthetic-id", headers=self.headers()
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json(), {"role": role})
                self.assertEqual(response.headers["cache-control"], "no-store")
                self.handler.assert_called_once_with()

    def test_unknown_role_never_reaches_document_read_handler(self):
        self.service.authenticate_session.return_value = self.principal("unknown")
        self.assert_denied(
            self.client.get("/documents/synthetic-id", headers=self.headers()), 403
        )

    def test_missing_session_rejected_before_invalid_body_validation(self):
        self.assert_denied(
            self.client.post("/documents", content=b"not JSON", headers={
                "Content-Type": "application/json",
            }),
            401,
        )

    def test_untrusted_origin_rejected_before_csrf_or_body_processing(self):
        self.assert_denied(
            self.client.post(
                "/documents",
                headers=self.headers(csrf=True, origin="https://other.example.test"),
                json={"value": "synthetic"},
            ),
            403,
        )
        self.service.authenticate_session_with_csrf.assert_not_called()

    def test_missing_csrf_rejected_before_body_processing(self):
        self.assert_denied(
            self.client.post("/documents", headers=self.headers(), json={}), 403
        )
        self.service.authenticate_session_with_csrf.assert_not_called()

    def test_invalid_session_bound_csrf_rejected(self):
        self.service.authenticate_session_with_csrf.side_effect = CSRFValidationError()
        response = self.client.post(
            "/documents", headers=self.headers(csrf=True), json={}
        )
        self.assert_denied(response, 403)
        self.assertEqual(response.json(), {"detail": "Request verification failed."})

    def test_valid_session_and_csrf_still_require_document_permission(self):
        self.assert_denied(
            self.client.post(
                "/documents", headers=self.headers(csrf=True), json={"value": "test"}
            ),
            403,
        )
        self.service.authenticate_session_with_csrf.assert_called_once_with(
            self.session_token, self.csrf_token
        )
        self.service.authenticate_session.assert_not_called()
