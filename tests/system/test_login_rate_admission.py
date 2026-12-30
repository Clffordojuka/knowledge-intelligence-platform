"""Prove persistent admission and concurrency in disposable PostgreSQL only."""

import os
import re
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import delete, func, inspect, select, text, update

from app.core.config import settings
from app.database.models import LoginAttemptBucket
from app.database.session import SessionLocal, engine
from app.security.login_rate_limit import GLOBAL_BUCKET_KEY, LoginRateSettings
from app.security.login_rate_store import LoginRateLimiter


@pytest.fixture
def isolated_rate_store():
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
        columns = inspect(db).get_columns("login_attempt_buckets")
        assert {column["name"] for column in columns} == {
            "scope", "key_digest", "attempt_count", "window_expires_at"
        }

    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(LoginAttemptBucket)) == 0
    try:
        yield
    finally:
        # Only this test-specific table on the verified disposable database.
        with SessionLocal() as db, db.begin():
            db.execute(delete(LoginAttemptBucket))


def new_limiter(*, account_limit=2, global_limit=5):
    # Two instances deliberately share the same database-backed counters.
    return LoginRateLimiter(
        SessionLocal,
        LoginRateSettings(
            account_limit=account_limit,
            account_window_seconds=300,
            global_limit=global_limit,
            global_window_seconds=60,
            _env_file=None,
        ),
    )


def test_account_limit_survives_new_service_instances_and_case_variants(
    isolated_rate_store,
):
    assert new_limiter().reserve_attempt("synthetic-user").allowed
    assert new_limiter().reserve_attempt("SYNTHETIC-USER").allowed
    denial = new_limiter().reserve_attempt("Synthetic-User")
    assert not denial.allowed
    assert 1 <= denial.retry_after_seconds <= 300

    with SessionLocal() as db:
        rows = db.scalars(select(LoginAttemptBucket)).all()
        assert len(rows) == 2
        assert all(row.attempt_count == 2 for row in rows)
        assert all(len(row.key_digest) == 64 for row in rows)
        assert all("synthetic-user" not in row.key_digest for row in rows)

    # Expiration is based on PostgreSQL time, not time from the caller.
    with SessionLocal() as db, db.begin():
        db.execute(
            update(LoginAttemptBucket).values(
                window_expires_at=func.clock_timestamp() - text("interval '1 second'")
            )
        )
    assert new_limiter().reserve_attempt("synthetic-user").allowed
    with SessionLocal() as db:
        assert all(
            row.attempt_count == 1
            for row in db.scalars(select(LoginAttemptBucket)).all()
        )


def test_global_limit_bounds_distinct_account_buckets(isolated_rate_store):
    limiter = new_limiter(account_limit=2, global_limit=3)
    for i in range(3):
        assert limiter.reserve_attempt(f"synthetic-user-{i}").allowed

    for i in range(3, 20):
        denial = limiter.reserve_attempt(f"synthetic-user-{i}")
        assert not denial.allowed
        assert 1 <= denial.retry_after_seconds <= 60

    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(LoginAttemptBucket)) == 4
        bucket = db.get(LoginAttemptBucket, ("global", GLOBAL_BUCKET_KEY))
        assert bucket.attempt_count == 3


def test_concurrent_attempts_cannot_exceed_account_or_global_quota(isolated_rate_store):
    barrier = Barrier(6)

    def attempt(i):
        limiter = new_limiter(account_limit=1, global_limit=2)
        barrier.wait(timeout=20)
        return limiter.reserve_attempt(f"synthetic-race-{i % 3}")

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(attempt, range(6)))

    assert sum(result.allowed for result in results) == 2
    assert all(
        result.retry_after_seconds is not None
        for result in results
        if not result.allowed
    )
    with SessionLocal() as db:
        bucket = db.get(LoginAttemptBucket, ("global", GLOBAL_BUCKET_KEY))
        assert bucket.attempt_count == 2
        accounts = db.scalars(
            select(LoginAttemptBucket).where(LoginAttemptBucket.scope == "account")
        ).all()
        assert len(accounts) == 2
        assert all(account.attempt_count == 1 for account in accounts)
