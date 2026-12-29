"""Local provisioning policy, database boundaries and operator command tests."""

from dataclasses import asdict
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.database.models import AuthSession, UserAccount
from app.security.password_policy import (
    PasswordPolicyError,
    load_password_blocklist,
    validate_provisioning_password,
)
from app.security.provisioning import (
    BootstrapClosedError,
    BootstrapStatus,
    BootstrapUnavailableError,
    ProvisionedAdministrator,
    bootstrap_first_administrator,
    get_bootstrap_status,
)
from scripts import bootstrap_administrator as cli

SYNTHETIC_PASSWORD = "synthetic river archive test phrase"


@pytest.mark.parametrize(
    "password",
    [
        "too short",
        "PasswordPassword",
        "123456789012345",
        "a" * 30,
        "CORRECT HORSE BATTERY STAPLE",
        "bootstrap-userbootstrap-user",
        "bootstrap-user123456789",
        "Knowledge Intelligence Platform",
    ],
)
def test_password_policy_rejects_weak_or_contextual_values(password):
    with pytest.raises(PasswordPolicyError):
        validate_provisioning_password("Bootstrap-User", password)


def test_password_policy_preserves_spaces_and_normalizes_unicode():
    assert validate_provisioning_password(
        "bootstrap-user", "  Synthetic cafe\u0301 archive phrase  "
    ) == "  Synthetic café archive phrase  "


def test_offline_blocklist_preserves_spaces_and_compares_whole_password(tmp_path):
    path = tmp_path / "passwords.txt"
    path.write_bytes(
        "Synthetic Café archive phrase\r\n  spaced test phrase  \n".encode("utf-8")
    )
    blocked = load_password_blocklist(path)
    with pytest.raises(PasswordPolicyError):
        validate_provisioning_password(
            "reader", "synthetic cafe\u0301 archive phrase", blocked_passwords=blocked
        )
    with pytest.raises(PasswordPolicyError):
        validate_provisioning_password(
            "reader", "  spaced test phrase  ", blocked_passwords=blocked
        )
    assert validate_provisioning_password(
        "reader", "spaced test phrase", blocked_passwords=blocked
    ) == "spaced test phrase"


@pytest.mark.parametrize("content", [b"", b"\n\r\n", b"\xff\xfe"])
def test_invalid_blocklist_fails_closed(tmp_path, content):
    path = tmp_path / "passwords.txt"
    path.write_bytes(content)
    with pytest.raises(PasswordPolicyError):
        load_password_blocklist(path)


def test_nonexistent_blocklist_fails_closed(tmp_path):
    with pytest.raises(PasswordPolicyError):
        load_password_blocklist(tmp_path / "not-found.txt")


def test_oversized_blocklist_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setattr("app.security.password_policy._MAX_BLOCKLIST_BYTES", 8)
    path = tmp_path / "passwords.txt"
    path.write_bytes(b"123456789")
    with pytest.raises(PasswordPolicyError, match="size"):
        load_password_blocklist(path)


@pytest.fixture
def sqlite_factory():
    engine = create_engine("sqlite://")
    UserAccount.__table__.create(engine)
    AuthSession.__table__.create(engine)
    try:
        yield sessionmaker(bind=engine)
    finally:
        engine.dispose()


def test_advisory_status_empty(sqlite_factory):
    assert get_bootstrap_status(sqlite_factory) == BootstrapStatus(0, 0)
    assert get_bootstrap_status(sqlite_factory).is_open


def test_postgresql_only_write_path(sqlite_factory):
    with pytest.raises(BootstrapUnavailableError, match="PostgreSQL"):
        bootstrap_first_administrator(
            sqlite_factory, "bootstrap-user", SYNTHETIC_PASSWORD
        )
    with sqlite_factory() as db:
        assert db.scalar(select(func.count()).select_from(UserAccount)) == 0
        assert db.scalar(select(func.count()).select_from(AuthSession)) == 0


