import json
from uuid import uuid4

import pytest

from app.evaluation import answer_quality_evaluator as evaluator
from app.evaluation.answer_quality_dataset import load_answer_quality_dataset
from app.evaluation.answer_quality_evaluator import (
    AnswerQualityEvaluationError,
    _summarize_latency,
    build_evaluation_plan,
    calculate_aggregate_metrics,
    select_cases,
)


@pytest.fixture
def dataset():
    return load_answer_quality_dataset()


@pytest.mark.parametrize(
    ("options", "message"),
    [
        (
            {"run_semantic_eval": True},
            "Semantic evaluation requires live mode",
        ),
        (
            {"semantic_output_path": "semantic.json"},
            "semantic_output_path requires run_semantic_eval=True",
        ),
        (
            {"semantic_output_path": "   "},
            "semantic_output_path cannot be empty",
        ),
    ],
)
def test_semantic_evaluation_rejects_invalid_options(options, message):
    with pytest.raises(AnswerQualityEvaluationError, match=message):
        evaluator.run_answer_quality_evaluation(**options)


def test_semantic_evaluation_rejects_matching_report_paths(tmp_path):
    report_path = tmp_path / "evaluation.json"

    with pytest.raises(
        AnswerQualityEvaluationError,
        match="Semantic and deterministic reports must use different paths",
    ):
        evaluator.run_answer_quality_evaluation(
            dry_run=False,
            run_semantic_eval=True,
            output_path=report_path,
            semantic_output_path=report_path,
        )


def test_semantic_evaluation_refuses_to_overwrite_existing_report(tmp_path):
    semantic_path = tmp_path / "semantic.json"
    semantic_path.write_text('{"existing": true}', encoding="utf-8")

    with pytest.raises(
        evaluator.SemanticEvaluationError,
        match="Semantic report already exists",
    ):
        evaluator.run_answer_quality_evaluation(
            dry_run=False,
            run_semantic_eval=True,
            semantic_output_path=semantic_path,
        )

    assert semantic_path.read_text(encoding="utf-8") == '{"existing": true}'

def test_live_evaluation_refuses_to_overwrite_existing_deterministic_report(
    tmp_path,
    monkeypatch,
):
    report_path = tmp_path / "existing_report.json"
    original_content = '{"existing": true}'
    report_path.write_text(original_content, encoding="utf-8")

    def fail_if_dataset_loads():
        raise AssertionError("Preflight must run before dataset loading.")

    monkeypatch.setattr(
        evaluator,
        "load_answer_quality_dataset",
        fail_if_dataset_loads,
    )

    with pytest.raises(
        AnswerQualityEvaluationError,
        match="Deterministic report already exists",
    ):
        evaluator.run_answer_quality_evaluation(
            dry_run=False,
            output_path=report_path,
        )

    assert report_path.read_text(encoding="utf-8") == original_content


def test_live_evaluation_refuses_to_overwrite_existing_diagnostics(
    tmp_path,
    monkeypatch,
):
    diagnostics_path = tmp_path / "existing_diagnostics.json"
    original_content = '{"existing": true}'
    diagnostics_path.write_text(original_content, encoding="utf-8")

    def fail_if_dataset_loads():
        raise AssertionError("Preflight must run before dataset loading.")

    monkeypatch.setattr(
        evaluator,
        "load_answer_quality_dataset",
        fail_if_dataset_loads,
    )

    with pytest.raises(
        AnswerQualityEvaluationError,
        match="Retrieval diagnostics report already exists",
    ):
        evaluator.run_answer_quality_evaluation(
            dry_run=False,
            retrieval_diagnostics_output_path=diagnostics_path,
        )

    assert diagnostics_path.read_text(encoding="utf-8") == original_content


def test_live_evaluation_rejects_deterministic_diagnostics_path_collision(
    tmp_path,
    monkeypatch,
):
    report_path = tmp_path / "same_report.json"

    def fail_if_dataset_loads():
        raise AssertionError("Preflight must run before dataset loading.")

    monkeypatch.setattr(
        evaluator,
        "load_answer_quality_dataset",
        fail_if_dataset_loads,
    )

    with pytest.raises(
        AnswerQualityEvaluationError,
        match="Output paths must be different",
    ):
        evaluator.run_answer_quality_evaluation(
            dry_run=False,
            output_path=report_path,
            retrieval_diagnostics_output_path=report_path,
        )

