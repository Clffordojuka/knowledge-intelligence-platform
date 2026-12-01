
from typing import Protocol

from app.generation.schemas import GenerationOutput, GenerationRequest


class GenerationProviderNotConfiguredError(RuntimeError):
    """Raised when no real generation provider has been configured."""


class GenerationProvider(Protocol):
    async def generate(self, request: GenerationRequest) -> GenerationOutput:
        """Generate a structured answer using only the supplied evidence."""
        ...
