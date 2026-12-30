"""Verify fixed authentication event fields, safe serialization and attribution."""

import json
import unittest
from unittest.mock import patch
from uuid import uuid4

from app.core.logging import JSONFormatter
from app.security.audit import (
    AuthAuditAction,
    AuthAuditReason,
    auth_audit_status,
    record_authentication_event,
)

LOGGER = "app.security.audit"


class AuthenticationAuditTests(unittest.TestCase):
    def test_successful_event_has_verified_actor_and_correlation(self):
        actor_id = uuid4()
        with patch("app.security.audit.get_correlation_id", return_value="audit-001"):
            with self.assertLogs(LOGGER, level="INFO") as captured:
                record_authentication_event(
                    AuthAuditAction.LOGIN,
                    AuthAuditReason.AUTHENTICATED,
                    actor_user_id=actor_id,
                )
        self.assertEqual(len(captured.records), 1)
        payload = json.loads(JSONFormatter().format(captured.records[0]))
        self.assertEqual(payload["event"], "authentication_audit")
        self.assertEqual(payload["security_action"], "login")
        self.assertEqual(payload["reason_code"], "authenticated")
        self.assertEqual(payload["outcome"], "success")
        self.assertEqual(payload["status"], 200)
        self.assertEqual(payload["actor_user_id"], str(actor_id))
        self.assertEqual(payload["correlation_id"], "audit-001")
        self.assertEqual(payload["message"], "Authentication security event.")

    def test_rejected_events_do_not_claim_actor_identity(self):
        with self.assertLogs(LOGGER, level="INFO") as captured:
            record_authentication_event(
                AuthAuditAction.LOGIN, AuthAuditReason.INVALID_CREDENTIALS
            )
            record_authentication_event(
                AuthAuditAction.LOGOUT, AuthAuditReason.CSRF_SESSION_REJECTED
            )
        payloads = [
            json.loads(JSONFormatter().format(record)) for record in captured.records
        ]
        self.assertEqual([item["status"] for item in payloads], [401, 403])
        for payload in payloads:
            self.assertEqual(payload["outcome"], "rejected")
            self.assertNotIn("actor_user_id", payload)

    def test_unavailable_is_distinct_from_credential_rejection(self):
        with self.assertLogs(LOGGER, level="ERROR") as captured:
            record_authentication_event(
                AuthAuditAction.LOGIN, AuthAuditReason.RATE_STORE_UNAVAILABLE
            )
        payload = json.loads(JSONFormatter().format(captured.records[0]))
        self.assertEqual(payload["outcome"], "unavailable")
        self.assertEqual(payload["status"], 503)
        self.assertEqual(payload["reason_code"], "rate_store_unavailable")

    def test_rejects_untrusted_action_or_reason_strings(self):
        with self.assertRaises(ValueError):
            record_authentication_event(
                "untrusted input", AuthAuditReason.INVALID_REQUEST
            )
        with self.assertRaises(ValueError):
            auth_audit_status("untrusted reason")

    def test_only_verified_success_can_include_an_actor(self):
        with self.assertRaises(ValueError):
            record_authentication_event(
                AuthAuditAction.LOGIN, AuthAuditReason.AUTHENTICATED
            )
        with self.assertRaises(ValueError):
            record_authentication_event(
                AuthAuditAction.LOGIN,
                AuthAuditReason.AUTHENTICATED,
                actor_user_id="synthetic raw identifier",
            )
        with self.assertRaises(ValueError):
            record_authentication_event(
                AuthAuditAction.LOGIN,
                AuthAuditReason.INVALID_CREDENTIALS,
                actor_user_id=uuid4(),
            )
        with self.assertRaises(ValueError):
            record_authentication_event(
                AuthAuditAction.LOGIN,
                AuthAuditReason.SESSION_REVOKED,
                actor_user_id=uuid4(),
            )