def test_select_cases_returns_all_cases_in_dataset_order(dataset):
    selected = select_cases(dataset)

    assert len(selected) == len(dataset.cases)
    assert [case.id for case in selected] == [
        case.id for case in dataset.cases
    ]


def test_select_cases_respects_limit(dataset):
    selected = select_cases(dataset, limit=3)

    assert len(selected) == 3
    assert [case.id for case in selected] == [
        case.id for case in dataset.cases[:3]
    ]


def test_select_cases_filters_by_ids_and_preserves_dataset_order(dataset):
    requested_ids = (
        dataset.cases[2].id,
        dataset.cases[0].id,
    )

    selected = select_cases(dataset, case_ids=requested_ids)

    assert [case.id for case in selected] == [
        dataset.cases[0].id,
        dataset.cases[2].id,
    ]


def test_select_cases_rejects_unknown_ids(dataset):
    with pytest.raises(
        AnswerQualityEvaluationError,
        match="Unknown evaluation case IDs",
    ):
        select_cases(dataset, case_ids=("unknown-case",))


def test_select_cases_rejects_duplicate_ids(dataset):
    case_id = dataset.cases[0].id

    with pytest.raises(
        AnswerQualityEvaluationError,
        match="case_ids contains duplicates",
    ):
        select_cases(dataset, case_ids=(case_id, case_id))


@pytest.mark.parametrize("limit", [0, -1, True, 1.5])
def test_select_cases_rejects_invalid_limits(dataset, limit):
    with pytest.raises(
        AnswerQualityEvaluationError,
        match="limit must be a positive integer",
    ):
        select_cases(dataset, limit=limit)


def test_summarize_latency_returns_expected_statistics():
    summary = _summarize_latency([10.0, 20.0, 30.0])

    assert summary == {
        "count": 3,
        "mean_ms": 20.0,
        "median_ms": 20.0,
        "min_ms": 10.0,
        "max_ms": 30.0,
    }


def test_summarize_latency_handles_empty_samples():
    summary = _summarize_latency([])

    assert summary == {
        "count": 0,
        "mean_ms": None,
        "median_ms": None,
        "min_ms": None,
        "max_ms": None,
    }


def test_build_evaluation_plan_counts_expected_behaviors(dataset):
    selected = select_cases(dataset)

    document_ids = {
        filename: uuid4()
        for filename in dataset.corpus_files
    }

    plan = build_evaluation_plan(
        dataset=dataset,
        selected_cases=selected,
        document_ids=document_ids,
    )

    assert plan["dataset_name"] == dataset.dataset_name
    assert plan["dataset_version"] == dataset.version
    assert plan["total_dataset_cases"] == 30
    assert plan["selected_case_count"] == 30
    assert plan["corpus_document_count"] == 5
    assert plan["live_requests"] == 0

    assert plan["behavior_counts"] == {
        "answerable": 19,
        "insufficient_evidence": 6,
        "clarification_required": 5,
    }


def test_aggregate_metrics_excludes_unassessable_behavior_cases():
    case_results = [
        {
            "category": "direct_factual",
            "metrics": {
                "behavior_correct": True,
                "required_fact_coverage": 1.0,
                "source_precision": 1.0,
                "source_recall": 1.0,
                "evidence_coverage": 1.0,
            },
        },
        {
            "category": "direct_factual",
            "metrics": {
                "behavior_correct": False,
                "required_fact_coverage": 0.5,
                "source_precision": 0.5,
                "source_recall": 1.0,
                "evidence_coverage": 0.5,
            },
        },
        {
            "category": "ambiguous",
            "metrics": {
                "behavior_correct": None,
                "required_fact_coverage": None,
                "source_precision": None,
                "source_recall": None,
                "evidence_coverage": None,
            },
        },
    ]

    aggregate = calculate_aggregate_metrics(case_results)

    overall = aggregate["overall"]

    assert overall["case_count"] == 3
    assert overall["assessable_behavior_count"] == 2
    assert overall["unassessable_behavior_count"] == 1
    assert overall["behavior_accuracy"] == 0.5

    assert overall["quality_metrics"]["required_fact_coverage"] == {
        "mean": 0.75,
        "count": 2,
    }

    assert aggregate["by_category"]["ambiguous"]["behavior_accuracy"] is None
    assert (
        aggregate["by_category"]["ambiguous"]["unassessable_behavior_count"]
        == 1
    )

