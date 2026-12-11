from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator


class GenerationUsage(BaseModel):
    """Provider-reported token usage for a single generation call."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    model: str = Field(min_length=1)
    service_tier: str | None = None

    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)

    cached_input_tokens: int = Field(default=0, ge=0)
    cache_write_tokens: int = Field(default=0, ge=0)
    cache_write_30m_tokens: int | None = Field(default=None, ge=0)
    cache_write_12h_tokens: int | None = Field(default=None, ge=0)
    reasoning_tokens: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def validate_token_consistency(self) -> "GenerationUsage":
        if self.total_tokens != self.input_tokens + self.output_tokens:
            raise ValueError("total_tokens must equal input_tokens + output_tokens")

        if self.cached_input_tokens + self.cache_write_tokens > self.input_tokens:
            raise ValueError("cached and cache-write tokens cannot exceed input_tokens")

        if self.reasoning_tokens > self.output_tokens:
            raise ValueError("reasoning_tokens cannot exceed output_tokens")

        breakdown = (
            self.cache_write_30m_tokens,
            self.cache_write_12h_tokens,
        )
        if all(value is not None for value in breakdown):
            if sum(value for value in breakdown if value is not None) != (
                self.cache_write_tokens
            ):
                raise ValueError(
                    "cache-write retention breakdown must equal cache_write_tokens"
                )

        return self


def extract_generation_usage(
    response: Any,
    *,
    configured_model: str,
) -> GenerationUsage | None:
    """Extract valid Responses API usage without failing generation."""

    raw_usage = getattr(response, "usage", None)
    if raw_usage is None:
        return None

    input_tokens = getattr(raw_usage, "input_tokens", None)
    output_tokens = getattr(raw_usage, "output_tokens", None)
    total_tokens = getattr(raw_usage, "total_tokens", None)

    if any(value is None for value in (input_tokens, output_tokens, total_tokens)):
        return None

    input_details = getattr(raw_usage, "input_tokens_details", None)
    output_details = getattr(raw_usage, "output_tokens_details", None)

    cache_write_details = getattr(
        input_details,
        "cache_write_tokens_details",
        None,
    )

    raw_model = getattr(response, "model", None)
    model = raw_model.strip() if isinstance(raw_model, str) else ""
    if not model:
        model = configured_model

    service_tier = getattr(response, "service_tier", None)
    if not isinstance(service_tier, str):
        service_tier = None

    try:
        return GenerationUsage(
            model=model,
            service_tier=service_tier,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            cached_input_tokens=getattr(input_details, "cached_tokens", 0),
            cache_write_tokens=getattr(input_details, "cache_write_tokens", 0),
            cache_write_30m_tokens=getattr(
                cache_write_details,
                "ttl_30m_tokens",
                None,
            ),
            cache_write_12h_tokens=getattr(
                cache_write_details,
                "ttl_12h_tokens",
                None,
            ),
            reasoning_tokens=getattr(output_details, "reasoning_tokens", 0),
        )
    except (ValidationError, TypeError, ValueError):
        return None
