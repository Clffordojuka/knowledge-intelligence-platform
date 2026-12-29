"""Authentication service tests using disposable in-memory identity storage."""

from datetime import UTC, datetime, timedelta

import pytest
from argon2 import PasswordHasher
from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

from app.database.models import AuthSession, UserAccount
from app.security import authentication
from app.security.authentication import (
    AuthenticationService,
    AuthenticationUnavailableError,
    CSRFValidationError,
    InvalidCredentialsError,
    InvalidSessionError,
)
from app.security.config import AuthSettings
from app.security.passwords import hash_password, password_needs_rehash, verify_password
from app.security.session_tokens import digest_session_token, generate_session_token

PASSWORD = "synthetic long local passphrase"
START = datetime(2026, 1, 1, tzinfo=UTC)


class Clock:
    def __init__(self):
        self.now = START

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += timedelta(seconds=seconds)


@pytest.fixture(scope="module")
def encoded_password():
    return hash_password(PASSWORD)


@pytest.fixture
def factory():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql("PRAGMA foreign_keys=ON")
            UserAccount.__table__.create(conn)
            AuthSession.__table__.create(conn)
        yield sessionmaker(bind=engine, autoflush=False)
    finally:
        engine.dispose()


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def service(factory, clock):
    return AuthenticationService(
        factory,
        AuthSettings(
            _env_file=None, session_idle_seconds=120, session_absolute_seconds=300
        ),
        clock=clock,
    )


@pytest.fixture
def user_id(factory, encoded_password):
    return _seed_user(factory, encoded_password)


def _seed_user(factory, encoded_password, **overrides):
    with factory() as db, db.begin():
        user = UserAccount(
            **{
                "username": "local-user",
                "password_hash": encoded_password,
                "role": "reader",
                "is_active": True,
                **overrides,
            }
        )
        db.add(user)
        db.flush()
        return user.id


def _session_count(factory):
    with factory() as db:
        return db.scalar(select(func.count()).select_from(AuthSession))


def test_login_issues_independent_credentials_and_persists_digests(
    service, factory, user_id
):
    issued = service.login("LOCAL-USER", PASSWORD)
    assert issued.principal.user_id == user_id
    assert issued.principal.username == "local-user"
    assert issued.principal.role == "reader"
    assert issued.principal.auth_version == 1
    assert issued.principal.idle_expires_at == START + timedelta(seconds=120)
    assert issued.principal.absolute_expires_at == START + timedelta(seconds=300)
    assert issued.session_token != issued.csrf_token
    assert issued.session_token not in repr(issued)
    assert issued.csrf_token not in repr(issued)

    with factory() as db:
        session = db.get(AuthSession, issued.principal.session_id)
        assert session.token_digest == digest_session_token(issued.session_token)
        assert session.csrf_token_digest == digest_session_token(issued.csrf_token)
        assert issued.session_token != session.token_digest
        assert issued.csrf_token != session.csrf_token_digest
        assert session.revoked_at is None
        assert session.auth_version == 1


def test_separate_logins_create_different_sessions(service, factory, user_id):
    first = service.login("local-user", PASSWORD)
    second = service.login("local-user", PASSWORD)
    assert first.principal.session_id != second.principal.session_id
    assert first.session_token != second.session_token
    assert first.csrf_token != second.csrf_token
    assert _session_count(factory) == 2


@pytest.mark.parametrize(
    "username,password",
    [
        ("unknown-user", PASSWORD),
        ("local-user", "wrong password"),
        ("local-user", ""),
        ("invalid username", PASSWORD),
        ("LOCAL-USER", "x" * 129),
    ],
)
def test_login_failure_is_generic_and_creates_no_session(
    service, factory, user_id, username, password
):
    with pytest.raises(InvalidCredentialsError, match="Invalid username or password"):
        service.login(username, password)
    assert _session_count(factory) == 0


def test_unknown_user_still_performs_dummy_password_verification(
    service, monkeypatch, factory
):
    calls = []
    original = authentication.verify_password

    def verify(password, encoded):
        calls.append(encoded)
        return original(password, encoded)

    monkeypatch.setattr(authentication, "verify_password", verify)
    with pytest.raises(InvalidCredentialsError):
        service.login("unknown-user", PASSWORD)
    assert calls == [service._dummy_hash]
    assert _session_count(factory) == 0


def test_disabled_account_cannot_login(service, factory, encoded_password):
    _seed_user(factory, encoded_password, is_active=False)
    with pytest.raises(InvalidCredentialsError, match="Invalid username or password"):
        service.login("local-user", PASSWORD)
    assert _session_count(factory) == 0


def test_refresh_extends_idle_but_never_absolute_expiry(service, clock, user_id):
    issued = service.login("local-user", PASSWORD)
    for seconds, expected in ((100, 220), (100, 300), (99, 300)):
        clock.advance(seconds)
        principal = service.authenticate_session(issued.session_token)
        assert principal.idle_expires_at == START + timedelta(seconds=expected)
        assert principal.absolute_expires_at == START + timedelta(seconds=300)

    clock.advance(1)
    with pytest.raises(InvalidSessionError):
        service.authenticate_session(issued.session_token)


