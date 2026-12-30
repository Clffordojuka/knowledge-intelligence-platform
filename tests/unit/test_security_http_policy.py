"""HTTP authentication policy tests without databases or live services."""

import os
import unittest
from datetime import UTC, datetime, timedelta
from http.cookies import SimpleCookie
from unittest.mock import patch
from uuid import uuid4

from starlette.requests import Request
from starlette.responses import Response

from app.security.http_policy import (
    CSRF_HEADER,
    CSRFRequestError,
    HTTPAuthSettings,
    HTTPPolicyConfigurationError,
    JSONContentTypeError,
    OriginRejectedError,
    SessionCookieError,
    build_http_auth_policy,
    clear_session_cookies,
    prevent_auth_caching,
    read_csrf_token,
    read_session_cookie,
    require_json_content_type,
    require_trusted_origin,
    set_session_cookies,
)
from app.security.identity import IssuedSession, SessionPrincipal
from app.security.session_tokens import generate_session_token

PROD_ORIGIN = "https://kip.example.test"
DEV_ORIGIN = "http://127.0.0.1:3000"
NOW = datetime(2026, 1, 1, tzinfo=UTC)


def settings_for(*origins, insecure=False):
    return HTTPAuthSettings(
        allowed_origins=origins,
        allow_insecure_loopback=insecure,
        _env_file=None,
    )


def production_policy():
    return build_http_auth_policy(settings_for(PROD_ORIGIN), environment="production")


def development_policy():
    return build_http_auth_policy(
        settings_for(DEV_ORIGIN, insecure=True), environment="development"
    )


def request_with(*headers):
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/auth/logout",
            "headers": [
                (name.lower().encode("ascii"), value.encode("ascii"))
                for name, value in headers
            ],
        }
    )


def issued_session(*, expiry=None, token=None, csrf=None):
    return IssuedSession(
        principal=SessionPrincipal(
            user_id=uuid4(),
            username="synthetic-user",
            role="reader",
            auth_version=1,
            session_id=uuid4(),
            idle_expires_at=NOW + timedelta(minutes=15),
            absolute_expires_at=(
                NOW + timedelta(hours=8) if expiry is None else expiry
            ),
        ),
        session_token=generate_session_token() if token is None else token,
        csrf_token=generate_session_token() if csrf is None else csrf,
    )


def response_cookies(response):
    parsed = SimpleCookie()
    for header in response.headers.getlist("set-cookie"):
        parsed.load(header)
    return parsed


class HTTPAuthSettingsTests(unittest.TestCase):
    def test_requires_explicit_origins(self):
        with self.assertRaises(HTTPPolicyConfigurationError):
            build_http_auth_policy(settings_for(), environment="production")

    def test_loads_environment_configuration(self):
        env = {
            "KIP_AUTH_HTTP_ALLOWED_ORIGINS": f'["{DEV_ORIGIN}"]',
            "KIP_AUTH_HTTP_ALLOW_INSECURE_LOOPBACK": "true",
        }
        with patch.dict(os.environ, env, clear=True):
            config = HTTPAuthSettings(_env_file=None)
        policy = build_http_auth_policy(config, environment="development")
        self.assertEqual(policy.allowed_origins, frozenset({DEV_ORIGIN}))
        self.assertFalse(policy.secure_cookies)

    def test_https_secure_by_default_in_all_environments(self):
        for environment in ("development", "test", "production", "staging"):
            with self.subTest(environment=environment):
                policy = build_http_auth_policy(
                    settings_for(PROD_ORIGIN), environment=environment
                )
                self.assertTrue(policy.secure_cookies)
                self.assertEqual(policy.session_cookie, "__Host-kip_session")
                self.assertEqual(policy.csrf_cookie, "__Host-kip_csrf")

    def test_loopback_http_is_explicit_and_separate(self):
        for origin in (
            DEV_ORIGIN, "http://localhost:3001", "http://[::1]:3000"
        ):
            with self.subTest(origin=origin):
                policy = build_http_auth_policy(
                    settings_for(origin, insecure=True), environment="development"
                )
                self.assertFalse(policy.secure_cookies)
                self.assertEqual(policy.session_cookie, "kip_dev_session")
                self.assertEqual(policy.csrf_cookie, "kip_dev_csrf")

    def test_refuses_http_without_opt_in_or_outside_development_and_test(self):
        for environment, opt_in in (
            ("development", False),
            ("test", False),
            ("production", True),
            ("staging", True),
        ):
            with self.subTest(environment=environment, opt_in=opt_in):
                with self.assertRaises(HTTPPolicyConfigurationError):
                    build_http_auth_policy(
                        settings_for(DEV_ORIGIN, insecure=opt_in),
                        environment=environment,
                    )

    def test_refuses_network_http_and_mixed_transport(self):
        for origins in (
            ("http://192.0.2.10:3000",),
            ("http://localhost.evil.test:3000",),
            (DEV_ORIGIN, PROD_ORIGIN),
        ):
            with self.subTest(origins=origins):
                with self.assertRaises(HTTPPolicyConfigurationError):
                    build_http_auth_policy(
                        settings_for(*origins, insecure=True),
                        environment="development",
                    )

    def test_rejects_noncanonical_or_ambiguous_origins(self):
        for origin in (
            "*", "null", "file://localhost", "https://", "https://*.example.test",
            "https://kip.example.test/", "https://kip.example.test/path",
            "https://kip.example.test?x=y", "https://kip.example.test?",
            "https://kip.example.test#fragment", "https://user@kip.example.test",
            "https://kip.example.test:443", "https://kip.example.test:0",
            "https://kip.example.test:65536", "https://KIP.example.test",
            " https://kip.example.test", "https://kip.example.test,evil.test",
            "https://kip.example.test.", "https://kip.example.test\t",
            "https://kip.example.test\\evil.test", "https://kip..example.test",
        ):
            with self.subTest(origin=origin):
                with self.assertRaises(HTTPPolicyConfigurationError):
                    build_http_auth_policy(
                        settings_for(origin), environment="production"
                    )


