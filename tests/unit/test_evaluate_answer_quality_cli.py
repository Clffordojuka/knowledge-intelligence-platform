
import sys

import pytest

from scripts import evaluate_answer_quality as cli


def test_semantic_evaluation_requires_live_mode(monkeypatch):
    monkeypatch.setattr(
        sys,
        "argv",
        ["evaluate_answer_quality", "--run-semantic-eval"],
    )

    with pytest.raises(
        SystemExit,
        match="--run-semantic-eval requires --run-live",
    ):
        cli.main()


def test_semantic_output_requires_semantic_evaluation(monkeypatch):
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "evaluate_answer_quality",
            "--run-live",
            "--semantic-output",
            "semantic.json",
        ],
    )

    with pytest.raises(
        SystemExit,
        match="--semantic-output requires --run-semantic-eval",
    ):
        cli.main()


def test_cli_forwards_semantic_options_and_case_ids(monkeypatch):
    captured = {}

    def fake_evaluator(**kwargs):
        captured.update(kwargs)

    monkeypatch.setattr(cli, "run_answer_quality_evaluation", fake_evaluator)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "evaluate_answer_quality",
            "--run-live",
            "--run-semantic-eval",
            "--semantic-output",
            "semantic.json",
            "--case-ids",
            "case-1, case-2",
        ],
    )

    cli.main()

    assert captured == {
        "dry_run": False,
        "limit": None,
        "case_ids": ("case-1", "case-2"),
        "chunking_strategy": "original",
        "retrieval_limit": 10,
        "semantic_weight": 1.0,
        "bm25_weight": 1.0,
        "run_semantic_eval": True,
        "semantic_output_path": "semantic.json",
    }


def test_cli_forwards_explicit_empty_semantic_output(monkeypatch):
    captured = {}

    def fake_evaluator(**kwargs):
        captured.update(kwargs)

    monkeypatch.setattr(cli, "run_answer_quality_evaluation", fake_evaluator)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "evaluate_answer_quality",
            "--run-live",
            "--run-semantic-eval",
            "--semantic-output",
            "",
        ],
    )

    cli.main()

    assert captured["semantic_output_path"] == ""


def test_cli_converts_evaluation_errors_to_system_exit(monkeypatch):
    def fake_evaluator(**kwargs):
        raise cli.SemanticEvaluationError("judge failed")

    monkeypatch.setattr(cli, "run_answer_quality_evaluation", fake_evaluator)
    monkeypatch.setattr(
        sys,
        "argv",
        ["evaluate_answer_quality", "--run-live"],
    )

    with pytest.raises(SystemExit, match="Evaluation failed: judge failed"):
        cli.main()