import asyncio
import json

import pytest

from app.core.config import Settings
from app.evaluation.answer_quality_dataset import (
    ExpectedBehavior,
    load_answer_quality_dataset,
)
from app.evaluation.answer_quality_semantic_schemas import (
    SemanticAnswerQualityAssessment,
)
from app.evaluation.semantic_judges.base import SemanticJudgeRequest
from app.evaluation.semantic_judges.evaluator import (
    SemanticEvaluationError,
    _build_aggregate_assessments,
    build_semantic_judge_request,
    run_semantic_answer_quality_evaluation,
)


@pytest.fixture
def dataset():
    return load_answer_quality_dataset()


@pytest.fixture
def selected_case(dataset):
    return next(
        case
        for case in dataset.cases
        if case.expected_behavior == ExpectedBehavior.ANSWERABLE
    )


@pytest.fixture
def live_result(selected_case):
    return {
        "case_id": selected_case.id,
        "expected_behavior": selected_case.expected_behavior.value,
        "actual_status": "answered",
        "answer": "The application must be reviewed.",
        "citations": [
            {
                "citation_id": "C1",
                "filename": "loan_policy.pdf",
                "logical_source_filename": "loan_policy.pdf",
                "section_title": "Application Requirements",
                "page_start": 2,
                "page_end": 2,
                "evidence": "The application must be reviewed.",
            }
        ],
        "metrics": {},
    }


def make_assessment(request: SemanticJudgeRequest):
    return SemanticAnswerQualityAssessment(
        fact_assessments=[
            {
                "fact_index": index,
                "status": "covered",
                "rationale": "The answer covers this required fact.",
                "supporting_citation_ids": (
                    [request.citations[0].citation_id]
                    if request.citations
                    else []
                ),
            }
            for index, _ in enumerate(request.required_facts)
        ],
        claim_assessments=[
            {
                "claim_index": 0,
                "claim": "The application must be reviewed.",
                "status": "supported",
                "rationale": "The returned evidence supports the claim.",
                "supporting_citation_ids": (
                    [request.citations[0].citation_id]
                    if request.citations
                    else []
                ),
            }
        ],
        citation_assessments=[
            {
                "citation_id": citation.citation_id,
                "status": "relevant",
                "rationale": "The evidence is relevant to the answer.",
                "supported_claim_indices": [0],
            }
            for citation in request.citations
        ],
        scope_assessment={
            "status": "focused",
            "rationale": "The answer stays within the question's scope.",
            "unnecessary_details": [],
        },
        abstention_assessment={
            "status": "not_applicable",
            "rationale": "The answer is not an abstention.",
        },
        observations=[],
    )


class FakeSemanticJudge:
    def __init__(self, error=None):
        self.error = error
        self.requests = []
        self.close_count = 0

    async def assess(self, request):
        self.requests.append(request)

        if self.error is not None:
            raise self.error

        return make_assessment(request)

    async def close(self):
        self.close_count += 1


def test_build_semantic_judge_request_maps_case_and_actual_result(
    selected_case,
    live_result,
):
    request = build_semantic_judge_request(selected_case, live_result)

    assert isinstance(request, SemanticJudgeRequest)
    assert request.question == selected_case.question
    assert request.expected_behavior == selected_case.expected_behavior
    assert request.required_facts == tuple(selected_case.required_facts)
    assert request.answer == live_result["answer"]
    assert request.answer_status == "answered"

    assert len(request.citations) == 1
    citation = request.citations[0]

    assert citation.citation_id == "C1"
    assert citation.filename == "loan_policy.pdf"
    assert citation.evidence == "The application must be reviewed."
    assert citation.section_title == "Application Requirements"
    assert citation.page_start == 2
    assert citation.page_end == 2


def test_build_semantic_judge_request_preserves_insufficient_evidence_status(
    dataset,
):
    case = next(
        case
        for case in dataset.cases
        if case.expected_behavior == ExpectedBehavior.INSUFFICIENT_EVIDENCE
    )

    result = {
        "answer": "There is insufficient evidence to answer.",
        "actual_status": "insufficient_evidence",
        "citations": [],
    }

    request = build_semantic_judge_request(case, result)

    assert request.expected_behavior == ExpectedBehavior.INSUFFICIENT_EVIDENCE
    assert request.answer_status == "insufficient_evidence"
    assert request.required_facts == ()
    assert request.citations == ()


