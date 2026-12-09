"""Tests for semantic answer-quality assessment schemas."""

import pytest
from pydantic import ValidationError

from app.evaluation.answer_quality_semantic_schemas import (
    AbstentionAssessment,
    AbstentionStatus,
    CitationAssessment,
    CitationRelevanceStatus,
    ClaimFaithfulnessAssessment,
    ClaimFaithfulnessStatus,
    FactAssessment,
    FactCoverageStatus,
    ScopeAssessment,
    ScopeControlStatus,
    SemanticAnswerQualityAssessment,
    validate_semantic_assessment_references,
)


def build_assessment() -> SemanticAnswerQualityAssessment:
    """Build a valid assessment fixture with two facts, claims, and citations."""

    return SemanticAnswerQualityAssessment(
        fact_assessments=[
            FactAssessment(
                fact_index=0,
                status=FactCoverageStatus.COVERED,
                rationale="The answer states the required fact.",
                supporting_citation_ids=["C1"],
            ),
            FactAssessment(
                fact_index=1,
                status=FactCoverageStatus.PARTIAL,
                rationale="The answer partially addresses the required fact.",
                supporting_citation_ids=["C2"],
            ),
        ],
        claim_assessments=[
            ClaimFaithfulnessAssessment(
                claim_index=0,
                claim="The policy requires a review.",
                status=ClaimFaithfulnessStatus.SUPPORTED,
                rationale="The cited evidence directly supports this claim.",
                supporting_citation_ids=["C1"],
            ),
            ClaimFaithfulnessAssessment(
                claim_index=1,
                claim="The review happens monthly.",
                status=ClaimFaithfulnessStatus.PARTIALLY_SUPPORTED,
                rationale="The evidence supports the review but not its frequency.",
                supporting_citation_ids=["C2"],
            ),
        ],
        citation_assessments=[
            CitationAssessment(
                citation_id="C1",
                status=CitationRelevanceStatus.RELEVANT,
                rationale="This citation directly supports claim 0.",
                supported_claim_indices=[0],
            ),
            CitationAssessment(
                citation_id="C2",
                status=CitationRelevanceStatus.PARTIALLY_RELEVANT,
                rationale="This citation partially supports claim 1.",
                supported_claim_indices=[1],
            ),
        ],
        scope_assessment=ScopeAssessment(
            status=ScopeControlStatus.FOCUSED,
            rationale="The answer remains focused on the question.",
            unnecessary_details=[],
        ),
        abstention_assessment=AbstentionAssessment(
            status=AbstentionStatus.NOT_APPLICABLE,
            rationale="The case is answerable.",
        ),
        observations=["The answer is mostly grounded."],
    )


def test_valid_assessment_passes_reference_validation() -> None:
    assessment = build_assessment()

    validate_semantic_assessment_references(
        assessment=assessment,
        required_fact_count=2,
        citation_ids=["C1", "C2"],
    )


def test_missing_required_fact_assessment_is_rejected() -> None:
    assessment = build_assessment()
    assessment.fact_assessments.pop()

    with pytest.raises(ValueError, match="Fact assessment indexes"):
        validate_semantic_assessment_references(
            assessment=assessment,
            required_fact_count=2,
            citation_ids=["C1", "C2"],
        )


def test_unexpected_required_fact_index_is_rejected() -> None:
    assessment = build_assessment()
    assessment.fact_assessments[1].fact_index = 3

    with pytest.raises(ValueError, match="Fact assessment indexes"):
        validate_semantic_assessment_references(
            assessment=assessment,
            required_fact_count=2,
            citation_ids=["C1", "C2"],
        )


def test_duplicate_fact_indexes_are_rejected() -> None:
    assessment = build_assessment()
    assessment.fact_assessments[1].fact_index = 0

    with pytest.raises(ValidationError, match="unique fact_index"):
        SemanticAnswerQualityAssessment.model_validate(
            assessment.model_dump()
        )


def test_duplicate_claim_indexes_are_rejected() -> None:
    assessment = build_assessment()
    assessment.claim_assessments[1].claim_index = 0

    with pytest.raises(ValidationError, match="unique claim_index"):
        SemanticAnswerQualityAssessment.model_validate(
            assessment.model_dump()
        )


def test_duplicate_citation_assessment_ids_are_rejected() -> None:
    assessment = build_assessment()
    assessment.citation_assessments[1].citation_id = "C1"

    with pytest.raises(ValidationError, match="unique citation_id"):
        SemanticAnswerQualityAssessment.model_validate(
            assessment.model_dump()
        )


def test_missing_citation_assessment_is_rejected() -> None:
    assessment = build_assessment()
    assessment.citation_assessments.pop()

    with pytest.raises(ValueError, match="Citation assessment IDs"):
        validate_semantic_assessment_references(
            assessment=assessment,
            required_fact_count=2,
            citation_ids=["C1", "C2"],
        )


def test_invented_citation_assessment_id_is_rejected() -> None:
    assessment = build_assessment()
    assessment.citation_assessments[1].citation_id = "C99"

    with pytest.raises(ValueError, match="Citation assessment IDs"):
        validate_semantic_assessment_references(
            assessment=assessment,
            required_fact_count=2,
            citation_ids=["C1", "C2"],
        )


def test_fact_referencing_unknown_citation_is_rejected() -> None:
    assessment = build_assessment()
    assessment.fact_assessments[0].supporting_citation_ids = ["C99"]

    with pytest.raises(ValueError, match="unknown citation IDs"):
        validate_semantic_assessment_references(
            assessment=assessment,
            required_fact_count=2,
            citation_ids=["C1", "C2"],
        )


def test_claim_referencing_unknown_citation_is_rejected() -> None:
    assessment = build_assessment()
    assessment.claim_assessments[0].supporting_citation_ids = ["C99"]

    with pytest.raises(ValueError, match="unknown citation IDs"):
        validate_semantic_assessment_references(
            assessment=assessment,
            required_fact_count=2,
            citation_ids=["C1", "C2"],
        )


def test_citation_referencing_unknown_claim_index_is_rejected() -> None:
    assessment = build_assessment()
    assessment.citation_assessments[0].supported_claim_indices = [99]

    with pytest.raises(
        ValidationError,
        match="unknown claim indexes",
    ):
        SemanticAnswerQualityAssessment.model_validate(
            assessment.model_dump()
        )


def test_duplicate_input_citation_ids_are_rejected() -> None:
    assessment = build_assessment()

    with pytest.raises(ValueError, match="Input citation_ids must be unique"):
        validate_semantic_assessment_references(
            assessment=assessment,
            required_fact_count=2,
            citation_ids=["C1", "C1"],
        )


def test_empty_fact_and_citation_case_is_valid() -> None:
    assessment = SemanticAnswerQualityAssessment(
        fact_assessments=[],
        claim_assessments=[],
        citation_assessments=[],
        scope_assessment=ScopeAssessment(
            status=ScopeControlStatus.FOCUSED,
            rationale="No answer was produced.",
        ),
        abstention_assessment=AbstentionAssessment(
            status=AbstentionStatus.APPROPRIATE_ABSTENTION,
            rationale="The case requires abstention.",
        ),
    )

    validate_semantic_assessment_references(
        assessment=assessment,
        required_fact_count=0,
        citation_ids=[],
    )