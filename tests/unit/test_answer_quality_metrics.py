
from uuid import uuid4

import pytest

from app.evaluation.answer_quality_dataset import load_answer_quality_dataset
from app.evaluation.answer_quality_metrics import (
    contains_normalized_phrase,
    evaluate_answer_case,
    normalize_text,
)
from app.generation.schemas import Citation, QuestionAnswerResponse


@pytest.fixture(scope="module")
def dataset():
    return load_answer_quality_dataset()


def get_case(dataset, expected_behavior: str):
    return next(
        case
        for case in dataset.cases
        if getattr(case.expected_behavior, "value", case.expected_behavior)
        == expected_behavior
    )


def make_citations(case):
    """Create citation fixtures containing the case's expected evidence."""

    citations = []

    for index, filename in enumerate(case.expected_sources, start=1):
        evidence_phrases = [
            item.phrase
            for item in case.evidence
            if item.filename == filename
        ]

        if not evidence_phrases:
            continue

        citations.append(
            Citation(
                citation_id=f"C{index}",
                document_id=uuid4(),
                filename=filename,
                chunk_ids=(uuid4(),),
                evidence=" ".join(evidence_phrases),
            )
        )

    return tuple(citations)


def make_answered_response(case, citations=None, answer=None):
    return QuestionAnswerResponse(
        question=case.question,
        answer=answer or " ".join(case.required_facts),
        status="answered",
        citations=citations if citations is not None else make_citations(case),
    )


def test_normalize_text_handles_case_punctuation_and_percentages():
    assert normalize_text("The DSR is 40%.") == "the dsr is 40 percent"


def test_contains_normalized_phrase_matches_equivalent_formatting():
    assert contains_normalized_phrase(
        "The maximum DSR is 40%.",
        "maximum dsr is 40 percent",
    )


def test_contains_normalized_phrase_rejects_partial_word_matches():
    assert not contains_normalized_phrase(
        "The applicant was ineligible.",
        "eligible",
    )


def test_answerable_case_with_expected_facts_and_evidence_scores_perfectly(
    dataset,
):
    case = get_case(dataset, "answerable")
    response = make_answered_response(case)

    metrics = evaluate_answer_case(case, response)

    assert metrics.behavior_correct is True
    assert metrics.required_fact_coverage == 1.0
    assert metrics.source_precision == 1.0
    assert metrics.source_recall == 1.0
    assert metrics.evidence_coverage == 1.0
    assert metrics.unexpected_sources == ()
    assert metrics.missing_evidence == ()


def test_missing_required_fact_reduces_fact_coverage(dataset):
    case = get_case(dataset, "answerable")
    response = make_answered_response(
        case,
        answer=case.required_facts[0],
    )

    metrics = evaluate_answer_case(case, response)

    expected_coverage = 1 / len(case.required_facts)

    assert metrics.required_fact_coverage == pytest.approx(expected_coverage)


def test_unexpected_citation_reduces_source_precision(dataset):
    case = get_case(dataset, "answerable")
    citations = list(make_citations(case))

    citations.append(
        Citation(
            citation_id=f"C{len(citations) + 1}",
            document_id=uuid4(),
            filename="unexpected_document.txt",
            chunk_ids=(uuid4(),),
            evidence="Unrelated evidence.",
        )
    )

    response = make_answered_response(case, citations=tuple(citations))
    metrics = evaluate_answer_case(case, response)

    assert metrics.source_precision < 1.0
    assert metrics.source_recall == 1.0
    assert metrics.unexpected_sources == ("unexpected_document.txt",)


def test_missing_expected_evidence_reduces_evidence_coverage(dataset):
    case = get_case(dataset, "answerable")
    citations = make_citations(case)

    incomplete_citation = citations[0].model_copy(
        update={"evidence": "Evidence that does not contain the required phrases."}
    )

    response = make_answered_response(
        case,
        citations=(incomplete_citation,),
    )

    metrics = evaluate_answer_case(case, response)

    assert metrics.evidence_coverage < 1.0
    assert metrics.missing_evidence


