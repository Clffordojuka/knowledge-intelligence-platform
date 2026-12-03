
from uuid import uuid4

import pytest

from app.evaluation import answer_quality_evaluator as evaluator
from app.evaluation.answer_quality_dataset import load_answer_quality_dataset


@pytest.fixture
def dataset():
    return load_answer_quality_dataset()


def test_original_strategy_maps_filenames_to_themselves(dataset):
    mapping = evaluator.build_source_filename_mapping(
        dataset,
        chunking_strategy="original",
    )

    assert mapping == {
        filename: filename
        for filename in dataset.corpus_files
    }


def test_section_aware_strategy_maps_experimental_filenames(dataset):
    mapping = evaluator.build_source_filename_mapping(
        dataset,
        chunking_strategy="section_aware",
    )

    assert mapping == {
        f"section_aware__{filename}": filename
        for filename in dataset.corpus_files
    }


@pytest.mark.parametrize(
    "strategy",
    ["unknown", "", None],
)
def test_source_mapping_rejects_invalid_strategy(dataset, strategy):
    with pytest.raises(
        evaluator.AnswerQualityEvaluationError,
        match="chunking_strategy must be",
    ):
        evaluator.build_source_filename_mapping(
            dataset,
            chunking_strategy=strategy,
        )


def test_execute_case_preserves_actual_citation_filename_but_scores_alias(
    dataset,
):
    case = next(
        item
        for item in dataset.cases
        if item.expected_behavior.value == "answerable"
    )

    prefix = "section_aware__"

    mapping = evaluator.build_source_filename_mapping(
        dataset,
        chunking_strategy="section_aware",
    )

    citations = []

    for index, filename in enumerate(case.expected_sources, start=1):
        evidence_text = " ".join(
            item.phrase
            for item in case.evidence
            if item.filename == filename
        )

        citations.append(
            {
                "citation_id": f"C{index}",
                "document_id": str(uuid4()),
                "filename": f"{prefix}{filename}",
                "section_title": "1. Evaluation Test Section",
                "page_start": None,
                "page_end": None,
                "chunk_ids": [str(uuid4())],
                "evidence": evidence_text,
            }
        )

    expected_response = {
        "question": case.question,
        "answer": " ".join(case.required_facts),
        "status": "answered",
        "citations": citations,
    }

    class FakeResponse:
        status_code = 200
        text = ""

        @staticmethod
        def json():
            return expected_response

    class FakeClient:
        @staticmethod
        def post(url, json):
            assert url == "/questions/ask"
            return FakeResponse()

    result = evaluator._execute_case(
        client=FakeClient(),
        case=case,
        document_ids=[uuid4() for _ in dataset.corpus_files],
        source_filename_mapping=mapping,
    )

    assert result["actual_status"] == "answered"

    for actual_citation, expected_citation in zip(
        result["citations"],
        citations,
        strict=True,
    ):
        original_filename = expected_citation["filename"]

        assert actual_citation["filename"] == original_filename
        assert actual_citation["logical_source_filename"] == (
            mapping[original_filename]
        )

    assert result["metrics"]["behavior_correct"] is True
    assert result["metrics"]["lexical_fact_coverage"] == 1.0
    assert result["metrics"]["source_precision"] == 1.0
    assert result["metrics"]["source_recall"] == 1.0
    assert result["metrics"]["evidence_coverage"] == 1.0

    assert set(result["metrics"]["expected_sources_found"]) == set(
        case.expected_sources
    )
    assert result["metrics"]["unexpected_sources"] == ()
    assert result["metrics"]["missing_evidence"] == ()