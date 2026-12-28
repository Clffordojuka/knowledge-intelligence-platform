
import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_health_check_timeout_settings_have_expected_defaults(monkeypatch):
    monkeypatch.delenv("KIP_POSTGRES_CONNECT_TIMEOUT_SECONDS", raising=False)
    monkeypatch.delenv("KIP_POSTGRES_HEALTH_CHECK_TIMEOUT_MS", raising=False)
    monkeypatch.delenv("KIP_QDRANT_TIMEOUT_SECONDS", raising=False)

    config = Settings(_env_file=None)

    assert config.postgres_connect_timeout_seconds == 5
    assert config.postgres_health_check_timeout_ms == 2000
    assert config.qdrant_timeout_seconds == 5


def test_health_check_timeout_settings_support_environment_overrides(
    monkeypatch,
):
    monkeypatch.setenv("KIP_POSTGRES_CONNECT_TIMEOUT_SECONDS", "8")
    monkeypatch.setenv("KIP_POSTGRES_HEALTH_CHECK_TIMEOUT_MS", "3000")
    monkeypatch.setenv("KIP_QDRANT_TIMEOUT_SECONDS", "10")

    config = Settings(_env_file=None)

    assert config.postgres_connect_timeout_seconds == 8
    assert config.postgres_health_check_timeout_ms == 3000
    assert config.qdrant_timeout_seconds == 10


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("postgres_connect_timeout_seconds", 0),
        ("postgres_connect_timeout_seconds", -1),
        ("postgres_health_check_timeout_ms", 0),
        ("postgres_health_check_timeout_ms", -1),
        ("qdrant_timeout_seconds", 0),
        ("qdrant_timeout_seconds", -1),
    ],
)
def test_health_check_timeout_settings_reject_invalid_values(field, value):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **{field: value})