def test_aggregate_metrics_exposes_lexical_fact_coverage_alias():
    case_results = [
        {
            "category": "direct_factual",
            "metrics": {
                "behavior_correct": True,
                "required_fact_coverage": 0.75,
                "lexical_fact_coverage": 0.75,
                "source_precision": 1.0,
                "source_recall": 1.0,
                "evidence_coverage": 1.0,
            },
        },
    ]

    aggregate = calculate_aggregate_metrics(case_results)
    quality_metrics = aggregate["overall"]["quality_metrics"]

    assert quality_metrics["required_fact_coverage"] == {
        "mean": 0.75,
        "count": 1,
    }
    assert quality_metrics["lexical_fact_coverage"] == {
        "mean": 0.75,
        "count": 1,
    }

def test_aggregate_metrics_rejects_empty_results():
    with pytest.raises(
        AnswerQualityEvaluationError,
        match="Cannot aggregate an empty evaluation result",
    ):
        calculate_aggregate_metrics([])



def test_execute_case_posts_question_and_document_ids(dataset):
    case = dataset.cases[0]
    document_ids = [uuid4(), uuid4()]

    expected_response = {
        "question": case.question,
        "answer": "I cannot establish a supported answer.",
        "status": "insufficient_evidence",
        "citations": [],
    }

    class FakeResponse:
        status_code = 200
        text = ""

        @staticmethod
        def json():
            return expected_response

    class FakeClient:
        def __init__(self):
            self.request = None

        def post(self, url, json):
            self.request = {"url": url, "json": json}
            return FakeResponse()

    client = FakeClient()

    result = evaluator._execute_case(
        client=client,
        case=case,
        document_ids=document_ids,
    )

    assert client.request == {
        "url": "/questions/ask",
        "json": {
            "question": case.question,
            "document_ids": [str(item) for item in document_ids],
        },
    }

    assert result["case_id"] == case.id
    assert result["actual_status"] == "insufficient_evidence"
    assert result["metrics"]["behavior_correct"] is (
        case.expected_behavior.value == "insufficient_evidence"
    )


