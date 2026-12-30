"""Exercise actual ASGI routes using synthetic service and admission doubles."""

import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier, Event
from unittest.mock import Mock, patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes.auth import MAX_LOGIN_BODY_BYTES, router
from app.core.logging import JSONFormatter
from app.security.authentication import (
    AuthenticationUnavailableError,
    CSRFValidationError,
    InvalidCredentialsError,
    InvalidSessionError,
)
from app.security.http_auth import (
    MAX_CONCURRENT_LOGINS,
    AuthenticationRuntime,
    LoginBusyError,
    create_auth_runtime,
)
from app.security.http_policy import CSRF_HEADER, HTTPAuthPolicy, HTTPAuthSettings
from app.security.identity import IssuedSession, SessionPrincipal
from app.security.login_rate_limit import LoginAdmission
from app.security.login_rate_store import LoginRateUnavailableError
from app.security.session_tokens import generate_session_token

ORIGIN = "https://kip.example.test"
CREDENTIALS = {
    "username": "synthetic-user",
    "password": "synthetic route test passphrase",
}


def make_issued() -> IssuedSession:
    now = datetime.now(UTC)
    return IssuedSession(
        principal=SessionPrincipal(
            user_id=uuid4(),
            username=CREDENTIALS["username"],
            role="reader",
            auth_version=1,
            session_id=uuid4(),
            idle_expires_at=now + timedelta(minutes=15),
            absolute_expires_at=now + timedelta(hours=8),
        ),
        session_token=generate_session_token(),
        csrf_token=generate_session_token(),
    )


