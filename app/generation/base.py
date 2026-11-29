
from typing import Protocol

from app.generation.schemas import GenerationOutput, GenerationRequest


class GenerationProvider(Protocol):
    """Provider-independent asynchronous text-generation interface."""

    async def generate(
        self,
        request: GenerationRequest,
    ) -> GenerationOutput:
        """Generate a structured answer using only the supplied evidence."""
        ...
