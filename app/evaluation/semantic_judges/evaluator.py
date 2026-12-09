import asyncio
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from app.core.config import Settings, settings
from app.evaluation.answer_quality_dataset import (
    AnswerQualityCase,
    AnswerQualityDataset,
)
from app.evaluation.semantic_judges.base import (
    SemanticJudge,
    SemanticJudgeCitation,
    SemanticJudgeRequest,
)
from app.evaluation.semantic_judges.dependencies import (
    create_semantic_judge,
)


class SemanticEvaluationError(RuntimeError):
    """Raised when semantic answer-quality evaluation cannot be completed."""

def build_semantic_judge_request(
    case: AnswerQualityCase,
    result: dict,
) -> SemanticJudgeRequest:
    """Build a judge request from one case and its actual API response."""

    citations = tuple(
        SemanticJudgeCitation(
            citation_id=citation["citation_id"],
            filename=citation["filename"],
            evidence=citation["evidence"],
            section_title=citation.get("section_title"),
            page_start=citation.get("page_start"),
            page_end=citation.get("page_end"),
        )
        for citation in result["citations"]
    )

    return SemanticJudgeRequest(
        question=case.question,
        expected_behavior=case.expected_behavior,
        required_facts=tuple(case.required_facts),
        answer=result["answer"],
        answer_status=result["actual_status"],
        citations=citations,
    )

def _status_counts(items: list[dict]) -> dict[str, int]:
    """Count assessment statuses without discarding uncertain outcomes."""

    return dict(sorted(Counter(
        item["status"] for item in items
    ).items()))

def _build_aggregate_assessments(case_results: list[dict]) -> dict:
    """Summarize semantic assessment status distributions."""

    facts = [
        item
        for case in case_results
        for item in case["assessment"]["fact_assessments"]
    ]
    claims = [
        item
        for case in case_results
        for item in case["assessment"]["claim_assessments"]
    ]
    citations = [
        item
        for case in case_results
        for item in case["assessment"]["citation_assessments"]
    ]

    scope = [
        case["assessment"]["scope_assessment"]["status"]
        for case in case_results
    ]
    abstention = [
        case["assessment"]["abstention_assessment"]["status"]
        for case in case_results
    ]

    return {
        "case_count": len(case_results),
        "fact_assessments": {
            "count": len(facts),
            "status_counts": _status_counts(facts),
        },
        "claim_assessments": {
            "count": len(claims),
            "status_counts": _status_counts(claims),
        },
        "citation_assessments": {
            "count": len(citations),
            "status_counts": _status_counts(citations),
        },
        "scope_assessments": {
            "count": len(scope),
            "status_counts": dict(sorted(Counter(scope).items())),
        },
        "abstention_assessments": {
            "count": len(abstention),
            "status_counts": dict(sorted(Counter(abstention).items())),
        },
    }

async def _assess_cases(
    *,
    judge: SemanticJudge,
    selected_cases: tuple[AnswerQualityCase, ...],
    live_results: list[dict],
) -> list[dict]:
    """Assess each generated answer independently."""

    cases_by_id = {case.id: case for case in selected_cases}
    results_by_id = {result["case_id"]: result for result in live_results}

    if len(results_by_id) != len(live_results):
        raise SemanticEvaluationError(
            "Live evaluation contains duplicate case IDs."
        )

    if set(cases_by_id) != set(results_by_id):
        raise SemanticEvaluationError(
            "Semantic evaluation cases do not match live evaluation results."
        )

    assessments = []

    for case in selected_cases:
        live_result = results_by_id[case.id]
        request = build_semantic_judge_request(case, live_result)

        try:
            assessment = await judge.assess(request)
        except Exception as exc:
            raise SemanticEvaluationError(
                f"Semantic assessment failed for case {case.id}: {exc}"
            ) from exc

        assessments.append(
            {
                "case_id": case.id,
                "expected_behavior": case.expected_behavior.value,
                "actual_status": live_result["actual_status"],
                "assessment": assessment.model_dump(mode="json"),
            }
        )

    return assessments

def run_semantic_answer_quality_evaluation(
    *,
    dataset: AnswerQualityDataset,
    selected_cases: tuple[AnswerQualityCase, ...],
    live_results: list[dict],
    output_path: Path | str,
    config: Settings = settings,
    judge: SemanticJudge | None = None,
) -> dict:
    """Run opt-in semantic evaluation and write a separate JSON report."""

    destination = Path(output_path)

    if destination.exists():
        raise SemanticEvaluationError(
            f"Semantic report already exists; refusing to overwrite: "
            f"{destination}"
        )

    if not selected_cases:
        raise SemanticEvaluationError(
            "Semantic evaluation requires at least one selected case."
        )

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        pass
    else:
        raise SemanticEvaluationError(
            "Semantic evaluation requires a synchronous execution context."
        )

    if judge is None:
        judge = create_semantic_judge(config)

    async def execute() -> list[dict]:
        try:
            return await _assess_cases(
                judge=judge,
                selected_cases=selected_cases,
                live_results=live_results,
            )
        finally:
            await judge.close()

    case_results = asyncio.run(execute())
    report = {
        "experiment": {
            "name": "Semantic answer-quality evaluation",
            "method": (
                "Independent model-assisted assessment of each generated "
                "answer against its required facts and returned citation "
                "evidence."
            ),
            "dataset_name": dataset.dataset_name,
            "dataset_version": dataset.version,
            "case_count": len(case_results),
            "model": config.evaluation_model or config.openai_model,
            "generated_at": datetime.now(UTC).isoformat(),
            "evidence_boundary": (
                "The judge receives only the question, expected behavior, "
                "required facts, generated answer, actual API answer status, "
                "and evidence attached to citations returned by the API. "
                "It does not receive hidden retrieval results, other cases, "
                "or manual baseline assessments."
            ),
            "limitations": (
                "Model-assisted judgments are evaluations, not ground-truth "
                "proofs. Uncertain outcomes and rationales are retained."
            ),
        },
        "aggregate_assessments": _build_aggregate_assessments(case_results),
        "case_results": case_results,
    }

    destination.parent.mkdir(parents=True, exist_ok=True)

    try:
        with destination.open("x", encoding="utf-8") as output_file:
            json.dump(report, output_file, indent=2)
            output_file.write("\n")
    except FileExistsError as exc:
        raise SemanticEvaluationError(
            f"Semantic report already exists; refusing to overwrite: "
            f"{destination}"
        ) from exc

    return report