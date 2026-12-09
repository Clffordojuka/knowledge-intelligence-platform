"""Schemas for model-assisted semantic answer-quality evaluation."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SemanticAssessmentModel(BaseModel):
    """Base model for strict semantic evaluation schemas."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        validate_assignment=True,
    )


class FactCoverageStatus(StrEnum):
    """Coverage status for an individual required fact."""

    COVERED = "covered"
    PARTIAL = "partial"
    NOT_COVERED = "not_covered"
    UNCERTAIN = "uncertain"


class ClaimFaithfulnessStatus(StrEnum):
    """Support status for a substantive answer claim."""

    SUPPORTED = "supported"
    PARTIALLY_SUPPORTED = "partially_supported"
    UNSUPPORTED = "unsupported"
    UNCERTAIN = "uncertain"


class CitationRelevanceStatus(StrEnum):
    """Relevance status for a returned citation."""

    RELEVANT = "relevant"
    PARTIALLY_RELEVANT = "partially_relevant"
    IRRELEVANT = "irrelevant"
    UNCERTAIN = "uncertain"


class ScopeControlStatus(StrEnum):
    """Scope control status for the generated answer."""

    FOCUSED = "focused"
    PARTIALLY_OVER_SCOPED = "partially_over_scoped"
    OVER_SCOPED = "over_scoped"
    UNCERTAIN = "uncertain"


class AbstentionStatus(StrEnum):
    """Abstention behavior for cases requiring insufficient evidence."""

    APPROPRIATE_ABSTENTION = "appropriate_abstention"
    INAPPROPRIATE_ANSWER = "inappropriate_answer"
    PARTIAL_ABSTENTION = "partial_abstention"
    UNCERTAIN = "uncertain"
    NOT_APPLICABLE = "not_applicable"


class FactAssessment(SemanticAssessmentModel):
    """Assessment of one required fact."""

    fact_index: int = Field(ge=0)
    status: FactCoverageStatus
    rationale: str = Field(min_length=1)
    supporting_citation_ids: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_supporting_citation_ids(self) -> "FactAssessment":
        if len(self.supporting_citation_ids) != len(
            set(self.supporting_citation_ids)
        ):
            raise ValueError(
                "supporting_citation_ids must contain unique citation IDs"
            )

        if any(not citation_id.strip() for citation_id in self.supporting_citation_ids):
            raise ValueError("supporting citation IDs must not be empty")

        return self


class ClaimFaithfulnessAssessment(SemanticAssessmentModel):
    """Assessment of one substantive claim in the answer."""

    claim_index: int = Field(ge=0)
    claim: str = Field(min_length=1)
    status: ClaimFaithfulnessStatus
    rationale: str = Field(min_length=1)
    supporting_citation_ids: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_supporting_citation_ids(self) -> "ClaimFaithfulnessAssessment":
        if len(self.supporting_citation_ids) != len(
            set(self.supporting_citation_ids)
        ):
            raise ValueError(
                "supporting_citation_ids must contain unique citation IDs"
            )

        if any(not citation_id.strip() for citation_id in self.supporting_citation_ids):
            raise ValueError("supporting citation IDs must not be empty")

        return self


class CitationAssessment(SemanticAssessmentModel):
    """Assessment of a citation returned by the API."""

    citation_id: str = Field(min_length=1)
    status: CitationRelevanceStatus
    rationale: str = Field(min_length=1)
    supported_claim_indices: list[int] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_supported_claim_indices(self) -> "CitationAssessment":
        if any(index < 0 for index in self.supported_claim_indices):
            raise ValueError("supported_claim_indices must be non-negative")

        if len(self.supported_claim_indices) != len(
            set(self.supported_claim_indices)
        ):
            raise ValueError("supported_claim_indices must be unique")

        return self


class ScopeAssessment(SemanticAssessmentModel):
    """Assessment of whether the answer stays within the question's scope."""

    status: ScopeControlStatus
    rationale: str = Field(min_length=1)
    unnecessary_details: list[str] = Field(default_factory=list)