def test_aggregate_assessments_counts_all_statuses():
    case_results = [
        {
            "assessment": {
                "fact_assessments": [
                    {"status": "covered"},
                    {"status": "uncertain"},
                ],
                "claim_assessments": [
                    {"status": "supported"},
                    {"status": "unsupported"},
                ],
                "citation_assessments": [
                    {"status": "relevant"},
                ],
                "scope_assessment": {"status": "focused"},
                "abstention_assessment": {
                    "status": "not_applicable"
                },
            }
        },
        {
            "assessment": {
                "fact_assessments": [
                    {"status": "covered"},
                ],
                "claim_assessments": [
                    {"status": "supported"},
                ],
                "citation_assessments": [
                    {"status": "uncertain"},
                ],
                "scope_assessment": {
                    "status": "uncertain"
                },
                "abstention_assessment": {
                    "status": "appropriate_abstention"
                },
            }
        },
    ]

    aggregate = _build_aggregate_assessments(case_results)

    assert aggregate["case_count"] == 2

    assert aggregate["fact_assessments"] == {
        "count": 3,
        "status_counts": {
            "covered": 2,
            "uncertain": 1,
        },
    }

    assert aggregate["claim_assessments"] == {
        "count": 3,
        "status_counts": {
            "supported": 2,
            "unsupported": 1,
        },
    }

    assert aggregate["citation_assessments"] == {
        "count": 2,
        "status_counts": {
            "relevant": 1,
            "uncertain": 1,
        },
    }

    assert aggregate["scope_assessments"] == {
        "count": 2,
        "status_counts": {
            "focused": 1,
            "uncertain": 1,
        },
    }

    assert aggregate["abstention_assessments"] == {
        "count": 2,
        "status_counts": {
            "appropriate_abstention": 1,
            "not_applicable": 1,
        },
    }


def test_run_semantic_evaluation_writes_report(
    dataset,
    selected_case,
    live_result,
    tmp_path,
):
    output_path = tmp_path / "semantic_report.json"
    judge = FakeSemanticJudge()

    report = run_semantic_answer_quality_evaluation(
        dataset=dataset,
        selected_cases=(selected_case,),
        live_results=[live_result],
        output_path=output_path,
        config=Settings(
            openai_model="gpt-6-luna",
            evaluation_model="semantic-test-model",
        ),
        judge=judge,
    )

    assert output_path.exists()
    assert judge.close_count == 1
    assert len(judge.requests) == 1

    assert report["experiment"]["dataset_name"] == dataset.dataset_name
    assert report["experiment"]["dataset_version"] == dataset.version
    assert report["experiment"]["case_count"] == 1
    assert report["experiment"]["model"] == "semantic-test-model"

    assert report["aggregate_assessments"]["case_count"] == 1

    assert report["case_results"][0]["case_id"] == selected_case.id
    assert report["case_results"][0]["actual_status"] == "answered"

    saved_report = json.loads(output_path.read_text(encoding="utf-8"))
    assert saved_report == report
def test_run_semantic_evaluation_rejects_running_event_loop(
    dataset,
    selected_case,
    live_result,
    tmp_path,
):
    output_path = tmp_path / "semantic_report.json"
    judge = FakeSemanticJudge()

    async def invoke_evaluator():
        with pytest.raises(
            SemanticEvaluationError,
            match="synchronous execution context",
        ):
            run_semantic_answer_quality_evaluation(
                dataset=dataset,
                selected_cases=(selected_case,),
                live_results=[live_result],
                output_path=output_path,
                judge=judge,
            )

    asyncio.run(invoke_evaluator())

    assert judge.close_count == 0
    assert judge.requests == []
    assert not output_path.exists()


def test_run_semantic_evaluation_uses_openai_model_when_evaluation_model_is_none(
    dataset,
    selected_case,
    live_result,
    tmp_path,
):
    judge = FakeSemanticJudge()

    report = run_semantic_answer_quality_evaluation(
        dataset=dataset,
        selected_cases=(selected_case,),
        live_results=[live_result],
        output_path=tmp_path / "semantic_report.json",
        config=Settings(
            openai_model="generation-model",
            evaluation_model=None,
        ),
        judge=judge,
    )

    assert report["experiment"]["model"] == "generation-model"