def test_live_evaluation_writes_complete_report_without_external_calls(
    dataset,
    tmp_path,
    monkeypatch,
):
    answerable = next(
        case
        for case in dataset.cases
        if case.expected_behavior.value == "answerable"
    )
    insufficient = next(
        case
        for case in dataset.cases
        if case.expected_behavior.value == "insufficient_evidence"
    )
    clarification = next(
        case
        for case in dataset.cases
        if case.expected_behavior.value == "clarification_required"
    )

    selected_cases = (answerable, insufficient, clarification)
    document_ids = {
        filename: uuid4()
        for filename in dataset.corpus_files
    }
    output_path = tmp_path / "answer_quality_results_test.json"

    monkeypatch.setattr(
        evaluator,
        "load_answer_quality_dataset",
        lambda: dataset,
    )
    monkeypatch.setattr(
        evaluator,
        "resolve_benchmark_documents",
        lambda _: document_ids,
    )

    class FakeTestClient:
        def __init__(self, app):
            self.app = app

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

    monkeypatch.setattr(evaluator, "TestClient", FakeTestClient)

    executed_cases = []

    def fake_execute_case(client, case, document_ids):
        executed_cases.append(case.id)

        behavior_correct = (
            None
            if case.expected_behavior.value == "clarification_required"
            else True
        )

        assessable_answer = (
            case.expected_behavior.value == "answerable"
        )

        return {
            "case_id": case.id,
            "category": case.category.value,
            "difficulty": case.difficulty.value,
            "expected_behavior": case.expected_behavior.value,
            "actual_status": (
                "answered"
                if assessable_answer
                else "insufficient_evidence"
            ),
            "latency_ms": 12.5,
            "answer": "Mocked evaluation answer.",
            "citations": [],
            "metrics": {
                "case_id": case.id,
                "expected_behavior": case.expected_behavior.value,
                "actual_status": (
                    "answered"
                    if assessable_answer
                    else "insufficient_evidence"
                ),
                "behavior_correct": behavior_correct,
                "required_fact_coverage": (
                    1.0 if assessable_answer else None
                ),
                "source_precision": (
                    1.0 if assessable_answer else None
                ),
                "source_recall": (
                    1.0 if assessable_answer else None
                ),
                "evidence_coverage": (
                    1.0 if assessable_answer else None
                ),
                "expected_sources_found": [],
                "unexpected_sources": [],
                "missing_evidence": [],
            },
        }

    monkeypatch.setattr(
        evaluator,
        "_execute_case",
        fake_execute_case,
    )

    def fail_if_semantic_evaluation_runs(**kwargs):
        raise AssertionError(
            "Semantic evaluation must remain disabled by default."
        )

    monkeypatch.setattr(
        evaluator,
        "run_semantic_answer_quality_evaluation",
        fail_if_semantic_evaluation_runs,
    )

    report = evaluator.run_answer_quality_evaluation(
        dry_run=False,
        case_ids=tuple(case.id for case in selected_cases),
        output_path=output_path,
    )

    assert executed_cases == [case.id for case in selected_cases]
    assert output_path.exists()

    saved_report = json.loads(output_path.read_text(encoding="utf-8"))

    assert saved_report == report
    assert saved_report["experiment"]["case_count"] == 3
    assert len(saved_report["case_results"]) == 3

    overall = saved_report["aggregate_metrics"]["overall"]

    assert overall["case_count"] == 3
    assert overall["assessable_behavior_count"] == 2
    assert overall["unassessable_behavior_count"] == 1
    assert overall["behavior_accuracy"] == 1.0

    assert (
        overall["quality_metrics"]["required_fact_coverage"]["count"]
        == 1
    )

    assert (
        saved_report["operational_metrics"]["request_latency"]["count"]
        == 3
    )
    assert saved_report["operational_metrics"]["token_usage"] is None
    assert saved_report["operational_metrics"]["api_cost"] is None


@pytest.mark.parametrize("semantic_failure", [False, True])
def test_live_evaluation_runs_semantic_judging_only_when_opted_in(
    dataset,
    tmp_path,
    monkeypatch,
    semantic_failure,
):
    selected_cases = (dataset.cases[0], dataset.cases[1])
    document_ids = {
        filename: uuid4()
        for filename in dataset.corpus_files
    }
    deterministic_output_path = (
        tmp_path / "answer_quality_deterministic.json"
    )
    semantic_output_path = tmp_path / "answer_quality_semantic.json"

    monkeypatch.setattr(
        evaluator,
        "load_answer_quality_dataset",
        lambda: dataset,
    )
    monkeypatch.setattr(
        evaluator,
        "resolve_benchmark_documents",
        lambda _: document_ids,
    )

    class FakeTestClient:
        def __init__(self, app):
            self.app = app

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

    monkeypatch.setattr(evaluator, "TestClient", FakeTestClient)

    live_results = []

    def fake_execute_case(client, case, document_ids):
        result = {
            "case_id": case.id,
            "category": case.category.value,
            "difficulty": case.difficulty.value,
            "expected_behavior": case.expected_behavior.value,
            "actual_status": "insufficient_evidence",
            "latency_ms": 10.0,
            "answer": "Mocked live answer.",
            "citations": [],
            "metrics": {
                "case_id": case.id,
                "expected_behavior": case.expected_behavior.value,
                "actual_status": "insufficient_evidence",
                "behavior_correct": True,
                "required_fact_coverage": None,
                "source_precision": None,
                "source_recall": None,
                "evidence_coverage": None,
                "expected_sources_found": [],
                "unexpected_sources": [],
                "missing_evidence": [],
            },
        }
        live_results.append(result)
        return result

    monkeypatch.setattr(
        evaluator,
        "_execute_case",
        fake_execute_case,
    )

    semantic_calls = []

    def fake_semantic_evaluation(
        *,
        dataset,
        selected_cases,
        live_results,
        output_path,
    ):
        assert deterministic_output_path.exists()
        assert output_path == semantic_output_path

        semantic_calls.append(
            {
                "dataset": dataset,
                "selected_cases": selected_cases,
                "live_results": live_results,
                "output_path": output_path,
            }
        )

        if semantic_failure:
            raise evaluator.SemanticEvaluationError(
                "Simulated semantic judge failure."
            )

        return {
            "experiment": {
                "case_count": len(selected_cases),
            }
        }

    monkeypatch.setattr(
        evaluator,
        "run_semantic_answer_quality_evaluation",
        fake_semantic_evaluation,
    )

    if semantic_failure:
        with pytest.raises(
            evaluator.SemanticEvaluationError,
            match="Simulated semantic judge failure",
        ):
            evaluator.run_answer_quality_evaluation(
                dry_run=False,
                case_ids=tuple(case.id for case in selected_cases),
                output_path=deterministic_output_path,
                run_semantic_eval=True,
                semantic_output_path=semantic_output_path,
            )
        report = None
    else:
        report = evaluator.run_answer_quality_evaluation(
            dry_run=False,
            case_ids=tuple(case.id for case in selected_cases),
            output_path=deterministic_output_path,
            run_semantic_eval=True,
            semantic_output_path=semantic_output_path,
        )

    assert len(semantic_calls) == 1
    call = semantic_calls[0]

    assert call["dataset"] is dataset
    assert call["selected_cases"] == selected_cases
    assert call["live_results"] == live_results
    assert call["output_path"] == semantic_output_path

    assert deterministic_output_path.exists()
    assert not semantic_output_path.exists()

    saved_report = json.loads(
        deterministic_output_path.read_text(encoding="utf-8")
    )
    if not semantic_failure:
        assert saved_report == report
    assert "semantic_assessments" not in saved_report
    assert "semantic_metrics" not in saved_report


