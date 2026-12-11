from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.generation.usage import (
    GenerationUsage,
    extract_generation_usage,
)


def make_usage(**overrides):
    values = {
        "model": "gpt-6-luna",
        "service_tier": "default",
        "input_tokens": 100,
        "output_tokens": 40,
        "total_tokens": 140,
        "cached_input_tokens": 20,
        "cache_write_tokens": 10,
        "cache_write_30m_tokens": 6,
        "cache_write_12h_tokens": 4,
        "reasoning_tokens": 15,
    }
    values.update(overrides)
    return GenerationUsage(**values)


def test_valid_usage_is_parsed():
    usage = make_usage()

    assert usage.model == "gpt-6-luna"
    assert usage.input_tokens == 100
    assert usage.output_tokens == 40
    assert usage.total_tokens == 140
    assert usage.cached_input_tokens == 20
    assert usage.cache_write_tokens == 10
    assert usage.cache_write_30m_tokens == 6
    assert usage.cache_write_12h_tokens == 4
    assert usage.reasoning_tokens == 15


def test_optional_cache_write_breakdown_can_be_missing():
    usage = make_usage(
        cache_write_30m_tokens=None,
        cache_write_12h_tokens=None,
    )

    assert usage.cache_write_tokens == 10
    assert usage.cache_write_30m_tokens is None
    assert usage.cache_write_12h_tokens is None


def test_missing_cache_write_breakdown_defaults_to_none():
    usage = GenerationUsage(
        model="gpt-6-luna",
        input_tokens=100,
        output_tokens=40,
        total_tokens=140,
    )

    assert usage.cached_input_tokens == 0
    assert usage.cache_write_tokens == 0
    assert usage.cache_write_30m_tokens is None
    assert usage.cache_write_12h_tokens is None
    assert usage.reasoning_tokens == 0


@pytest.mark.parametrize(
    "overrides",
    [
        {"total_tokens": 139},
        {"cached_input_tokens": 91},
        {"reasoning_tokens": 41},
        {"cache_write_30m_tokens": 7},
        {"input_tokens": -1},
        {"output_tokens": -1},
        {"total_tokens": -1},
        {"cached_input_tokens": -1},
        {"cache_write_tokens": -1},
        {"reasoning_tokens": -1},
    ],
)
def test_inconsistent_or_negative_usage_is_rejected(overrides):
    with pytest.raises(ValidationError):
        make_usage(**overrides)


def test_blank_model_is_rejected():
    with pytest.raises(ValidationError):
        make_usage(model="")


def test_usage_is_immutable():
    usage = make_usage()

    with pytest.raises(ValidationError):
        usage.input_tokens = 200


def make_provider_response(
    *,
    usage=None,
    model="gpt-6-luna-2026-12-01",
    service_tier="default",
):
    return SimpleNamespace(
        model=model,
        service_tier=service_tier,
        usage=usage,
    )


def make_provider_usage(
    *,
    input_tokens=100,
    output_tokens=40,
    total_tokens=140,
    cached_tokens=20,
    cache_write_tokens=10,
    ttl_30m_tokens=6,
    ttl_12h_tokens=4,
    reasoning_tokens=15,
):
    input_details = SimpleNamespace(
        cached_tokens=cached_tokens,
        cache_write_tokens=cache_write_tokens,
        cache_write_tokens_details=SimpleNamespace(
            ttl_30m_tokens=ttl_30m_tokens,
            ttl_12h_tokens=ttl_12h_tokens,
        ),
    )
    output_details = SimpleNamespace(
        reasoning_tokens=reasoning_tokens,
    )

    return SimpleNamespace(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens,
        input_tokens_details=input_details,
        output_tokens_details=output_details,
    )


def test_extracts_all_provider_usage_fields():
    response = make_provider_response(usage=make_provider_usage())

    usage = extract_generation_usage(
        response,
        configured_model="configured-model",
    )

    assert usage is not None
    assert usage.model == "gpt-6-luna-2026-12-01"
    assert usage.service_tier == "default"
    assert usage.input_tokens == 100
    assert usage.output_tokens == 40
    assert usage.total_tokens == 140
    assert usage.cached_input_tokens == 20
    assert usage.cache_write_tokens == 10
    assert usage.cache_write_30m_tokens == 6
    assert usage.cache_write_12h_tokens == 4
    assert usage.reasoning_tokens == 15


def test_returns_none_when_provider_usage_is_absent():
    response = make_provider_response(usage=None)

    assert (
        extract_generation_usage(
            response,
            configured_model="configured-model",
        )
        is None
    )


def test_preserves_missing_cache_write_breakdown():
    provider_usage = make_provider_usage()
    provider_usage.input_tokens_details.cache_write_tokens_details = None
    response = make_provider_response(usage=provider_usage)

    usage = extract_generation_usage(
        response,
        configured_model="configured-model",
    )

    assert usage is not None
    assert usage.cache_write_tokens == 10
    assert usage.cache_write_30m_tokens is None
    assert usage.cache_write_12h_tokens is None


def test_uses_configured_model_when_response_model_is_missing():
    response = make_provider_response(
        usage=make_provider_usage(),
        model=None,
    )

    usage = extract_generation_usage(
        response,
        configured_model="configured-model",
    )

    assert usage is not None
    assert usage.model == "configured-model"


def test_returns_none_for_inconsistent_provider_usage():
    response = make_provider_response(
        usage=make_provider_usage(total_tokens=999),
    )

    assert (
        extract_generation_usage(
            response,
            configured_model="configured-model",
        )
        is None
    )


def test_tolerates_missing_nested_usage_details():
    provider_usage = SimpleNamespace(
        input_tokens=100,
        output_tokens=40,
        total_tokens=140,
        input_tokens_details=None,
        output_tokens_details=None,
    )
    response = make_provider_response(usage=provider_usage)

    usage = extract_generation_usage(
        response,
        configured_model="configured-model",
    )

    assert usage is not None
    assert usage.cached_input_tokens == 0
    assert usage.cache_write_tokens == 0
    assert usage.cache_write_30m_tokens is None
    assert usage.cache_write_12h_tokens is None
    assert usage.reasoning_tokens == 0
