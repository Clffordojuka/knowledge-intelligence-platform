
from app.generation.base import GenerationProviderNotConfiguredError
from app.generation.schemas import GenerationOutput, GenerationRequest
from app.generation.service import GenerationService


class UnconfiguredGenerationProvider:
    """Placeholder until a real LLM provider is configured."""

    async def generate(
        self,
        request: GenerationRequest,
    ) -> GenerationOutput:
        raise GenerationProviderNotConfiguredError(
            "No generation provider has been configured."
        )


def get_generation_service() -> GenerationService:
    """Return the configured generation service."""

    return GenerationService(UnconfiguredGenerationProvider())
