from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, ConfigDict

from app.core.config import Settings
from app.generation.usage import GenerationUsage


class GenerationCostEstimate(BaseModel):
    """Internal estimate of the provider-reported generation cost."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    estimated_cost_usd: str | None = None
    pricing_model: str | None = None
    pricing_profile: str | None = None
    status: str


def _decimal_rate(value: Decimal | None) -> Decimal | None:
    """Return a finite non-negative Decimal pricing rate."""
    if value is None:
        return None

    try:
        rate = Decimal(value)
    except (InvalidOperation, TypeError, ValueError):
        return None

    if not rate.is_finite() or rate < 0:
        return None

    return rate


def estimate_generation_cost(
    usage: GenerationUsage | None,
    settings: Settings,
) -> GenerationCostEstimate:
    """Estimate generation cost using explicitly configured pricing."""

    pricing_model = settings.openai_pricing_model
    pricing_profile = settings.openai_pricing_profile

    if usage is None:
        return GenerationCostEstimate(
            pricing_model=pricing_model,
            pricing_profile=pricing_profile,
            status="usage_unavailable",
        )

    if pricing_model is None or pricing_profile is None:
        return GenerationCostEstimate(status="pricing_not_configured")

    if usage.model != pricing_model:
        return GenerationCostEstimate(
            pricing_model=pricing_model,
            pricing_profile=pricing_profile,
            status="model_mismatch",
        )

    if usage.service_tier is None:
        return GenerationCostEstimate(
            pricing_model=pricing_model,
            pricing_profile=pricing_profile,
            status="service_tier_unavailable",
        )

    if usage.service_tier != pricing_profile:
        return GenerationCostEstimate(
            pricing_model=pricing_model,
            pricing_profile=pricing_profile,
            status="profile_mismatch",
        )

    if usage.cache_write_tokens > 0 and (
        usage.cache_write_30m_tokens is None or usage.cache_write_12h_tokens is None
    ):
        return GenerationCostEstimate(
            pricing_model=pricing_model,
            pricing_profile=pricing_profile,
            status="cache_write_breakdown_unavailable",
        )

    cache_write_30m = usage.cache_write_30m_tokens or 0
    cache_write_12h = usage.cache_write_12h_tokens or 0

    ordinary_input_tokens = (
        usage.input_tokens - usage.cached_input_tokens - usage.cache_write_tokens
    )

    categories = (
        (
            ordinary_input_tokens,
            _decimal_rate(settings.openai_input_price_per_million),
        ),
        (
            usage.cached_input_tokens,
            _decimal_rate(settings.openai_cached_input_price_per_million),
        ),
        (
            usage.output_tokens,
            _decimal_rate(settings.openai_output_price_per_million),
        ),
        (
            cache_write_30m,
            _decimal_rate(settings.openai_cache_write_30m_price_per_million),
        ),
        (
            cache_write_12h,
            _decimal_rate(settings.openai_cache_write_12h_price_per_million),
        ),
    )

    if any(tokens > 0 and rate is None for tokens, rate in categories):
        return GenerationCostEstimate(
            pricing_model=pricing_model,
            pricing_profile=pricing_profile,
            status="required_price_missing",
        )

    cost = sum(
        (
            Decimal(tokens) * rate / Decimal("1000000")
            for tokens, rate in categories
            if rate is not None
        ),
        start=Decimal("0"),
    )

    return GenerationCostEstimate(
        estimated_cost_usd=format(cost.quantize(Decimal("0.000000")), "f"),
        pricing_model=pricing_model,
        pricing_profile=pricing_profile,
        status="estimated",
    )
