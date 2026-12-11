from dataclasses import dataclass
from time import perf_counter

from app.core.config import Settings, settings
from app.generation.base import GenerationProvider
from app.generation.pricing import estimate_generation_cost
from app.generation.schemas import GenerationOutput, GenerationRequest


@dataclass
class GenerationCallDiagnostics:
    """Request-local diagnostics for a generation-service call."""

    provider_call_ms: float | None = None


class GenerationServiceError(RuntimeError):
    """Raised when the generation service cannot produce a valid output."""


class GenerationService:
    """Provider-independent application service for LLM generation."""

    def __init__(
        self,
        provider: GenerationProvider,
        config: Settings | None = None,
    ) -> None:
        generate_method = getattr(provider, "generate", None)

        if not callable(generate_method):
            raise ValueError("provider must implement an asynchronous generate method.")

        self._provider = provider
        self._config = config if config is not None else settings

    async def generate(
        self,
        request: GenerationRequest,
        *,
        diagnostics: GenerationCallDiagnostics | None = None,
    ) -> GenerationOutput:
        """Generate, validate, and enrich output with usage cost metadata."""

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

        cost_estimate = estimate_generation_cost(
            output.usage,
            self._config,
        )

        return output.model_copy(update={"cost_estimate": cost_estimate})
