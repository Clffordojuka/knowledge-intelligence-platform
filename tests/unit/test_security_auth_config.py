"""Tests for locally configured session lifetimes and username handling."""

import pytest
from pydantic import ValidationError

from app.security.config import AuthSettings
from app.security.identity import normalize_username


@pytest.fixture(autouse=True)
def clean_auth_settings(monkeypatch):
    monkeypatch.delenv("KIP_AUTH_SESSION_IDLE_SECONDS", raising=False)
    monkeypatch.delenv("KIP_AUTH_SESSION_ABSOLUTE_SECONDS", raising=False)


def test_defaults():
    config = AuthSettings(_env_file=None)
    assert config.session_idle_seconds == 900
    assert config.session_absolute_seconds == 28800


def test_environment_configuration(monkeypatch):
    monkeypatch.setenv("KIP_AUTH_SESSION_IDLE_SECONDS", "300")
    monkeypatch.setenv("KIP_AUTH_SESSION_ABSOLUTE_SECONDS", "1800")
    config = AuthSettings(_env_file=None)
    assert config.session_idle_seconds == 300
    assert config.session_absolute_seconds == 1800


@pytest.mark.parametrize(
    "overrides",
    [
        {"session_idle_seconds": 0},
        {"session_idle_seconds": 3601},
        {"session_absolute_seconds": 59},
        {"session_absolute_seconds": 86401},
        {"session_idle_seconds": 900, "session_absolute_seconds": 600},
        {"session_absolute_seconds": "invalid"},
    ],
)
def test_invalid_timeout_configuration(overrides):
    with pytest.raises(ValidationError):
        AuthSettings(_env_file=None, **overrides)


def test_canonical_username():
    assert normalize_username("Local.User-1") == "local.user-1"


@pytest.mark.parametrize(
    "value",
    [None, "", "a" * 65, "ab", " user", "user ", "älice", "alice@example.org", "-abc"],
)
def test_invalid_username(value):
    with pytest.raises(ValueError, match="Invalid username"):
        normalize_username(value)