class AbstentionAssessment(SemanticAssessmentModel):
    """Assessment of abstention behavior."""

    status: AbstentionStatus
    rationale: str = Field(min_length=1)


class SemanticAnswerQualityAssessment(SemanticAssessmentModel):
    """Complete semantic assessment for one evaluated answer."""

    fact_assessments: list[FactAssessment] = Field(default_factory=list)
    claim_assessments: list[ClaimFaithfulnessAssessment] = Field(
        default_factory=list
    )
    citation_assessments: list[CitationAssessment] = Field(
        default_factory=list
    )
    scope_assessment: ScopeAssessment
    abstention_assessment: AbstentionAssessment
    observations: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_unique_indexes_and_ids(
        self,
    ) -> "SemanticAnswerQualityAssessment":
        fact_indexes = [
            assessment.fact_index
            for assessment in self.fact_assessments
        ]
        if len(fact_indexes) != len(set(fact_indexes)):
            raise ValueError("fact_assessments must have unique fact_index values")

        claim_indexes = [
            assessment.claim_index
            for assessment in self.claim_assessments
        ]
        if len(claim_indexes) != len(set(claim_indexes)):
            raise ValueError(
                "claim_assessments must have unique claim_index values"
            )

        citation_ids = [
            assessment.citation_id
            for assessment in self.citation_assessments
        ]
        if len(citation_ids) != len(set(citation_ids)):
            raise ValueError(
                "citation_assessments must have unique citation_id values"
            )

        known_claim_indexes = set(claim_indexes)

        for citation_assessment in self.citation_assessments:
            unknown_claim_indexes = (
                set(citation_assessment.supported_claim_indices)
                - known_claim_indexes
            )
            if unknown_claim_indexes:
                raise ValueError(
                    "Citation assessment references unknown claim indexes: "
                    f"{sorted(unknown_claim_indexes)}"
                )

        return self


def validate_semantic_assessment_references(
    assessment: SemanticAnswerQualityAssessment,
    required_fact_count: int,
    citation_ids: list[str],
) -> None:
    """Validate an assessment against one evaluation case's references.

    Ensures every required fact and every API-returned citation is assessed
    exactly once, and that the judge has not introduced unknown references.
    """

    if required_fact_count < 0:
        raise ValueError("required_fact_count must be non-negative")

    if len(citation_ids) != len(set(citation_ids)):
        raise ValueError("Input citation_ids must be unique")

    if any(not citation_id.strip() for citation_id in citation_ids):
        raise ValueError("Input citation_ids must not contain empty values")

    expected_fact_indexes = set(range(required_fact_count))
    assessed_fact_indexes = {
        fact.fact_index
        for fact in assessment.fact_assessments
    }

    if assessed_fact_indexes != expected_fact_indexes:
        missing = expected_fact_indexes - assessed_fact_indexes
        unexpected = assessed_fact_indexes - expected_fact_indexes

        raise ValueError(
            "Fact assessment indexes do not match required facts. "
            f"Missing: {sorted(missing)}; "
            f"unexpected: {sorted(unexpected)}"
        )

    expected_citation_ids = set(citation_ids)
    assessed_citation_ids = {
        citation.citation_id
        for citation in assessment.citation_assessments
    }

    if assessed_citation_ids != expected_citation_ids:
        missing = expected_citation_ids - assessed_citation_ids
        unexpected = assessed_citation_ids - expected_citation_ids

        raise ValueError(
            "Citation assessment IDs do not match returned citations. "
            f"Missing: {sorted(missing)}; "
            f"unexpected: {sorted(unexpected)}"
        )

    for fact in assessment.fact_assessments:
        unknown_ids = (
            set(fact.supporting_citation_ids) - expected_citation_ids
        )
        if unknown_ids:
            raise ValueError(
                "Fact assessment references unknown citation IDs: "
                f"{sorted(unknown_ids)}"
            )

    for claim in assessment.claim_assessments:
        unknown_ids = (
            set(claim.supporting_citation_ids) - expected_citation_ids
        )
        if unknown_ids:
            raise ValueError(
                "Claim assessment references unknown citation IDs: "
                f"{sorted(unknown_ids)}"
            )