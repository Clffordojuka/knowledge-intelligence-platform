"""Ensure an unavailable admission store never allows password verification."""

from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from app.security.login_rate_limit import LoginRateSettings
from app.security.login_rate_store import LoginRateLimiter, LoginRateUnavailableError


def test_non_postgres_store_fails_closed():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    try:
        limiter = LoginRateLimiter(
            sessionmaker(bind=engine), LoginRateSettings(_env_file=None)
        )
        with pytest.raises(LoginRateUnavailableError, match="requires PostgreSQL"):
            limiter.reserve_attempt("synthetic-user")
    finally:
        engine.dispose()


def test_connection_failure_does_not_leak_database_details():
    def fail():
        raise SQLAlchemyError("synthetic private connection parameters")

    limiter = LoginRateLimiter(fail, LoginRateSettings(_env_file=None))
    with pytest.raises(LoginRateUnavailableError) as captured:
        limiter.reserve_attempt("synthetic-user")
    assert str(captured.value) == "Login admission unavailable."
    assert captured.value.__suppress_context__


def test_transaction_error_fails_closed_without_credential_details():
    db = MagicMock()
    db.__enter__.return_value = db
    db.get_bind.return_value.dialect.name = "postgresql"
    db.execute.side_effect = SQLAlchemyError("synthetic diagnostic detail")
    limiter = LoginRateLimiter(lambda: db, LoginRateSettings(_env_file=None))
    with pytest.raises(LoginRateUnavailableError, match="^Login admission unavailable"):
        limiter.reserve_attempt("synthetic-user")
    db.get.assert_not_called()
    db.add.assert_not_called()


def test_failed_commit_never_returns_an_admission():
    from datetime import UTC, datetime

    db = MagicMock()
    db.__enter__.return_value = db
    db.get_bind.return_value.dialect.name = "postgresql"
    db.scalar.return_value = datetime(2026, 1, 1, tzinfo=UTC)
    db.get.return_value = None
    db.begin.return_value.__exit__.side_effect = SQLAlchemyError(
        "synthetic commit failure"
    )
    limiter = LoginRateLimiter(lambda: db, LoginRateSettings(_env_file=None))
    with pytest.raises(LoginRateUnavailableError, match="^Login admission unavailable"):
        limiter.reserve_attempt("synthetic-user")
    assert db.add.call_count == 2
    db.flush.assert_called_once()