def test_run_semantic_evaluation_rejects_existing_output(
    dataset,
    selected_case,
    live_result,
    tmp_path,
):
    output_path = tmp_path / "semantic_report.json"
    output_path.write_text("preserve this report", encoding="utf-8")

    judge = FakeSemanticJudge()

    with pytest.raises(
        SemanticEvaluationError,
        match="already exists",
    ):
        run_semantic_answer_quality_evaluation(
            dataset=dataset,
            selected_cases=(selected_case,),
            live_results=[live_result],
            output_path=output_path,
            judge=judge,
        )

    assert output_path.read_text(encoding="utf-8") == "preserve this report"
    assert judge.close_count == 0


def test_run_semantic_evaluation_rejects_empty_selection(
    dataset,
    tmp_path,
):
    judge = FakeSemanticJudge()

    with pytest.raises(
        SemanticEvaluationError,
        match="at least one selected case",
    ):
        run_semantic_answer_quality_evaluation(
            dataset=dataset,
            selected_cases=(),
            live_results=[],
            output_path=tmp_path / "semantic_report.json",
            judge=judge,
        )

    assert judge.close_count == 0


def test_run_semantic_evaluation_rejects_duplicate_live_result_ids(
    dataset,
    selected_case,
    live_result,
    tmp_path,
):
    judge = FakeSemanticJudge()

    with pytest.raises(
        SemanticEvaluationError,
        match="duplicate case IDs",
    ):
        run_semantic_answer_quality_evaluation(
            dataset=dataset,
            selected_cases=(selected_case,),
            live_results=[live_result, live_result],
            output_path=tmp_path / "semantic_report.json",
            judge=judge,
        )

    assert judge.close_count == 1


def test_run_semantic_evaluation_rejects_mismatched_case_ids(
    dataset,
    selected_case,
    live_result,
    tmp_path,
):
    mismatched_result = {
        **live_result,
        "case_id": "different-case",
    }

    judge = FakeSemanticJudge()

    with pytest.raises(
        SemanticEvaluationError,
        match="do not match",
    ):
        run_semantic_answer_quality_evaluation(
            dataset=dataset,
            selected_cases=(selected_case,),
            live_results=[mismatched_result],
            output_path=tmp_path / "semantic_report.json",
            judge=judge,
        )

    assert judge.close_count == 1


def test_run_semantic_evaluation_wraps_judge_error_and_closes_client(
    dataset,
    selected_case,
    live_result,
    tmp_path,
):
    original_error = RuntimeError("judge provider failed")
    judge = FakeSemanticJudge(error=original_error)
    output_path = tmp_path / "semantic_report.json"

    with pytest.raises(
        SemanticEvaluationError,
        match=f"case {selected_case.id}",
    ) as exc_info:
        run_semantic_answer_quality_evaluation(
            dataset=dataset,
            selected_cases=(selected_case,),
            live_results=[live_result],
            output_path=output_path,
            judge=judge,
        )

    assert exc_info.value.__cause__ is original_error
    assert judge.close_count == 1
    assert not output_path.exists()


def test_run_semantic_evaluation_closes_judge_after_success(
    dataset,
    selected_case,
    live_result,
    tmp_path,
):
    judge = FakeSemanticJudge()

    run_semantic_answer_quality_evaluation(
        dataset=dataset,
        selected_cases=(selected_case,),
        live_results=[live_result],
        output_path=tmp_path / "semantic_report.json",
        judge=judge,
    )

    assert judge.close_count == 1


def test_semantic_evaluation_report_contains_evidence_boundary(
    dataset,
    selected_case,
    live_result,
    tmp_path,
):
    judge = FakeSemanticJudge()

    report = run_semantic_answer_quality_evaluation(
        dataset=dataset,
        selected_cases=(selected_case,),
        live_results=[live_result],
        output_path=tmp_path / "semantic_report.json",
        judge=judge,
    )

    evidence_boundary = report["experiment"]["evidence_boundary"]

    assert "hidden retrieval results" in evidence_boundary
    assert "manual baseline assessments" in evidence_boundary
    assert "returned by the API" in evidence_boundary
