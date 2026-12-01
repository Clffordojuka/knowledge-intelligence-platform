
from app.generation.base import GenerationProvider
from app.generation.schemas import GenerationOutput, GenerationRequest


class GenerationServiceError(RuntimeError):
    """Raised when the generation service cannot produce a valid output."""


class GenerationService:
    """Provider-independent application service for LLM generation."""

    def __init__(self, provider: GenerationProvider) -> None:
        generate_method = getattr(provider, "generate", None)

        if not callable(generate_method):
            raise ValueError(
                "provider must implement an asynchronous generate method."
            )

        self._provider = provider

    async def generate(
        self,
        request: GenerationRequest,
    ) -> GenerationOutput:
        """Generate and validate an answer through the configured provider."""

        if not isinstance(request, GenerationRequest):
            raise ValueError(
                "request must be a GenerationRequest instance."
            )

        try:
            output = await self._provider.generate(request)
        except Exception as exc:
            raise GenerationServiceError(
                "The configured generation provider failed."
            ) from exc

        if not isinstance(output, GenerationOutput):
            raise GenerationServiceError(
                "The generation provider returned an invalid output type."
            )

        return output