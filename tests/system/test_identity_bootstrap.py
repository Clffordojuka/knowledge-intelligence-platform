"""Prove first-account bootstrap against isolated, migrated PostgreSQL."""

import os
import re
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select, text

from app.core.config import settings
from app.database.models import AuthSession, UserAccount
from app.database.session import SessionLocal, engine
from app.security.passwords import verify_password
from app.security.provisioning import (
    BootstrapClosedError,
    BootstrapStatus,
    bootstrap_first_administrator,
    get_bootstrap_status,
)


def test_initial_administrator_provisioning_is_atomic_and_one_time():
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

    assert get_bootstrap_status(SessionLocal) == BootstrapStatus(0, 0)
    password = "synthetic isolated bootstrap test phrase"
    names = [f"test-bootstrap-{uuid4().hex}" for _ in range(3)]
    barrier = Barrier(2)

    def attempt(username):
        barrier.wait(timeout=15)
        try:
            return bootstrap_first_administrator(SessionLocal, username, password)
        except BootstrapClosedError:
            return None

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(attempt, names[:2]))
        winners = [result for result in results if result is not None]
        assert len(winners) == 1
        winner = winners[0]
        assert get_bootstrap_status(SessionLocal) == BootstrapStatus(1, 1)

        with SessionLocal() as db:
            account = db.get(UserAccount, winner.user_id)
            assert account.username == winner.username
            assert account.role == "administrator"
            assert account.is_active
            assert account.auth_version == 1
            assert account.password_hash != password
            assert verify_password(password, account.password_hash)
            assert db.scalar(select(func.count()).select_from(AuthSession)) == 0

        with pytest.raises(BootstrapClosedError):
            bootstrap_first_administrator(SessionLocal, names[2], password)

        # A disabled existing identity must also close initial provisioning.
        with SessionLocal() as db, db.begin():
            account = db.get(UserAccount, winner.user_id)
            account.is_active = False
            account.role = "reader"
            account.auth_version += 1

        assert get_bootstrap_status(SessionLocal) == BootstrapStatus(1, 0)
        with pytest.raises(BootstrapClosedError):
            bootstrap_first_administrator(SessionLocal, names[2], password)

    finally:
        with SessionLocal() as db, db.begin():
            db.execute(delete(UserAccount).where(UserAccount.username.in_(names)))
        assert get_bootstrap_status(SessionLocal) == BootstrapStatus(0, 0)
