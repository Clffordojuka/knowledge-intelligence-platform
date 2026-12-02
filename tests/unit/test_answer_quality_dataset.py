import json
from pathlib import Path

import pytest

from app.evaluation.answer_quality_dataset import (
    AnswerQualityDatasetError,
    load_answer_quality_dataset,
)

CORPUS_FILENAME = "credit_policy.txt"


def _valid_dataset() -> dict:
    return {
        "dataset_name": "knowledge_intelligence_answer_quality",
        "version": "1.0",
        "description": "Test answer-quality dataset.",
        "corpus_files": [CORPUS_FILENAME],
        "behavior_labels": [
            "answerable",
            "insufficient_evidence",
            "clarification_required",
        ],
        "cases": [
            {
                "id": "aq001",
                "category": "direct_factual",
                "difficulty": "easy",
                "question": "What is the maximum debt service ratio?",
                "expected_behavior": "answerable",
                "reference_answer": "The maximum debt service ratio is 40%.",
                "required_facts": ["The maximum debt service ratio is 40%."],
                "expected_sources": [CORPUS_FILENAME],
                "evidence": [
                    {
                        "filename": CORPUS_FILENAME,
                        "section_title": "Repayment Capacity",
                        "phrase": "The maximum debt service ratio is 40%.",
                    }
                ],
            }
        ],
    }


def _write_fixture(
    tmp_path: Path,
    dataset: dict | None = None,
    corpus_text: str = (
        "CREDIT POLICY\n\nREPAYMENT CAPACITY\nThe maximum debt service ratio is 40%.\n"
    ),
) -> tuple[Path, Path]:
    corpus_dir = tmp_path / "corpus"
    corpus_dir.mkdir()

    (corpus_dir / CORPUS_FILENAME).write_text(
        corpus_text,
        encoding="utf-8",
    )

    dataset_path = tmp_path / "answer_quality_dataset.json"
    dataset_path.write_text(
        json.dumps(dataset if dataset is not None else _valid_dataset()),
        encoding="utf-8",
    )

    return dataset_path, corpus_dir


def test_loads_valid_dataset_and_corpus_evidence(tmp_path: Path) -> None:
    dataset_path, corpus_dir = _write_fixture(tmp_path)

    dataset = load_answer_quality_dataset(dataset_path, corpus_dir)

    assert dataset.dataset_name == "knowledge_intelligence_answer_quality"
    assert dataset.version == "1.0"
    assert len(dataset.cases) == 1
    assert dataset.cases[0].id == "aq001"
    assert dataset.cases[0].evidence[0].filename == CORPUS_FILENAME


def test_rejects_missing_dataset_file(tmp_path: Path) -> None:
    with pytest.raises(
        AnswerQualityDatasetError,
        match="dataset not found",
    ):
        load_answer_quality_dataset(
            tmp_path / "missing.json",
            tmp_path / "corpus",
        )


def test_rejects_invalid_json(tmp_path: Path) -> None:
    corpus_dir = tmp_path / "corpus"
    corpus_dir.mkdir()

    dataset_path = tmp_path / "invalid.json"
    dataset_path.write_text("{invalid json", encoding="utf-8")

    with pytest.raises(
        AnswerQualityDatasetError,
        match="invalid JSON",
    ):
        load_answer_quality_dataset(dataset_path, corpus_dir)


def test_rejects_missing_declared_corpus_file(tmp_path: Path) -> None:
    dataset_path, corpus_dir = _write_fixture(tmp_path)
    (corpus_dir / CORPUS_FILENAME).unlink()

    with pytest.raises(
        AnswerQualityDatasetError,
        match="does not exist",
    ):
        load_answer_quality_dataset(dataset_path, corpus_dir)


def test_rejects_evidence_phrase_not_found_in_corpus(tmp_path: Path) -> None:
    dataset = _valid_dataset()
    dataset["cases"][0]["evidence"][0]["phrase"] = (
        "The maximum loan amount is KSh 5 million."
    )

    dataset_path, corpus_dir = _write_fixture(tmp_path, dataset)

    with pytest.raises(
        AnswerQualityDatasetError,
        match="evidence phrase",
    ):
        load_answer_quality_dataset(dataset_path, corpus_dir)


def test_rejects_section_title_not_found_in_corpus(tmp_path: Path) -> None:
    dataset = _valid_dataset()
    dataset["cases"][0]["evidence"][0]["section_title"] = "Loan Approval Limits"

    dataset_path, corpus_dir = _write_fixture(tmp_path, dataset)

    with pytest.raises(
        AnswerQualityDatasetError,
        match="section title",
    ):
        load_answer_quality_dataset(dataset_path, corpus_dir)


def test_rejects_duplicate_case_ids(tmp_path: Path) -> None:
    dataset = _valid_dataset()
    duplicate_case = dict(dataset["cases"][0])
    dataset["cases"].append(duplicate_case)

    dataset_path, corpus_dir = _write_fixture(tmp_path, dataset)

    with pytest.raises(
        AnswerQualityDatasetError,
        match="duplicate case IDs",
    ):
        load_answer_quality_dataset(dataset_path, corpus_dir)


def test_rejects_answerable_case_without_evidence(tmp_path: Path) -> None:
    dataset = _valid_dataset()
    dataset["cases"][0]["evidence"] = []

    dataset_path, corpus_dir = _write_fixture(tmp_path, dataset)

    with pytest.raises(
        AnswerQualityDatasetError,
        match="require evidence",
    ):
        load_answer_quality_dataset(dataset_path, corpus_dir)


def test_rejects_evidence_from_undeclared_source(tmp_path: Path) -> None:
    dataset = _valid_dataset()
    dataset["cases"][0]["evidence"][0]["filename"] = "unknown.txt"

    dataset_path, corpus_dir = _write_fixture(tmp_path, dataset)

    with pytest.raises(
        AnswerQualityDatasetError,
        match="undeclared corpus file",
    ):
        load_answer_quality_dataset(dataset_path, corpus_dir)


def test_rejects_unsafe_corpus_filename(tmp_path: Path) -> None:
    dataset = _valid_dataset()
    dataset["corpus_files"] = ["../credit_policy.txt"]
    dataset["cases"][0]["expected_sources"] = ["../credit_policy.txt"]
    dataset["cases"][0]["evidence"][0]["filename"] = "../credit_policy.txt"

    dataset_path, corpus_dir = _write_fixture(tmp_path, dataset)

    with pytest.raises(
        AnswerQualityDatasetError,
        match="Unsafe corpus filename",
    ):
        load_answer_quality_dataset(dataset_path, corpus_dir)