class RequestPolicyTests(unittest.TestCase):
    def test_accepts_only_exact_trusted_origin(self):
        require_trusted_origin(
            request_with(("Origin", PROD_ORIGIN)), production_policy()
        )
        for headers in (
            (),
            (("Origin", "null"),),
            (("Origin", "https://kip.example.test.evil.test"),),
            (("Origin", "https://kip.example.test:444"),),
            (("Origin", PROD_ORIGIN + "/"),),
            (("Origin", PROD_ORIGIN), ("Origin", PROD_ORIGIN)),
            (("Origin", PROD_ORIGIN + ", " + PROD_ORIGIN),),
            (("Host", "kip.example.test"), ("X-Forwarded-Host", "kip.example.test")),
        ):
            with self.subTest(headers=headers):
                with self.assertRaises(OriginRejectedError):
                    require_trusted_origin(
                        request_with(*headers), production_policy()
                    )

    def test_requires_json_content_type(self):
        for value in ("application/json", "application/json; charset=utf-8"):
            require_json_content_type(request_with(("Content-Type", value)))
        for headers in (
            (),
            (("Content-Type", "text/plain"),),
            (("Content-Type", "application/x-www-form-urlencoded"),),
            (("Content-Type", "multipart/form-data; boundary=example"),),
            (("Content-Type", "application/json"), ("Content-Type", "text/plain")),
        ):
            with self.subTest(headers=headers):
                with self.assertRaises(JSONContentTypeError):
                    require_json_content_type(request_with(*headers))

    def test_accepts_valid_session_cookie_and_ignores_other_cookies(self):
        policy = production_policy()
        token = generate_session_token()
        request = request_with(
            ("Cookie", f"theme=dark; {policy.session_cookie}={token}")
        )
        self.assertEqual(read_session_cookie(request, policy), token)

    def test_rejects_missing_malformed_duplicate_and_wrong_environment_cookie(self):
        policy = production_policy()
        name = policy.session_cookie
        token = generate_session_token()
        for headers in (
            (),
            (("Authorization", f"Bearer {token}"),),
            (("Cookie", f"kip_dev_session={token}"),),
            (("Cookie", f"{name}=invalid"),),
            (("Cookie", f'{name}="{token}"'),),
            (("Cookie", f"{name}={token}; {name}={token}"),),
            (("Cookie", f"{name}={token}"), ("Cookie", f"{name}=invalid")),
        ):
            with self.subTest(headers=headers):
                with self.assertRaises(SessionCookieError):
                    read_session_cookie(request_with(*headers), policy)

    def test_accepts_matching_csrf_cookie_and_header(self):
        policy = production_policy()
        token = generate_session_token()
        request = request_with(
            ("Cookie", f"{policy.csrf_cookie}={token}"),
            (CSRF_HEADER, token),
        )
        self.assertEqual(read_csrf_token(request, policy), token)

    def test_rejects_missing_malformed_mismatched_and_duplicate_csrf(self):
        policy = production_policy()
        name = policy.csrf_cookie
        token = generate_session_token()
        cookie = ("Cookie", f"{name}={token}")
        header = (CSRF_HEADER, token)
        for headers in (
            (),
            (cookie,),
            (header,),
            (cookie, (CSRF_HEADER, "invalid")),
            (cookie, (CSRF_HEADER, generate_session_token())),
            (cookie, header, header),
            (cookie, cookie, header),
        ):
            with self.subTest(headers=headers):
                with self.assertRaises(CSRFRequestError):
                    read_csrf_token(request_with(*headers), policy)


