from dataclasses import dataclass
from time import perf_counter

from app.generation.base import GenerationProvider
from app.generation.schemas import GenerationOutput, GenerationRequest


@dataclass
class GenerationCallDiagnostics:
    """Request-local diagnostics for a generation-service call."""

    provider_call_ms: float | None = None


class GenerationServiceError(RuntimeError):
    """Raised when the generation service cannot produce a valid output."""


class GenerationService:
    """Provider-independent application service for LLM generation."""

    def __init__(self, provider: GenerationProvider) -> None:
        generate_method = getattr(provider, "generate", None)

        if not callable(generate_method):
            raise ValueError("provider must implement an asynchronous generate method.")

        self._provider = provider

    async def generate(
        self,
        request: GenerationRequest,
        *,
        diagnostics: GenerationCallDiagnostics | None = None,
    ) -> GenerationOutput:
        """Generate and validate an answer through the configured provider."""

        if not isinstance(request, GenerationRequest):
            raise ValueError("request must be a GenerationRequest instance.")

        provider_started = perf_counter() if diagnostics is not None else None

        try:
            try:
                output = await self._provider.generate(request)
            except Exception as exc:
                raise GenerationServiceError(
                    "The configured generation provider failed."
                ) from exc
        finally:
            if diagnostics is not None and provider_started is not None:
                diagnostics.provider_call_ms = (
                    perf_counter() - provider_started
                ) * 1000

        if not isinstance(output, GenerationOutput):
            raise GenerationServiceError(
                "The generation provider returned an invalid output type."
            )

        return output
