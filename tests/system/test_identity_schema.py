"""Verify the migrated identity schema in the existing isolated PostgreSQL run."""

import os
import re

import pytest
from sqlalchemy import inspect, text

from app.core.config import settings
from app.database.session import engine


def test_identity_schema_is_present_in_disposable_postgres():
    run_id = os.environ.get("KIP_SYSTEM_TEST_RUN_ID")
    if run_id is None:
        pytest.skip("Use scripts/run_isolated_backend_tests.py --system.")
    if re.fullmatch(r"[0-9a-f]{16}", run_id) is None:
        pytest.fail("Invalid isolated system-test identifier.")

    target = f"kip_test_{run_id}"
    assert settings.environment == "test"
    assert settings.postgres_db == target
    assert settings.postgres_user == "kip_test_runner"
    assert settings.postgres_host == "127.0.0.1"
    assert settings.postgres_port != 5432
    assert settings.openai_api_key is None

    # Read-only inspection; don't create or delete any tables in this test.
    with engine.connect() as conn:
        identity = conn.execute(
            text("SELECT current_database(), current_user")
        ).one()
        assert tuple(identity) == (target, "kip_test_runner")
        inspector = inspect(conn)

        assert {"documents", "chunks", "users", "auth_sessions"}.issubset(
            inspector.get_table_names()
        )
        users = {item["name"] for item in inspector.get_columns("users")}
        sessions = {item["name"] for item in inspector.get_columns("auth_sessions")}
        assert {
            "username", "password_hash", "role", "is_active", "auth_version"
        } <= users
        assert {
            "user_id",
            "token_digest",
            "csrf_token_digest",
            "auth_version",
            "created_at",
            "last_seen_at",
            "idle_expires_at",
            "absolute_expires_at",
            "revoked_at",
        } <= sessions
        assert "password" not in users
        assert not {"token", "csrf_token"}.intersection(sessions)

        assert any(
            item["column_names"] == ["username"]
            for item in inspector.get_unique_constraints("users")
        )
        assert any(
            item["column_names"] == ["token_digest"]
            for item in inspector.get_unique_constraints("auth_sessions")
        )
        assert any(
            item["constrained_columns"] == ["user_id"]
            and item["referred_table"] == "users"
            and item["options"].get("ondelete") == "CASCADE"
            for item in inspector.get_foreign_keys("auth_sessions")
        )
        assert {
            "ck_auth_sessions_expiration",
            "ck_auth_sessions_revocation",
            "ck_auth_sessions_separate_credentials",
        }.issubset(
            {item["name"] for item in inspector.get_check_constraints("auth_sessions")}
        )
