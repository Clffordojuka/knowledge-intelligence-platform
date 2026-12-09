"""Provider-independent interface for semantic answer-quality judges."""

from dataclasses import dataclass
from typing import Literal, Protocol

from app.evaluation.answer_quality_dataset import ExpectedBehavior
from app.evaluation.answer_quality_semantic_schemas import (
    SemanticAnswerQualityAssessment,
)


@dataclass(frozen=True)
class SemanticJudgeCitation:
    """Citation and evidence actually returned by the question-answer API."""

    citation_id: str
    filename: str
    evidence: str
    section_title: str | None = None
    page_start: int | None = None
    page_end: int | None = None


@dataclass(frozen=True)
class SemanticJudgeRequest:
    """All information required to judge one generated answer."""

    question: str
    expected_behavior: ExpectedBehavior
    required_facts: tuple[str, ...]
    answer: str
    answer_status: Literal["answered", "insufficient_evidence"]
    citations: tuple[SemanticJudgeCitation, ...]


class SemanticJudge(Protocol):
    """Contract implemented by semantic answer-quality judge providers."""

    async def assess(
        self,
        request: SemanticJudgeRequest,
    ) -> SemanticAnswerQualityAssessment:
        """Assess one answer against its expected facts and returned evidence."""
        ...

    async def close(self) -> None:
        """Release provider resources."""
        ...