def test_operator_status_does_not_prompt_or_write(sqlite_factory, monkeypatch, capsys):
    def forbidden(*args, **kwargs):
        pytest.fail("Read-only status must not prompt or provision.")

    monkeypatch.setattr("builtins.input", forbidden)
    monkeypatch.setattr(cli, "_read_password", forbidden)
    monkeypatch.setattr(cli, "bootstrap_first_administrator", forbidden)
    assert cli.run_operator(sqlite_factory) == 0
    assert "Initial provisioning: open" in capsys.readouterr().out


def test_operator_refuses_noninteractive_apply(sqlite_factory, monkeypatch):
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: False)
    with pytest.raises(BootstrapUnavailableError, match="interactive"):
        cli.run_operator(sqlite_factory, apply=True)


def _mock_terminal(monkeypatch, passwords):
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(cli.sys.stdout, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: "Bootstrap-User")
    values = iter(passwords)
    monkeypatch.setattr(cli, "_read_password", lambda prompt: next(values))


def test_operator_refuses_password_confirmation_mismatch(
    sqlite_factory, monkeypatch, capsys
):
    _mock_terminal(monkeypatch, [SYNTHETIC_PASSWORD, "different test secret"])

    def forbidden(*args, **kwargs):
        pytest.fail("Mismatched passwords must not provision an identity.")

    monkeypatch.setattr(cli, "bootstrap_first_administrator", forbidden)
    with pytest.raises(PasswordPolicyError, match="do not match"):
        cli.run_operator(sqlite_factory, apply=True)
    assert SYNTHETIC_PASSWORD not in capsys.readouterr().out
    assert get_bootstrap_status(sqlite_factory).is_open


def test_operator_explicit_apply_passes_secrets_only_to_service(
    sqlite_factory, monkeypatch, capsys
):
    _mock_terminal(monkeypatch, [SYNTHETIC_PASSWORD] * 2)
    expected = ProvisionedAdministrator(uuid4(), "bootstrap-user")

    def provision(factory, username, password, *, blocked_passwords):
        assert factory is sqlite_factory
        assert username == expected.username
        assert password == SYNTHETIC_PASSWORD
        assert blocked_passwords == frozenset()
        return expected

    monkeypatch.setattr(cli, "bootstrap_first_administrator", provision)
    assert cli.run_operator(sqlite_factory, apply=True) == 0
    output = capsys.readouterr().out
    assert str(expected.user_id) in output
    assert SYNTHETIC_PASSWORD not in output
    assert set(asdict(expected)) == {"user_id", "username"}


def test_operator_refuses_closed_bootstrap_before_prompting(monkeypatch):
    monkeypatch.setattr(cli, "get_bootstrap_status", lambda _: BootstrapStatus(1, 0))

    def forbidden(*args, **kwargs):
        pytest.fail("Closed provisioning must not prompt.")

    monkeypatch.setattr("builtins.input", forbidden)
    with pytest.raises(BootstrapClosedError):
        cli.run_operator(lambda: None, apply=True)


def test_secure_password_reader_refuses_echo_fallback(monkeypatch):
    import warnings

    def insecure(prompt):
        warnings.warn("Echo unavailable", cli.getpass.GetPassWarning)
        pytest.fail("Echo fallback must stop before reading input.")

    monkeypatch.setattr(cli.getpass, "getpass", insecure)
    with pytest.raises(cli.getpass.GetPassWarning):
        cli._read_password("Password: ")


@pytest.mark.parametrize(
    "changed",
    [
        {"environment": "production"},
        {"postgres_host": "192.0.2.2"},
        {"postgres_port": 5433},
        {"postgres_db": "another_database"},
    ],
)
def test_local_target_rejects_unexpected_configuration(changed):
    values = {
        "environment": "development",
        "postgres_host": "127.0.0.1",
        "postgres_port": 5432,
        "postgres_db": "knowledge_db",
    }
    values.update(changed)
    with pytest.raises(BootstrapUnavailableError):
        cli._check_local_target(SimpleNamespace(**values))


def test_local_target_accepts_expected_development_configuration():
    cli._check_local_target(
        SimpleNamespace(
            environment="development",
            postgres_host="127.0.0.1",
            postgres_port=5432,
            postgres_db="knowledge_db",
        )
    )
