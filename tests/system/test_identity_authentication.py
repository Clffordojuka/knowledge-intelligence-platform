"""Actual PostgreSQL authentication service acceptance, isolated and synthetic."""

import os
import re
from uuid import uuid4

import pytest
from sqlalchemy import delete, select, text

from app.core.config import settings
from app.database.models import AuthSession, UserAccount
from app.database.session import SessionLocal, engine
from app.security.authentication import AuthenticationService, InvalidSessionError
from app.security.config import AuthSettings
from app.security.passwords import hash_password
from app.security.session_tokens import digest_session_token


def test_session_lifecycle_against_migrated_disposable_postgres():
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

    with engine.connect() as db:
        identity = db.execute(text("SELECT current_database(), current_user")).one()
        assert tuple(identity) == (target, "kip_test_runner")

    user_id = uuid4()
    username = f"test-auth-{user_id.hex}"
    password = "synthetic isolated system password"
    try:
        with SessionLocal() as db, db.begin():
            db.add(
                UserAccount(
                    id=user_id,
                    username=username,
                    password_hash=hash_password(password),
                    role="reader",
                    is_active=True,
                )
            )

        auth = AuthenticationService(SessionLocal, AuthSettings(_env_file=None))
        issued = auth.login(username, password)
        assert issued.principal.user_id == user_id
        assert auth.authenticate_session_with_csrf(
            issued.session_token, issued.csrf_token
        ).session_id == issued.principal.session_id

        with SessionLocal() as db:
            persisted = db.get(AuthSession, issued.principal.session_id)
            assert persisted.token_digest == digest_session_token(issued.session_token)
            assert persisted.csrf_token_digest == digest_session_token(
                issued.csrf_token
            )
            assert persisted.absolute_expires_at.utcoffset() is not None

        auth.logout(issued.session_token, issued.csrf_token)
        with pytest.raises(InvalidSessionError):
            auth.authenticate_session(issued.session_token)
        with SessionLocal() as db:
            persisted = db.get(AuthSession, issued.principal.session_id)
            assert persisted.revoked_at is not None

    finally:
        with SessionLocal() as db, db.begin():
            db.execute(delete(UserAccount).where(UserAccount.id == user_id))
        with SessionLocal() as db:
            assert db.scalar(
                select(AuthSession.id).where(AuthSession.user_id == user_id)
            ) is None
