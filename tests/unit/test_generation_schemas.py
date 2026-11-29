
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.generation.schemas import (
    Citation,
    GenerationEvidence,
    GenerationOutput,
    GenerationRequest,
    QuestionAnswerResponse,
)


def make_citation(citation_id="C1"):
    return Citation(
        citation_id=citation_id,
        document_id=uuid4(),
        filename="credit_policy.pdf",
        section_title="1. Eligibility",
        page_start=2,
        page_end=2,
        chunk_ids=(uuid4(),),
        evidence="The borrower must provide verified income.",
    )


def test_generation_request_accepts_unique_evidence():
    request = GenerationRequest(
        question="What income evidence is required?",
        evidence=(
            GenerationEvidence(
                citation_id="C1",
                text="The borrower must provide verified income.",
            ),
            GenerationEvidence(
                citation_id="C2",
                text="Repayment capacity must be assessed.",
            ),
        ),
    )

    assert request.question == "What income evidence is required?"
    assert len(request.evidence) == 2


def test_generation_request_rejects_duplicate_evidence_ids():
    with pytest.raises(ValidationError, match="must be unique"):
        GenerationRequest(
            question="What is required?",
            evidence=(
                GenerationEvidence(citation_id="C1", text="First passage."),
                GenerationEvidence(citation_id="C1", text="Second passage."),
            ),
        )


@pytest.mark.parametrize("citation_id", ["", "C0", "1", "citation-1"])
def test_generation_evidence_rejects_invalid_citation_ids(citation_id):
    with pytest.raises(ValidationError):
        GenerationEvidence(
            citation_id=citation_id,
            text="A source passage.",
        )


def test_generation_output_accepts_answer_with_citations():
    output = GenerationOutput(
        answer="Verified income is required.",
        citation_ids=("C1", "C2"),
    )

    assert output.answer == "Verified income is required."
    assert output.citation_ids == ("C1", "C2")
    assert output.insufficient_evidence is False


def test_generation_output_accepts_insufficient_evidence_without_citations():
    output = GenerationOutput(
        answer="The available documents do not provide enough information.",
        insufficient_evidence=True,
    )

    assert output.insufficient_evidence is True
    assert output.citation_ids == ()


def test_generation_output_rejects_duplicate_citation_ids():
    with pytest.raises(ValidationError, match="must be unique"):
        GenerationOutput(
            answer="Verified income is required.",
            citation_ids=("C1", "C1"),
        )


def test_generation_output_rejects_citations_when_evidence_is_insufficient():
    with pytest.raises(ValidationError, match="cannot claim citations"):
        GenerationOutput(
            answer="There is not enough information.",
            citation_ids=("C1",),
            insufficient_evidence=True,
        )


def test_answer_response_accepts_answered_response_with_citations():
    citation = make_citation()

    response = QuestionAnswerResponse(
        question="What income evidence is required?",
        answer="Verified income is required.",
        status="answered",
        citations=(citation,),
    )

    assert response.status == "answered"
    assert response.citations[0].citation_id == "C1"


def test_answer_response_rejects_answered_response_without_citations():
    with pytest.raises(ValidationError, match="must contain citations"):
        QuestionAnswerResponse(
            question="What income evidence is required?",
            answer="Verified income is required.",
            status="answered",
        )


def test_answer_response_accepts_insufficient_evidence_without_citations():
    response = QuestionAnswerResponse(
        question="What is the policy exception?",
        answer="The available documents do not establish this.",
        status="insufficient_evidence",
    )

    assert response.status == "insufficient_evidence"
    assert response.citations == ()


def test_answer_response_rejects_citations_for_insufficient_evidence():
    with pytest.raises(ValidationError, match="cannot contain citations"):
        QuestionAnswerResponse(
            question="What is the policy exception?",
            answer="The available documents do not establish this.",
            status="insufficient_evidence",
            citations=(make_citation(),),
        )


def test_answer_response_rejects_duplicate_citation_ids():
    with pytest.raises(ValidationError, match="must be unique"):
        QuestionAnswerResponse(
            question="What is required?",
            answer="Verified income is required.",
            status="answered",
            citations=(make_citation("C1"), make_citation("C1")),
        )
