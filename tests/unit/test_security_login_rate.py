"""Pure policy regression coverage for account-independent login admission."""

import os
import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from pydantic import ValidationError

from app.security.login_rate_limit import (
    GLOBAL_BUCKET_KEY,
    LoginAdmission,
    LoginRateSettings,
    account_bucket_key,
    retry_after_if_limited,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)


class LoginRatePolicyTests(unittest.TestCase):
    def test_conservative_defaults(self):
        with patch.dict(os.environ, {}, clear=True):
            config = LoginRateSettings(_env_file=None)
        self.assertEqual(config.account_limit, 5)
        self.assertEqual(config.account_window_seconds, 300)
        self.assertEqual(config.global_limit, 30)
        self.assertEqual(config.global_window_seconds, 60)

    def test_environment_config_is_explicit(self):
        with patch.dict(
            os.environ,
            {"KIP_AUTH_RATE_ACCOUNT_LIMIT": "4", "KIP_AUTH_RATE_GLOBAL_LIMIT": "20"},
            clear=True,
        ):
            config = LoginRateSettings(_env_file=None)
        self.assertEqual(config.account_limit, 4)
        self.assertEqual(config.global_limit, 20)

    def test_unsafe_configuration_is_rejected(self):
        for values in (
            {"account_limit": 0},
            {"account_limit": 21},
            {"account_window_seconds": 59},
            {"account_window_seconds": 901},
            {"global_limit": 0},
            {"global_limit": 121},
            {"global_window_seconds": 59},
            {"global_window_seconds": 301},
        ):
            with self.subTest(values=values):
                with self.assertRaises(ValidationError):
                    LoginRateSettings(_env_file=None, **values)

    def test_bucket_key_matches_username_normalization(self):
        key = account_bucket_key("Synthetic-User")
        self.assertEqual(key, account_bucket_key("synthetic-user"))
        self.assertNotEqual(key, account_bucket_key("synthetic-other"))
        self.assertNotEqual(key, GLOBAL_BUCKET_KEY)
        self.assertRegex(key, r"^[0-9a-f]{64}$")
        self.assertNotIn("synthetic-user", key)

    def test_invalid_usernames_share_a_bounded_bucket(self):
        invalid = ("", " invalid ", "a" * 65, "🤖", "a", "invalid@user")
        keys = {account_bucket_key(value) for value in invalid}
        self.assertEqual(len(keys), 1)
        key = next(iter(keys))
        self.assertNotEqual(key, account_bucket_key("valid-user"))
        self.assertNotEqual(key, GLOBAL_BUCKET_KEY)

    def test_retry_delay_is_rounded_up(self):
        expiry = NOW + timedelta(seconds=1, microseconds=200000)
        self.assertEqual(
            retry_after_if_limited(attempts=5, expires_at=expiry, limit=5, now=NOW),
            2,
        )

    def test_unexhausted_or_expired_windows_do_not_deny(self):
        self.assertIsNone(
            retry_after_if_limited(
                attempts=4, expires_at=NOW + timedelta(seconds=60), limit=5, now=NOW
            )
        )
        self.assertIsNone(
            retry_after_if_limited(attempts=5, expires_at=NOW, limit=5, now=NOW)
        )

    def test_admission_result_does_not_reveal_bucket_identity(self):
        self.assertEqual(LoginAdmission(True).retry_after_seconds, None)
        self.assertEqual(LoginAdmission(False, 30).retry_after_seconds, 30)
        self.assertEqual(set(LoginAdmission.__dataclass_fields__), {
            "allowed", "retry_after_seconds"
        })