class CookieResponseTests(unittest.TestCase):
    def test_production_cookies_are_host_only_secure_and_session_is_httponly(self):
        policy = production_policy()
        issued = issued_session()
        response = Response()
        set_session_cookies(response, policy, issued, now=NOW)
        cookies = response_cookies(response)
        self.assertEqual(set(cookies), {policy.session_cookie, policy.csrf_cookie})

        session = cookies[policy.session_cookie]
        csrf = cookies[policy.csrf_cookie]
        self.assertEqual(session.value, issued.session_token)
        self.assertEqual(csrf.value, issued.csrf_token)
        self.assertTrue(session["httponly"])
        self.assertFalse(csrf["httponly"])
        for cookie in (session, csrf):
            self.assertTrue(cookie["secure"])
            self.assertFalse(cookie["domain"])
            self.assertEqual(cookie["path"], "/")
            self.assertEqual(cookie["samesite"], "strict")
            self.assertEqual(cookie["max-age"], "28800")
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertNotIn(issued.session_token.encode(), response.body)
        self.assertNotIn(issued.csrf_token.encode(), response.body)

    def test_development_cookies_use_distinct_names_and_no_secure_flag(self):
        policy = development_policy()
        response = Response()
        set_session_cookies(response, policy, issued_session(), now=NOW)
        cookies = response_cookies(response)
        self.assertEqual(set(cookies), {"kip_dev_session", "kip_dev_csrf"})
        self.assertTrue(cookies[policy.session_cookie]["httponly"])
        for cookie in cookies.values():
            self.assertFalse(cookie["secure"])
            self.assertFalse(cookie["domain"])

    def test_refuses_expired_naive_or_invalid_credentials_before_setting_cookies(self):
        token = generate_session_token()
        for issued in (
            issued_session(expiry=NOW),
            issued_session(expiry=NOW.replace(tzinfo=None)),
            issued_session(token="invalid"),
            issued_session(csrf="invalid"),
            issued_session(token=token, csrf=token),
        ):
            with self.subTest(issued=issued):
                response = Response()
                with self.assertRaises(SessionCookieError):
                    set_session_cookies(response, production_policy(), issued, now=NOW)
                self.assertEqual(response.headers.getlist("set-cookie"), [])

    def test_clear_cookies_with_matching_attributes_and_no_cache(self):
        for policy in (production_policy(), development_policy()):
            with self.subTest(secure=policy.secure_cookies):
                response = Response()
                clear_session_cookies(response, policy)
                cookies = response_cookies(response)
                self.assertEqual(set(cookies), {
                    policy.session_cookie, policy.csrf_cookie
                })
                for cookie in cookies.values():
                    self.assertEqual(cookie["max-age"], "0")
                    self.assertEqual(cookie["path"], "/")
                    self.assertEqual(cookie["samesite"], "strict")
                    self.assertFalse(cookie["domain"])
                    self.assertEqual(bool(cookie["secure"]), policy.secure_cookies)
                self.assertTrue(cookies[policy.session_cookie]["httponly"])
                self.assertFalse(cookies[policy.csrf_cookie]["httponly"])
                self.assertEqual(response.headers["cache-control"], "no-store")

    def test_no_store_can_be_applied_to_error_responses(self):
        response = Response(status_code=401, headers={"Cache-Control": "public"})
        prevent_auth_caching(response)
        self.assertEqual(response.headers["cache-control"], "no-store")
