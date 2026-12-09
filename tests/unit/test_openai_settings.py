
import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings

OPENAI_ENV_VARS = (
    "KIP_OPENAI_API_KEY",
    "KIP_OPENAI_MODEL",
    "KIP_OPENAI_TIMEOUT_SECONDS",
    "KIP_OPENAI_MAX_RETRIES",
    "KIP_OPENAI_MAX_OUTPUT_TOKENS",
    "KIP_EVALUATION_MODEL",
    "KIP_EVALUATION_TIMEOUT_SECONDS",
    "KIP_EVALUATION_MAX_RETRIES",
)


@pytest.fixture
def clean_openai_environment(monkeypatch):
    """Remove OpenAI and evaluation environment overrides."""
    for variable in OPENAI_ENV_VARS:
        monkeypatch.delenv(variable, raising=False)


def test_openai_settings_have_expected_defaults(clean_openai_environment):
    config = Settings(_env_file=None)

    assert config.openai_api_key is None
    assert config.openai_model == "gpt-6-luna"
    assert config.openai_timeout_seconds == 30.0
    assert config.openai_max_retries == 2
    assert config.openai_max_output_tokens == 1200


def test_openai_settings_preserve_existing_project_defaults(
    clean_openai_environment,
):
    config = Settings(_env_file=None)

    assert config.embedding_model_name == "BAAI/bge-small-en-v1.5"
    assert config.embedding_dimension == 384
    assert config.reranker_batch_size == 16
    assert config.qdrant_url == "http://localhost:6333"
    assert config.max_upload_size_bytes == 10 * 1024 * 1024


def test_openai_api_key_is_loaded_as_secret(monkeypatch):
    monkeypatch.setenv("KIP_OPENAI_API_KEY", "test-secret-key")

    config = Settings(_env_file=None)

    assert isinstance(config.openai_api_key, SecretStr)
    assert config.openai_api_key.get_secret_value() == "test-secret-key"
    assert "test-secret-key" not in str(config.openai_api_key)


def test_empty_openai_api_key_is_normalized_to_none(monkeypatch):
    monkeypatch.setenv("KIP_OPENAI_API_KEY", "")

    config = Settings(_env_file=None)

    assert config.openai_api_key is None


def test_openai_settings_support_environment_overrides(monkeypatch):
    monkeypatch.setenv("KIP_OPENAI_MODEL", "gpt-6.2-sol")
    monkeypatch.setenv("KIP_OPENAI_TIMEOUT_SECONDS", "45")
    monkeypatch.setenv("KIP_OPENAI_MAX_RETRIES", "4")
    monkeypatch.setenv("KIP_OPENAI_MAX_OUTPUT_TOKENS", "2000")

    config = Settings(_env_file=None)

    assert config.openai_model == "gpt-6.2-sol"
    assert config.openai_timeout_seconds == 45.0
    assert config.openai_max_retries == 4
    assert config.openai_max_output_tokens == 2000


def test_evaluation_settings_have_expected_defaults(clean_openai_environment):
    config = Settings(_env_file=None)

    assert config.evaluation_model is None
    assert config.evaluation_timeout_seconds == 45.0
    assert config.evaluation_max_retries == 2


def test_evaluation_settings_support_environment_overrides(monkeypatch):
    monkeypatch.setenv("KIP_EVALUATION_MODEL", "evaluation-model")
    monkeypatch.setenv("KIP_EVALUATION_TIMEOUT_SECONDS", "60")
    monkeypatch.setenv("KIP_EVALUATION_MAX_RETRIES", "3")

    config = Settings(_env_file=None)

    assert config.evaluation_model == "evaluation-model"
    assert config.evaluation_timeout_seconds == 60.0
    assert config.evaluation_max_retries == 3


def test_evaluation_model_is_normalized(monkeypatch):
    monkeypatch.setenv("KIP_EVALUATION_MODEL", "  evaluation-model  ")

    config = Settings(_env_file=None)

    assert config.evaluation_model == "evaluation-model"


@pytest.mark.parametrize("value", ["", "   "])
def test_empty_evaluation_model_is_normalized_to_none(monkeypatch, value):
    monkeypatch.setenv("KIP_EVALUATION_MODEL", value)

    config = Settings(_env_file=None)

    assert config.evaluation_model is None


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("KIP_OPENAI_TIMEOUT_SECONDS", "0"),
        ("KIP_OPENAI_TIMEOUT_SECONDS", "-1"),
        ("KIP_OPENAI_MAX_RETRIES", "-1"),
        ("KIP_OPENAI_MAX_OUTPUT_TOKENS", "0"),
        ("KIP_OPENAI_MAX_OUTPUT_TOKENS", "-10"),
        ("KIP_EVALUATION_TIMEOUT_SECONDS", "0"),
        ("KIP_EVALUATION_TIMEOUT_SECONDS", "-1"),
        ("KIP_EVALUATION_MAX_RETRIES", "-1"),
    ],
)
def test_openai_and_evaluation_settings_reject_invalid_numeric_values(
    monkeypatch,
    field,
    value,
):
    monkeypatch.setenv(field, value)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_openai_settings_reject_empty_model_name(monkeypatch):
    monkeypatch.setenv("KIP_OPENAI_MODEL", "   ")

    with pytest.raises(ValidationError):
        Settings(_env_file=None)