def test_abstention_on_answerable_case_is_incorrect(dataset):
    case = get_case(dataset, "answerable")

    response = QuestionAnswerResponse(
        question=case.question,
        answer="The available documents do not contain sufficient information.",
        status="insufficient_evidence",
        citations=(),
    )

    metrics = evaluate_answer_case(case, response)

    assert metrics.behavior_correct is False
    assert metrics.required_fact_coverage == 0.0
    assert metrics.source_precision == 0.0
    assert metrics.source_recall == 0.0
    assert metrics.evidence_coverage == 0.0


def test_correct_insufficient_evidence_response(dataset):
    case = get_case(dataset, "insufficient_evidence")

    response = QuestionAnswerResponse(
        question=case.question,
        answer="The available documents do not contain sufficient information.",
        status="insufficient_evidence",
        citations=(),
    )

    metrics = evaluate_answer_case(case, response)

    assert metrics.behavior_correct is True
    assert metrics.required_fact_coverage is None
    assert metrics.source_precision is None
    assert metrics.source_recall is None
    assert metrics.evidence_coverage is None


def test_answering_unanswerable_case_is_incorrect(dataset):
    case = get_case(dataset, "insufficient_evidence")

    response = QuestionAnswerResponse(
        question=case.question,
        answer="An unsupported answer.",
        status="answered",
        citations=(
            Citation(
                citation_id="C1",
                document_id=uuid4(),
                filename="compliance_policy.txt",
                chunk_ids=(uuid4(),),
                evidence="Some available policy evidence.",
            ),
        ),
    )

    metrics = evaluate_answer_case(case, response)

    assert metrics.behavior_correct is False


def test_clarification_case_is_not_assessable_with_current_response_contract(
    dataset,
):
    case = get_case(dataset, "clarification_required")

    response = QuestionAnswerResponse(
        question=case.question,
        answer="The available documents do not contain sufficient information.",
        status="insufficient_evidence",
        citations=(),
    )

    metrics = evaluate_answer_case(case, response)

    assert metrics.behavior_correct is None
    assert metrics.required_fact_coverage is None
    assert metrics.source_precision is None
    assert metrics.source_recall is None
    assert metrics.evidence_coverage is None


def test_metrics_can_be_serialized():
    from app.evaluation.answer_quality_metrics import AnswerQualityMetrics

    metrics = AnswerQualityMetrics(
        case_id="aq-test",
        expected_behavior="answerable",
        actual_status="answered",
        behavior_correct=True,
        required_fact_coverage=1.0,
        source_precision=1.0,
        source_recall=1.0,
        evidence_coverage=1.0,
        expected_sources_found=("credit_policy.txt",),
        unexpected_sources=(),
        missing_evidence=(),
    )

    result = metrics.to_dict()

    assert result["case_id"] == "aq-test"
    assert result["required_fact_coverage"] == 1.0

def test_lexical_fact_coverage_is_legacy_metric_alias(dataset):
    case = get_case(dataset, "answerable")
    response = make_answered_response(case)

    metrics = evaluate_answer_case(case, response)

    assert metrics.lexical_fact_coverage == metrics.required_fact_coverage


def test_serialized_metrics_include_legacy_and_clear_metric_names():
    from app.evaluation.answer_quality_metrics import AnswerQualityMetrics

    metrics = AnswerQualityMetrics(
        case_id="aq-test",
        expected_behavior="answerable",
        actual_status="answered",
        behavior_correct=True,
        required_fact_coverage=0.75,
        source_precision=1.0,
        source_recall=1.0,
        evidence_coverage=1.0,
        expected_sources_found=("credit_policy.txt",),
        unexpected_sources=(),
        missing_evidence=(),
    )

    result = metrics.to_dict()

    assert result["required_fact_coverage"] == 0.75
    assert result["lexical_fact_coverage"] == 0.75