
from fastapi import Request

from app.core.config import Settings, settings
from app.generation.base import GenerationProviderNotConfiguredError
from app.generation.providers.openai import OpenAIProvider
from app.generation.schemas import GenerationOutput, GenerationRequest
from app.generation.service import GenerationService


class UnconfiguredGenerationProvider:
    """Placeholder used when no LLM provider has been configured."""

    async def generate(
        self,
        request: GenerationRequest,
    ) -> GenerationOutput:
        raise GenerationProviderNotConfiguredError(
            "No generation provider has been configured."
        )


def create_generation_provider(
    config: Settings = settings,
) -> OpenAIProvider | UnconfiguredGenerationProvider:
    """Build the configured provider without exposing its API key."""

    if config.openai_api_key is None:
        return UnconfiguredGenerationProvider()

    return OpenAIProvider(
        api_key=config.openai_api_key.get_secret_value(),
        model=config.openai_model,
        timeout=config.openai_timeout_seconds,
        max_retries=config.openai_max_retries,
        max_output_tokens=config.openai_max_output_tokens,
    )


def create_generation_service(
    config: Settings = settings,
) -> tuple[GenerationService, OpenAIProvider | UnconfiguredGenerationProvider]:
    """Create the service and retain its provider for cleanup."""

    provider = create_generation_provider(config)

    return GenerationService(provider), provider


async def close_generation_provider(
    provider: OpenAIProvider | UnconfiguredGenerationProvider,
) -> None:
    """Close the provider's HTTP client when it supports cleanup."""

    close_method = getattr(provider, "close", None)

    if callable(close_method):
        await close_method()


def get_generation_service(request: Request) -> GenerationService:
    """Return the application-scoped generation service."""

    generation_service = getattr(
        request.app.state,
        "generation_service",
        None,
    )

    if not isinstance(generation_service, GenerationService):
        raise RuntimeError(
            "The generation service has not been initialized."
        )

    return generation_service
