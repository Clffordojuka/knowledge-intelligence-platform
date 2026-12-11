from decimal import Decimal

import pytest

from app.core.config import Settings
from app.generation.pricing import estimate_generation_cost
from app.generation.usage import GenerationUsage


def make_settings(**overrides):
    values = {
        "openai_pricing_model": "gpt-6-luna",
        "openai_pricing_profile": "default",
        "openai_input_price_per_million": Decimal("1"),
        "openai_cached_input_price_per_million": Decimal("0.1"),
        "openai_output_price_per_million": Decimal("2"),
        "openai_cache_write_30m_price_per_million": Decimal("1.5"),
        "openai_cache_write_12h_price_per_million": Decimal("3"),
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def make_usage(**overrides):
    values = {
        "model": "gpt-6-luna",
        "service_tier": "default",
        "input_tokens": 1000,
        "output_tokens": 200,
        "total_tokens": 1200,
        "cached_input_tokens": 100,
        "cache_write_tokens": 300,
        "cache_write_30m_tokens": 200,
        "cache_write_12h_tokens": 100,
        "reasoning_tokens": 50,
    }
    values.update(overrides)
    return GenerationUsage(**values)


def test_estimates_cost_using_all_token_categories():
    result = estimate_generation_cost(make_usage(), make_settings())

    assert result.status == "estimated"
    assert result.estimated_cost_usd == "0.001610"
    assert result.pricing_model == "gpt-6-luna"
    assert result.pricing_profile == "default"


def test_output_cost_includes_reasoning_tokens_without_double_counting():
    usage = make_usage(output_tokens=200, total_tokens=1200, reasoning_tokens=50)

    result = estimate_generation_cost(usage, make_settings())

    assert result.status == "estimated"
    assert result.estimated_cost_usd == "0.001610"


def test_missing_usage_returns_usage_unavailable():
    result = estimate_generation_cost(None, make_settings())

    assert result.status == "usage_unavailable"
    assert result.estimated_cost_usd is None


def test_missing_pricing_configuration_returns_not_configured():
    result = estimate_generation_cost(
        make_usage(),
        Settings(_env_file=None),
    )

    assert result.status == "pricing_not_configured"
    assert result.estimated_cost_usd is None


def test_model_mismatch_prevents_estimation():
    result = estimate_generation_cost(
        make_usage(model="another-model"),
        make_settings(),
    )

    assert result.status == "model_mismatch"
    assert result.estimated_cost_usd is None


def test_missing_service_tier_prevents_estimation():
    result = estimate_generation_cost(
        make_usage(service_tier=None),
        make_settings(),
    )

    assert result.status == "service_tier_unavailable"
    assert result.estimated_cost_usd is None


def test_service_tier_mismatch_prevents_estimation():
    result = estimate_generation_cost(
        make_usage(service_tier="flex"),
        make_settings(),
    )

    assert result.status == "profile_mismatch"
    assert result.estimated_cost_usd is None


def test_auto_service_tier_does_not_match_default_profile():
    result = estimate_generation_cost(
        make_usage(service_tier="auto"),
        make_settings(),
    )

    assert result.status == "profile_mismatch"
    assert result.estimated_cost_usd is None


def test_missing_cache_write_breakdown_prevents_estimation():
    usage = make_usage(
        cache_write_30m_tokens=None,
        cache_write_12h_tokens=None,
    )

    result = estimate_generation_cost(usage, make_settings())

    assert result.status == "cache_write_breakdown_unavailable"
    assert result.estimated_cost_usd is None


@pytest.mark.parametrize(
    ("field", "tokens"),
    [
        ("openai_input_price_per_million", 600),
        ("openai_cached_input_price_per_million", 100),
        ("openai_output_price_per_million", 200),
        ("openai_cache_write_30m_price_per_million", 200),
        ("openai_cache_write_12h_price_per_million", 100),
    ],
)
def test_missing_required_price_prevents_estimation(field, tokens):
    result = estimate_generation_cost(
        make_usage(),
        make_settings(**{field: None}),
    )

    assert tokens > 0
    assert result.status == "required_price_missing"
    assert result.estimated_cost_usd is None


def test_missing_price_for_unused_category_does_not_prevent_estimation():
    usage = make_usage(
        input_tokens=100,
        output_tokens=0,
        total_tokens=100,
        cached_input_tokens=0,
        cache_write_tokens=0,
        cache_write_30m_tokens=0,
        cache_write_12h_tokens=0,
        reasoning_tokens=0,
    )
    settings = make_settings(
        openai_output_price_per_million=None,
        openai_cached_input_price_per_million=None,
        openai_cache_write_30m_price_per_million=None,
        openai_cache_write_12h_price_per_million=None,
    )

    result = estimate_generation_cost(usage, settings)

    assert result.status == "estimated"
    assert result.estimated_cost_usd == "0.000100"


def test_zero_token_usage_can_have_zero_cost_without_rates():
    usage = make_usage(
        input_tokens=0,
        output_tokens=0,
        total_tokens=0,
        cached_input_tokens=0,
        cache_write_tokens=0,
        cache_write_30m_tokens=0,
        cache_write_12h_tokens=0,
        reasoning_tokens=0,
    )
    settings = make_settings(
        openai_input_price_per_million=None,
        openai_cached_input_price_per_million=None,
        openai_output_price_per_million=None,
        openai_cache_write_30m_price_per_million=None,
        openai_cache_write_12h_price_per_million=None,
    )

    result = estimate_generation_cost(usage, settings)

    assert result.status == "estimated"
    assert result.estimated_cost_usd == "0.000000"


def test_cost_calculation_uses_decimal_arithmetic():
    usage = make_usage(
        input_tokens=1,
        output_tokens=1,
        total_tokens=2,
        cached_input_tokens=0,
        cache_write_tokens=0,
        cache_write_30m_tokens=0,
        cache_write_12h_tokens=0,
        reasoning_tokens=0,
    )
    settings = make_settings(
        openai_input_price_per_million=Decimal("0.1"),
        openai_output_price_per_million=Decimal("0.2"),
    )

    result = estimate_generation_cost(usage, settings)

    assert result.status == "estimated"
    assert result.estimated_cost_usd == "0.000000"