def test_failed_live_evaluation_does_not_write_completed_report(
    dataset,
    tmp_path,
    monkeypatch,
):
    case = dataset.cases[0]
    document_ids = {
        filename: uuid4()
        for filename in dataset.corpus_files
    }
    output_path = tmp_path / "failed_evaluation.json"

    monkeypatch.setattr(
        evaluator,
        "load_answer_quality_dataset",
        lambda: dataset,
    )
    monkeypatch.setattr(
        evaluator,
        "resolve_benchmark_documents",
        lambda _: document_ids,
    )

    class FakeTestClient:
        def __init__(self, app):
            self.app = app

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

    monkeypatch.setattr(evaluator, "TestClient", FakeTestClient)

    def fail_execution(**kwargs):
        raise evaluator.AnswerQualityEvaluationError(
            "Simulated evaluation failure."
        )

    monkeypatch.setattr(
        evaluator,
        "_execute_case",
        fail_execution,
    )

    with pytest.raises(
        evaluator.AnswerQualityEvaluationError,
        match="Simulated evaluation failure",
    ):
        evaluator.run_answer_quality_evaluation(
            dry_run=False,
            case_ids=(case.id,),
            output_path=output_path,
        )

    assert not output_path.exists()



def test_execute_case_reports_http_failure_with_case_id(dataset):
    case = dataset.cases[0]

    class FakeResponse:
        status_code = 502
        text = "Question-answering service failed."

    class FakeClient:
        @staticmethod
        def post(url, json):
            return FakeResponse()

    with pytest.raises(
        AnswerQualityEvaluationError,
        match=f"Evaluation request failed for case {case.id}",
    ):
        evaluator._execute_case(
            client=FakeClient(),
            case=case,
            document_ids=[uuid4()],
        )


def test_execute_case_wraps_unexpected_request_exception(dataset):
    case = dataset.cases[0]

    class FakeClient:
        @staticmethod
        def post(url, json):
            raise TimeoutError("Simulated request timeout.")

    with pytest.raises(
        AnswerQualityEvaluationError,
        match=f"Evaluation request failed for case {case.id}",
    ) as exc_info:
        evaluator._execute_case(
            client=FakeClient(),
            case=case,
            document_ids=[uuid4()],
        )

    assert isinstance(exc_info.value.__cause__, TimeoutError)
    assert "Simulated request timeout" in str(exc_info.value)