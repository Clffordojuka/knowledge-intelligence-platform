import os
from decimal import Decimal

import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings

OPENAI_ENV_VARS = (
    "KIP_OPENAI_API_KEY",
    "KIP_OPENAI_MODEL",
    "KIP_OPENAI_TIMEOUT_SECONDS",
    "KIP_OPENAI_MAX_RETRIES",
    "KIP_OPENAI_MAX_OUTPUT_TOKENS",
    "KIP_OPENAI_PRICING_MODEL",
    "KIP_OPENAI_PRICING_PROFILE",
    "KIP_OPENAI_INPUT_PRICE_PER_MILLION",
    "KIP_OPENAI_CACHED_INPUT_PRICE_PER_MILLION",
    "KIP_OPENAI_OUTPUT_PRICE_PER_MILLION",
    "KIP_OPENAI_CACHE_WRITE_30M_PRICE_PER_MILLION",
    "KIP_OPENAI_CACHE_WRITE_12H_PRICE_PER_MILLION",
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
    monkeypatch,
):
    for name in tuple(os.environ):
        if name.upper().startswith("KIP_"):
            monkeypatch.delenv(name, raising=False)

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


def test_openai_pricing_is_unconfigured_by_default(clean_openai_environment):
    config = Settings(_env_file=None)

    assert config.openai_pricing_model is None
    assert config.openai_pricing_profile is None
    assert config.openai_input_price_per_million is None
    assert config.openai_cached_input_price_per_million is None
    assert config.openai_output_price_per_million is None
    assert config.openai_cache_write_30m_price_per_million is None
    assert config.openai_cache_write_12h_price_per_million is None


def test_openai_pricing_supports_environment_overrides(monkeypatch):
    monkeypatch.setenv("KIP_OPENAI_PRICING_MODEL", "gpt-6-luna")
    monkeypatch.setenv("KIP_OPENAI_PRICING_PROFILE", "default")
    monkeypatch.setenv("KIP_OPENAI_INPUT_PRICE_PER_MILLION", "0.05")
    monkeypatch.setenv("KIP_OPENAI_CACHED_INPUT_PRICE_PER_MILLION", "0.005")
    monkeypatch.setenv("KIP_OPENAI_OUTPUT_PRICE_PER_MILLION", "0.25")
    monkeypatch.setenv("KIP_OPENAI_CACHE_WRITE_30M_PRICE_PER_MILLION", "0.0625")
    monkeypatch.setenv("KIP_OPENAI_CACHE_WRITE_12H_PRICE_PER_MILLION", "0.125")

    config = Settings(_env_file=None)

    assert config.openai_pricing_model == "gpt-6-luna"
    assert config.openai_pricing_profile == "default"
    assert config.openai_input_price_per_million == Decimal("0.05")
    assert config.openai_cached_input_price_per_million == Decimal("0.005")
    assert config.openai_output_price_per_million == Decimal("0.25")
    assert config.openai_cache_write_30m_price_per_million == Decimal("0.0625")
    assert config.openai_cache_write_12h_price_per_million == Decimal("0.125")


def test_openai_pricing_identifiers_are_normalized(monkeypatch):
    monkeypatch.setenv("KIP_OPENAI_PRICING_MODEL", "  gpt-6-luna  ")
    monkeypatch.setenv("KIP_OPENAI_PRICING_PROFILE", "  default  ")
    monkeypatch.setenv("KIP_OPENAI_INPUT_PRICE_PER_MILLION", "0.05")

    config = Settings(_env_file=None)

    assert config.openai_pricing_model == "gpt-6-luna"
    assert config.openai_pricing_profile == "default"


@pytest.mark.parametrize(
    ("model", "profile"),
    [
        ("gpt-6-luna", None),
        (None, "default"),
    ],
)
def test_openai_pricing_requires_model_and_profile_together(model, profile):
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            openai_pricing_model=model,
            openai_pricing_profile=profile,
        )


def test_openai_pricing_rates_require_model_and_profile():
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            openai_input_price_per_million=Decimal("0.05"),
        )


@pytest.mark.parametrize(
    "field",
    [
        "openai_input_price_per_million",
        "openai_cached_input_price_per_million",
        "openai_output_price_per_million",
        "openai_cache_write_30m_price_per_million",
        "openai_cache_write_12h_price_per_million",
    ],
)
def test_openai_pricing_rejects_negative_rates(field):
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            openai_pricing_model="gpt-6-luna",
            openai_pricing_profile="default",
            **{field: Decimal("-0.01")},
        )


def test_openai_pricing_accepts_zero_rates():
    config = Settings(
        _env_file=None,
        openai_pricing_model="gpt-6-luna",
        openai_pricing_profile="default",
        openai_input_price_per_million=Decimal("0"),
    )

    assert config.openai_input_price_per_million == Decimal("0")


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