def test_idle_timeout_is_inclusive(service, clock, user_id):
    issued = service.login("local-user", PASSWORD)
    clock.advance(120)
    with pytest.raises(InvalidSessionError):
        service.authenticate_session(issued.session_token)


def test_clock_regression_fails_closed(service, clock, user_id):
    issued = service.login("local-user", PASSWORD)
    clock.advance(-1)
    with pytest.raises(InvalidSessionError):
        service.authenticate_session(issued.session_token)


@pytest.mark.parametrize("session_token", [None, "", "invalid", "a" * 43])
def test_invalid_session_tokens_fail_closed(service, session_token):
    with pytest.raises(InvalidSessionError, match="Authentication is required"):
        service.authenticate_session(session_token)


def test_unrecognized_well_formed_token_fails_closed(service):
    with pytest.raises(InvalidSessionError):
        service.authenticate_session(generate_session_token())


@pytest.mark.parametrize("change", [{"is_active": False}, {"auth_version": 2}])
def test_account_state_change_invalidates_existing_session(
    service, factory, user_id, change
):
    issued = service.login("local-user", PASSWORD)
    with factory() as db, db.begin():
        user = db.get(UserAccount, user_id)
        for key, value in change.items():
            setattr(user, key, value)

    with pytest.raises(InvalidSessionError):
        service.authenticate_session(issued.session_token)


def test_version_change_between_verification_and_issuance_denies_login(
    service, factory, user_id, monkeypatch
):
    original = authentication.verify_password

    def verify(password, encoded):
        valid = original(password, encoded)
        with factory() as db, db.begin():
            db.get(UserAccount, user_id).auth_version += 1
        return valid

    monkeypatch.setattr(authentication, "verify_password", verify)
    with pytest.raises(InvalidCredentialsError):
        service.login("local-user", PASSWORD)
    assert _session_count(factory) == 0


def test_valid_csrf_token_is_session_bound(service, user_id):
    first = service.login("local-user", PASSWORD)
    second = service.login("local-user", PASSWORD)

    principal = service.authenticate_session_with_csrf(
        first.session_token, first.csrf_token
    )
    assert principal.session_id == first.principal.session_id

    with pytest.raises(CSRFValidationError):
        service.authenticate_session_with_csrf(first.session_token, second.csrf_token)


@pytest.mark.parametrize("bad_csrf", [None, "", "invalid", "a" * 43])
def test_invalid_csrf_does_not_refresh_or_revoke_session(
    service, factory, clock, user_id, bad_csrf
):
    issued = service.login("local-user", PASSWORD)
    clock.advance(20)
    with pytest.raises(CSRFValidationError):
        service.authenticate_session_with_csrf(issued.session_token, bad_csrf)
    with pytest.raises(CSRFValidationError):
        service.logout(issued.session_token, bad_csrf)

    with factory() as db:
        session = db.get(AuthSession, issued.principal.session_id)
        assert session.last_seen_at == START.replace(tzinfo=None)
        assert session.revoked_at is None


def test_logout_revokes_only_current_session(service, factory, clock, user_id):
    first = service.login("local-user", PASSWORD)
    second = service.login("local-user", PASSWORD)
    clock.advance(10)
    service.logout(first.session_token, first.csrf_token)

    with factory() as db:
        session = db.get(AuthSession, first.principal.session_id)
        assert session.revoked_at == clock.now.replace(tzinfo=None)

    with pytest.raises(InvalidSessionError):
        service.authenticate_session(first.session_token)
    assert service.authenticate_session(
        second.session_token
    ).session_id == second.principal.session_id


def test_successful_login_rehashes_older_parameters(service, factory):
    old = PasswordHasher(
        time_cost=2, memory_cost=19456, parallelism=1, hash_len=32, salt_len=16
    ).hash(PASSWORD)
    user_id = _seed_user(factory, old)
    assert password_needs_rehash(old)

    issued = service.login("local-user", PASSWORD)

    with factory() as db:
        user = db.get(UserAccount, user_id)
        assert user.password_hash != old
        assert not password_needs_rehash(user.password_hash)
        assert verify_password(PASSWORD, user.password_hash)
        assert user.auth_version == issued.principal.auth_version == 1


def test_naive_clock_is_not_accepted(factory, user_id):
    service = AuthenticationService(
        factory,
        AuthSettings(_env_file=None),
        clock=lambda: START.replace(tzinfo=None),
    )
    with pytest.raises(RuntimeError, match="aware timestamps"):
        service.login("local-user", PASSWORD)
    assert _session_count(factory) == 0



@pytest.mark.parametrize("operation", ["login", "authenticate", "logout"])
def test_storage_failure_is_sanitized_and_never_authenticates(operation, clock):
    private_marker = "synthetic-private-database-detail"

    def unavailable():
        raise OperationalError("SELECT private", {}, RuntimeError(private_marker))

    service = AuthenticationService(
        unavailable, AuthSettings(_env_file=None), clock=clock
    )
    with pytest.raises(AuthenticationUnavailableError) as captured:
        if operation == "login":
            service.login("local-user", PASSWORD)
        elif operation == "authenticate":
            service.authenticate_session(generate_session_token())
        else:
            service.logout(generate_session_token(), generate_session_token())

    assert private_marker not in str(captured.value)
    assert captured.value.__suppress_context__