class AuthenticationAPITests(unittest.TestCase):
    def setUp(self):
        self.policy = HTTPAuthPolicy(frozenset({ORIGIN}), True)
        self.issued = make_issued()
        self.service = Mock()
        self.service.login.return_value = self.issued
        self.service.authenticate_session.return_value = self.issued.principal
        self.service.logout.return_value = self.issued.principal
        self.limiter = Mock()
        self.limiter.reserve_attempt.return_value = LoginAdmission(True)
        self.runtime = AuthenticationRuntime(
            self.policy, self.service, self.limiter
        )
        self.app = FastAPI()
        self.app.state.auth_runtime = self.runtime
        self.app.include_router(router)
        self.client = TestClient(self.app, base_url=ORIGIN)
        self.addCleanup(self.client.close)

    def login(self, **kwargs):
        return self.client.post(
            "/auth/login",
            json=CREDENTIALS,
            headers={"Origin": ORIGIN},
            **kwargs,
        )

    def assert_safe(self, response, status):
        self.assertEqual(response.status_code, status)
        self.assertEqual(response.headers["cache-control"], "no-store")
        for secret in (
            CREDENTIALS["password"], self.issued.session_token, self.issued.csrf_token
        ):
            self.assertNotIn(secret, response.text)

    def assert_no_cookies(self, response):
        self.assertEqual(response.headers.get_list("set-cookie"), [])

    def test_routes_disabled_without_explicit_runtime(self):
        self.app.state.auth_runtime = None
        for method, route in (
            ("POST", "/auth/login"), ("GET", "/auth/me"), ("POST", "/auth/logout")
        ):
            self.assert_safe(self.client.request(method, route), 503)
        self.service.login.assert_not_called()
        self.limiter.reserve_attempt.assert_not_called()

    def test_login_requires_single_trusted_origin(self):
        for headers in (
            {},
            {"Origin": "null"},
            {"Origin": "https://other.example.test"},
            [("Origin", ORIGIN), ("Origin", ORIGIN)],
        ):
            response = self.client.post(
                "/auth/login", json=CREDENTIALS, headers=headers
            )
            self.assert_safe(response, 403)
            self.assert_no_cookies(response)
        self.limiter.reserve_attempt.assert_not_called()
        self.service.login.assert_not_called()

    def test_login_rejects_form_and_plain_text_before_admission(self):
        for media_type in ("text/plain", "application/x-www-form-urlencoded"):
            response = self.client.post(
                "/auth/login",
                content=json.dumps(CREDENTIALS),
                headers={"Origin": ORIGIN, "Content-Type": media_type},
            )
            self.assert_safe(response, 415)
        self.limiter.reserve_attempt.assert_not_called()

    def test_invalid_login_payloads_never_echo_input_or_admit(self):
        for body in (
            b"{bad json",
            b'{"username":"synthetic-user","password":"private","password":"other"}',
            b'{"username":"synthetic-user","password":null}',
            b'{"username":"synthetic-user","password":"private","extra":true}',
            b'{"username":"synthetic-user","password":"\\ud800"}',
            json.dumps({"username": "a" * 65, "password": "private"}).encode(),
            json.dumps({"username": "abc", "password": "p" * 129}).encode(),
        ):
            response = self.client.post(
                "/auth/login",
                content=body,
                headers={"Origin": ORIGIN, "Content-Type": "application/json"},
            )
            self.assert_safe(response, 400)
            self.assertEqual(response.json(), {"detail": "Invalid login request."})
            self.assertNotIn("private", response.text)
            self.assert_no_cookies(response)
        self.service.login.assert_not_called()
        self.limiter.reserve_attempt.assert_not_called()

    def test_content_length_and_streamed_body_are_bounded(self):
        headers = {"Origin": ORIGIN, "Content-Type": "application/json"}
        response = self.client.post(
            "/auth/login", content=b"x" * (MAX_LOGIN_BODY_BYTES + 1), headers=headers
        )
        self.assert_safe(response, 413)

        def chunks():
            yield b"x" * MAX_LOGIN_BODY_BYTES
            yield b"x"

        response = self.client.post("/auth/login", content=chunks(), headers=headers)
        self.assert_safe(response, 413)
        self.limiter.reserve_attempt.assert_not_called()

    def test_login_uses_admission_before_password_verification(self):
        calls = []

        def admit(username):
            calls.append("reserve")
            self.assertEqual(username, CREDENTIALS["username"])
            return LoginAdmission(True)

        def verify(username, password):
            calls.append("verify")
            self.assertEqual(password, CREDENTIALS["password"])
            return self.issued

        self.limiter.reserve_attempt.side_effect = admit
        self.service.login.side_effect = verify
        self.assert_safe(self.login(), 200)
        self.assertEqual(calls, ["reserve", "verify"])

    def test_successful_login_returns_identity_and_cookies_only(self):
        response = self.login()
        self.assert_safe(response, 200)
        self.assertEqual(
            set(response.json()),
            {"user_id", "username", "role", "idle_expires_at", "absolute_expires_at"},
        )
        self.assertEqual(response.json()["user_id"], str(self.issued.principal.user_id))
        self.assertEqual(
            self.client.cookies.get(self.policy.session_cookie),
            self.issued.session_token,
        )
        self.assertEqual(
            self.client.cookies.get(self.policy.csrf_cookie), self.issued.csrf_token
        )
        self.assertEqual(len(response.headers.get_list("set-cookie")), 2)
        self.service.login.assert_called_once_with(
            CREDENTIALS["username"], CREDENTIALS["password"]
        )

    def test_invalid_credentials_use_generic_error(self):
        self.service.login.side_effect = InvalidCredentialsError()
        response = self.login()
        self.assert_safe(response, 401)
        self.assertEqual(response.json(), {"detail": "Invalid username or password."})
        self.assert_no_cookies(response)
        self.limiter.reserve_attempt.assert_called_once()

    def test_rate_denial_prevents_password_verification(self):
        self.limiter.reserve_attempt.return_value = LoginAdmission(False, 29)
        response = self.login()
        self.assert_safe(response, 429)
        self.assertEqual(response.headers["retry-after"], "29")
        self.assert_no_cookies(response)
        self.service.login.assert_not_called()

    def test_rate_store_failure_fails_closed(self):
        self.limiter.reserve_attempt.side_effect = LoginRateUnavailableError(
            "synthetic diagnostic"
        )
        response = self.login()
        self.assert_safe(response, 503)
        self.assertNotIn("diagnostic", response.text)
        self.assert_no_cookies(response)
        self.service.login.assert_not_called()

    def test_authentication_store_failure_returns_safe_error(self):
        self.service.login.side_effect = AuthenticationUnavailableError()
        response = self.login()
        self.assert_safe(response, 503)
        self.assert_no_cookies(response)

    def test_unexpected_error_does_not_echo_secrets(self):
        self.service.login.side_effect = RuntimeError("synthetic private diagnostic")
        with self.assertLogs("app.api.routes.auth", level="ERROR") as logs:
            response = self.login()
        self.assert_safe(response, 503)
        self.assertNotIn("private diagnostic", response.text)
        self.assertNotIn("private diagnostic", "\n".join(logs.output))
        self.assert_no_cookies(response)

    def test_active_session_not_silently_replaced(self):
        self.assert_safe(self.login(), 200)
        response = self.login()
        self.assert_safe(response, 409)
        self.assert_no_cookies(response)
        self.service.login.assert_called_once()
        self.limiter.reserve_attempt.assert_called_once()

    def test_expired_cookie_can_be_replaced_by_fresh_login(self):
        self.assert_safe(self.login(), 200)
        self.service.authenticate_session.side_effect = InvalidSessionError()
        self.assert_safe(self.login(), 200)
        self.assertEqual(self.service.login.call_count, 2)

    def test_me_without_a_session_or_with_bearer_credential_fails(self):
        response = self.client.get(
            "/auth/me", headers={"Authorization": "Bearer " + self.issued.session_token}
        )
        self.assert_safe(response, 401)
        self.assert_no_cookies(response)
        self.service.authenticate_session.assert_not_called()

    def test_me_projects_current_identity_and_invalid_session_is_not_cacheable(self):
        self.assert_safe(self.login(), 200)
        response = self.client.get("/auth/me")
        self.assert_safe(response, 200)
        self.service.authenticate_session.assert_called_once_with(
            self.issued.session_token
        )
        self.assert_no_cookies(response)
        self.service.authenticate_session.side_effect = InvalidSessionError()
        response = self.client.get("/auth/me")
        self.assert_safe(response, 401)
        self.assert_no_cookies(response)

    def test_logout_requires_origin_and_matching_csrf_transport(self):
        self.assert_safe(self.login(), 200)
        for headers in (
            {CSRF_HEADER: self.issued.csrf_token},
            {"Origin": ORIGIN},
            {"Origin": ORIGIN, CSRF_HEADER: generate_session_token()},
        ):
            response = self.client.post("/auth/logout", headers=headers)
            self.assert_safe(response, 403)
            self.assert_no_cookies(response)
        self.service.logout.assert_not_called()

    def test_matching_csrf_transport_alone_does_not_authorize_logout(self):
        self.assert_safe(self.login(), 200)
        self.service.logout.side_effect = CSRFValidationError()
        response = self.client.post(
            "/auth/logout",
            headers={"Origin": ORIGIN, CSRF_HEADER: self.issued.csrf_token},
        )
        self.assert_safe(response, 403)
        self.assert_no_cookies(response)

    def test_logout_revokes_then_clears_both_cookies(self):
        self.assert_safe(self.login(), 200)
        response = self.client.post(
            "/auth/logout",
            headers={"Origin": ORIGIN, CSRF_HEADER: self.issued.csrf_token},
        )
        self.assert_safe(response, 204)
        self.assertEqual(response.content, b"")
        self.service.logout.assert_called_once_with(
            self.issued.session_token, self.issued.csrf_token
        )
        self.assertEqual(len(response.headers.get_list("set-cookie")), 2)
        self.assertIsNone(self.client.cookies.get(self.policy.session_cookie))
        self.assertIsNone(self.client.cookies.get(self.policy.csrf_cookie))

    def test_failed_revocation_does_not_claim_logout_or_clear_credentials(self):
        self.assert_safe(self.login(), 200)
        self.service.logout.side_effect = AuthenticationUnavailableError()
        response = self.client.post(
            "/auth/logout",
            headers={"Origin": ORIGIN, CSRF_HEADER: self.issued.csrf_token},
        )
        self.assert_safe(response, 503)
        self.assert_no_cookies(response)

    def test_login_concurrency_is_bounded_before_admission(self):
        entered = Barrier(MAX_CONCURRENT_LOGINS + 1)
        release = Event()

        def verify(*args):
            entered.wait(timeout=10)
            if not release.wait(timeout=10):
                raise RuntimeError("Test did not release workers.")
            return self.issued

        self.service.login.side_effect = verify
        with ThreadPoolExecutor(max_workers=MAX_CONCURRENT_LOGINS) as pool:
            jobs = [
                pool.submit(self.runtime.login, **CREDENTIALS)
                for _ in range(MAX_CONCURRENT_LOGINS)
            ]
            try:
                entered.wait(timeout=10)
                with self.assertRaises(LoginBusyError):
                    self.runtime.login(**CREDENTIALS)
                self.assertEqual(
                    self.limiter.reserve_attempt.call_count, MAX_CONCURRENT_LOGINS
                )
            finally:
                release.set()
            for job in jobs:
                self.assertEqual(job.result(timeout=10), self.issued)
        self.service.login.side_effect = None
        self.assertEqual(self.runtime.login(**CREDENTIALS), self.issued)

    def test_startup_without_origins_disables_authentication(self):
        with patch(
            "app.security.http_auth.HTTPAuthSettings",
            return_value=HTTPAuthSettings(
                allowed_origins=(), allow_insecure_loopback=False, _env_file=None
            ),
        ):
            self.assertIsNone(create_auth_runtime(environment="development"))

    def test_explicit_invalid_policy_is_not_silently_ignored(self):
        with patch(
            "app.security.http_auth.HTTPAuthSettings",
            return_value=HTTPAuthSettings(
                allowed_origins=("http://evil.example.test",),
                allow_insecure_loopback=True,
                _env_file=None,
            ),
        ):
            with self.assertRaisesRegex(
                RuntimeError, "^Authentication runtime initialization failed"
            ):
                create_auth_runtime(environment="development")


    def test_http_audit_records_one_outcome_per_request_without_credentials(self):
        with self.assertLogs("app.security.audit", level="INFO") as captured:
            self.assert_safe(self.client.get("/auth/me"), 401)
            self.assert_safe(self.login(), 200)
            self.assert_safe(self.client.get("/auth/me"), 200)
            self.assert_safe(
                self.client.post("/auth/logout", headers={"Origin": ORIGIN}), 403
            )
            self.assert_safe(
                self.client.post(
                    "/auth/logout",
                    headers={"Origin": ORIGIN, CSRF_HEADER: self.issued.csrf_token},
                ),
                204,
            )

        payloads = [
            json.loads(JSONFormatter().format(record)) for record in captured.records
        ]
        self.assertEqual(
            [item["reason_code"] for item in payloads],
            [
                "invalid_session", "authenticated", "session_verified",
                "csrf_transport_rejected", "session_revoked",
            ],
        )
        for index, payload in enumerate(payloads):
            if index in {1, 2, 4}:
                self.assertEqual(
                    payload["actor_user_id"], str(self.issued.principal.user_id)
                )
            else:
                self.assertNotIn("actor_user_id", payload)
        serialized = json.dumps(payloads)
        for secret in (
            CREDENTIALS["username"], CREDENTIALS["password"],
            self.issued.session_token, self.issued.csrf_token,
            str(self.issued.principal.session_id),
        ):
            self.assertNotIn(secret, serialized)

    def test_rate_denial_and_invalid_credentials_have_distinct_audit_codes(self):
        self.service.login.side_effect = InvalidCredentialsError()
        with self.assertLogs("app.security.audit", level="INFO") as captured:
            self.assert_safe(self.login(), 401)
            self.limiter.reserve_attempt.return_value = LoginAdmission(False, 29)
            self.assert_safe(self.login(), 429)
        payloads = [
            json.loads(JSONFormatter().format(record)) for record in captured.records
        ]
        self.assertEqual(
            [item["reason_code"] for item in payloads],
            ["invalid_credentials", "login_rate_limited"],
        )
        self.assertTrue(all("actor_user_id" not in item for item in payloads))
