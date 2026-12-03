
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from statistics import mean, median
from time import perf_counter
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.database.models import Chunk, Document
from app.database.session import SessionLocal
from app.evaluation.answer_quality_dataset import (
    AnswerQualityCase,
    AnswerQualityDataset,
    load_answer_quality_dataset,
)
from app.evaluation.answer_quality_metrics import evaluate_answer_case
from app.generation.schemas import QuestionAnswerResponse
from app.main import app as fastapi_app

PROJECT_ROOT = Path(__file__).resolve().parents[2]
EVALUATION_DIR = PROJECT_ROOT / "data" / "evaluation"

RESULTS_PATH = EVALUATION_DIR / "answer_quality_results_v1.json"
SECTION_AWARE_RESULTS_PATH = (
    EVALUATION_DIR / "answer_quality_results_section_aware_v1.json"
)

CHUNKING_STRATEGIES = ("original", "section_aware")
SECTION_AWARE_FILENAME_PREFIX = "section_aware__"

ANSWER_QUALITY_METRIC_NAMES = (
    "required_fact_coverage",
    "lexical_fact_coverage",
    "source_precision",
    "source_recall",
    "evidence_coverage",
)


class AnswerQualityEvaluationError(Exception):
    """Raised when answer-quality evaluation cannot be completed."""


def select_cases(
    dataset: AnswerQualityDataset,
    *,
    limit: int | None = None,
    case_ids: tuple[str, ...] | None = None,
) -> tuple[AnswerQualityCase, ...]:
    """Select evaluation cases while preserving their dataset order."""

    if limit is not None and (
        isinstance(limit, bool) or not isinstance(limit, int) or limit < 1
    ):
        raise AnswerQualityEvaluationError("limit must be a positive integer.")

    if case_ids is not None:
        if not case_ids:
            raise AnswerQualityEvaluationError("case_ids cannot be empty.")

        if len(case_ids) != len(set(case_ids)):
            raise AnswerQualityEvaluationError("case_ids contains duplicates.")

        available_ids = {case.id for case in dataset.cases}
        unknown_ids = set(case_ids) - available_ids

        if unknown_ids:
            raise AnswerQualityEvaluationError(
                f"Unknown evaluation case IDs: {sorted(unknown_ids)}."
            )

        selected_ids = set(case_ids)
        selected_cases = tuple(
            case for case in dataset.cases if case.id in selected_ids
        )
    else:
        selected_cases = tuple(dataset.cases)

    if limit is not None:
        selected_cases = selected_cases[:limit]

    if not selected_cases:
        raise AnswerQualityEvaluationError(
            "The evaluation selection contains no cases."
        )

    return selected_cases


def build_source_filename_mapping(
    dataset: AnswerQualityDataset,
    *,
    chunking_strategy: str = "original",
) -> dict[str, str]:
    """
    Map actual indexed filenames to logical benchmark filenames.

    The mapping is used only for evaluation scoring. It never changes the
    filenames returned by the API or displayed in the evaluation report.
    """

    if chunking_strategy not in CHUNKING_STRATEGIES:
        raise AnswerQualityEvaluationError(
            "chunking_strategy must be 'original' or 'section_aware'."
        )

    if chunking_strategy == "original":
        return {
            filename: filename
            for filename in dataset.corpus_files
        }

    return {
        f"{SECTION_AWARE_FILENAME_PREFIX}{filename}": filename
        for filename in dataset.corpus_files
    }


def resolve_benchmark_documents(
    dataset: AnswerQualityDataset,
    *,
    chunking_strategy: str = "original",
) -> dict[str, UUID]:
    """
    Resolve benchmark filenames to already-indexed database documents.

    This function deliberately does not upload, reprocess, rename, or modify
    documents. The section-aware strategy resolves the existing experimental
    copies by their explicit filename prefix.
    """

    if chunking_strategy not in CHUNKING_STRATEGIES:
        raise AnswerQualityEvaluationError(
            "chunking_strategy must be 'original' or 'section_aware'."
        )

    document_ids: dict[str, UUID] = {}

    with SessionLocal() as db:
        for filename in dataset.corpus_files:
            if chunking_strategy == "original":
                corpus_path = EVALUATION_DIR / "corpus" / filename

                try:
                    content = corpus_path.read_bytes()
                except OSError as exc:
                    raise AnswerQualityEvaluationError(
                        f"Unable to read benchmark document: {filename}."
                    ) from exc

                content_hash = hashlib.sha256(content).hexdigest()

                document = db.scalar(
                    select(Document).where(Document.sha256 == content_hash)
                )

                if document is None:
                    raise AnswerQualityEvaluationError(
                        f"Benchmark document {filename!r} is not registered. "
                        "Index the answer-quality benchmark corpus before "
                        "running the evaluation."
                    )

                actual_filename = filename

            else:
                actual_filename = (
                    f"{SECTION_AWARE_FILENAME_PREFIX}{filename}"
                )

                matches = db.scalars(
                    select(Document).where(
                        Document.filename == actual_filename
                    )
                ).all()

                if not matches:
                    raise AnswerQualityEvaluationError(
                        f"Section-aware benchmark document "
                        f"{actual_filename!r} is not registered. "
                        "Run the section-aware ingestion experiment first."
                    )

                if len(matches) != 1:
                    raise AnswerQualityEvaluationError(
                        f"Expected exactly one section-aware document named "
                        f"{actual_filename!r}, found {len(matches)}. "
                        "Resolve the duplicate documents before evaluation."
                    )

                document = matches[0]

                chunk_count = db.scalar(
                    select(func.count(Chunk.id)).where(
                        Chunk.document_id == document.id
                    )
                )

                if not chunk_count:
                    raise AnswerQualityEvaluationError(
                        f"Section-aware benchmark document "
                        f"{actual_filename!r} has no persisted chunks."
                    )

            if (
                document.status != "completed"
                or document.indexing_status != "completed"
            ):
                raise AnswerQualityEvaluationError(
                    f"Benchmark document {actual_filename!r} exists but is "
                    "not fully processed and indexed."
                )

            document_ids[filename] = document.id

    if len(document_ids) != len(dataset.corpus_files):
        raise AnswerQualityEvaluationError(
            "Not all answer-quality benchmark documents were resolved."
        )

    return document_ids


def _summarize_scores(values: list[float]) -> dict:
    """Summarize available numeric quality scores with their denominator."""

    if not values:
        return {
            "mean": None,
            "count": 0,
        }

    return {
        "mean": round(mean(values), 6),
        "count": len(values),
    }


def _get_metric_value(metrics: dict, metric_name: str):
    """
    Retrieve a metric while supporting legacy and newer report names.

    Older test fixtures and reports may contain only
    required_fact_coverage. Newer results also expose lexical_fact_coverage.
    """

    if metric_name == "lexical_fact_coverage":
        return metrics.get(
            "lexical_fact_coverage",
            metrics.get("required_fact_coverage"),
        )

    return metrics.get(metric_name)


def _summarize_case_metrics(case_results: list[dict]) -> dict:
    """Aggregate deterministic metrics over assessable case results."""

    assessable = [
        result
        for result in case_results
        if result["metrics"]["behavior_correct"] is not None
    ]

    behavior_accuracy = (
        mean(
            result["metrics"]["behavior_correct"]
            for result in assessable
        )
        if assessable
        else None
    )

    metric_summaries = {}

    for metric_name in ANSWER_QUALITY_METRIC_NAMES:
        values = [
            _get_metric_value(result["metrics"], metric_name)
            for result in case_results
            if _get_metric_value(result["metrics"], metric_name) is not None
        ]

        metric_summaries[metric_name] = _summarize_scores(values)

    return {
        "case_count": len(case_results),
        "assessable_behavior_count": len(assessable),
        "unassessable_behavior_count": len(case_results) - len(assessable),
        "behavior_accuracy": (
            round(behavior_accuracy, 6)
            if behavior_accuracy is not None
            else None
        ),
        "quality_metrics": metric_summaries,
    }


def calculate_aggregate_metrics(case_results: list[dict]) -> dict:
    """Calculate overall and per-category answer-quality summaries."""

    if not case_results:
        raise AnswerQualityEvaluationError(
            "Cannot aggregate an empty evaluation result."
        )

    categories = sorted(
        {result["category"] for result in case_results}
    )

    by_category = {
        category: _summarize_case_metrics(
            [
                result
                for result in case_results
                if result["category"] == category
            ]
        )
        for category in categories
    }

    return {
        "overall": _summarize_case_metrics(case_results),
        "by_category": by_category,
    }


def _summarize_latency(latencies: list[float]) -> dict:
    """Summarize end-to-end API request latency in milliseconds."""

    if not latencies:
        return {
            "count": 0,
            "mean_ms": None,
            "median_ms": None,
            "min_ms": None,
            "max_ms": None,
        }

    return {
        "count": len(latencies),
        "mean_ms": round(mean(latencies), 3),
        "median_ms": round(median(latencies), 3),
        "min_ms": round(min(latencies), 3),
        "max_ms": round(max(latencies), 3),
    }


def _execute_case(
    client: TestClient,
    case: AnswerQualityCase,
    document_ids: list[UUID],
    source_filename_mapping: dict[str, str] | None = None,
) -> dict:
    """
    Submit one case through the public question-answer API.

    Actual citation filenames are retained in the response and report.
    A separate response copy uses logical benchmark filenames for scoring.
    """

    started_at = perf_counter()

    try:
        response = client.post(
            "/questions/ask",
            json={
                "question": case.question,
                "document_ids": [
                    str(document_id) for document_id in document_ids
                ],
            },
        )
    except Exception as exc:
        raise AnswerQualityEvaluationError(
            f"Evaluation request failed for case {case.id}: "
            f"{type(exc).__name__}: {exc}"
        ) from exc

    latency_ms = (perf_counter() - started_at) * 1000

    if response.status_code != 200:
        raise AnswerQualityEvaluationError(
            f"Evaluation request failed for case {case.id}: "
            f"HTTP {response.status_code} - {response.text}"
        )

    try:
        answer = QuestionAnswerResponse.model_validate(response.json())
    except (ValueError, TypeError) as exc:
        raise AnswerQualityEvaluationError(
            f"API returned an invalid response for case {case.id}."
        ) from exc

    scoring_answer = answer

    if source_filename_mapping:
        scoring_citations = [
            citation.model_copy(
                update={
                    "filename": source_filename_mapping.get(
                        citation.filename,
                        citation.filename,
                    )
                }
            )
            for citation in answer.citations
        ]

        scoring_answer = answer.model_copy(
            update={"citations": scoring_citations}
        )

    metrics = evaluate_answer_case(case, scoring_answer)

    return {
        "case_id": case.id,
        "category": case.category.value,
        "difficulty": case.difficulty.value,
        "expected_behavior": case.expected_behavior.value,
        "actual_status": answer.status,
        "latency_ms": round(latency_ms, 3),
        "answer": answer.answer,
        "citations": [
            {
                "citation_id": citation.citation_id,
                "filename": citation.filename,
                "logical_source_filename": (
                    source_filename_mapping.get(
                        citation.filename,
                        citation.filename,
                    )
                    if source_filename_mapping
                    else citation.filename
                ),
                "section_title": citation.section_title,
                "page_start": citation.page_start,
                "page_end": citation.page_end,
                "evidence": citation.evidence,
            }
            for citation in answer.citations
        ],
        "metrics": metrics.to_dict(),
    }


def build_evaluation_plan(
    *,
    dataset: AnswerQualityDataset,
    selected_cases: tuple[AnswerQualityCase, ...],
    document_ids: dict[str, UUID],
    chunking_strategy: str = "original",
) -> dict:
    """Build a dry-run plan without initializing the generation provider."""

    if chunking_strategy not in CHUNKING_STRATEGIES:
        raise AnswerQualityEvaluationError(
            "chunking_strategy must be 'original' or 'section_aware'."
        )

    behavior_counts = {}

    for case in selected_cases:
        behavior = case.expected_behavior.value
        behavior_counts[behavior] = behavior_counts.get(behavior, 0) + 1

    return {
        "dataset_name": dataset.dataset_name,
        "dataset_version": dataset.version,
        "chunking_strategy": chunking_strategy,
        "total_dataset_cases": len(dataset.cases),
        "selected_case_count": len(selected_cases),
        "selected_case_ids": [case.id for case in selected_cases],
        "behavior_counts": behavior_counts,
        "corpus_document_count": len(document_ids),
        "corpus_documents": {
            filename: str(document_id)
            for filename, document_id in document_ids.items()
        },
        "source_filename_mapping": build_source_filename_mapping(
            dataset,
            chunking_strategy=chunking_strategy,
        ),
        "live_requests": 0,
    }


def run_answer_quality_evaluation(
    *,
    dry_run: bool = True,
    limit: int | None = None,
    case_ids: tuple[str, ...] | None = None,
    output_path: Path | str | None = None,
    chunking_strategy: str = "original",
) -> dict:
    """
    Run answer-quality evaluation through the public FastAPI endpoint.

    Dry-run is the default and never initializes the generation provider.
    Live requests require an explicit dry_run=False argument.
    """

    if not isinstance(dry_run, bool):
        raise AnswerQualityEvaluationError("dry_run must be a boolean.")

    if chunking_strategy not in CHUNKING_STRATEGIES:
        raise AnswerQualityEvaluationError(
            "chunking_strategy must be 'original' or 'section_aware'."
        )

    dataset = load_answer_quality_dataset()
    selected_cases = select_cases(
        dataset,
        limit=limit,
        case_ids=case_ids,
    )

    if chunking_strategy == "original":
        document_ids = resolve_benchmark_documents(dataset)
    else:
        document_ids = resolve_benchmark_documents(
            dataset,
            chunking_strategy=chunking_strategy,
        )

    source_filename_mapping = build_source_filename_mapping(
        dataset,
        chunking_strategy=chunking_strategy,
    )

    plan = build_evaluation_plan(
        dataset=dataset,
        selected_cases=selected_cases,
        document_ids=document_ids,
        chunking_strategy=chunking_strategy,
    )

    if dry_run:
        print("\n" + "=" * 70)
        print("KNOWLEDGE INTELLIGENCE PLATFORM")
        print("ANSWER-QUALITY EVALUATION - DRY RUN")
        print("=" * 70)
        print(f"\nDataset: {dataset.dataset_name}")
        print(f"Version: {dataset.version}")
        print(f"Chunking strategy: {chunking_strategy}")
        print(f"Total dataset cases: {len(dataset.cases)}")
        print(f"Selected cases: {len(selected_cases)}")
        print(f"Indexed benchmark documents: {len(document_ids)}")

        print("\nSelected behavior counts:")
        for behavior, count in sorted(plan["behavior_counts"].items()):
            print(f"  {behavior}: {count}")

        print("\nBenchmark documents:")
        for filename, document_id in document_ids.items():
            print(f"  {filename}: {document_id}")

        print("\nDry run completed. No generation requests were sent.")
        print("To execute live evaluation, use the explicit --run-live flag.")

        return plan

    case_results = []
    latencies = []

    print("\n" + "=" * 70)
    print("KNOWLEDGE INTELLIGENCE PLATFORM")
    print("ANSWER-QUALITY EVALUATION - LIVE RUN")
    print("=" * 70)
    print(f"\nDataset: {dataset.dataset_name} v{dataset.version}")
    print(f"Chunking strategy: {chunking_strategy}")
    print(f"Cases selected: {len(selected_cases)}")
    print("Sending requests through POST /questions/ask")

    # One TestClient context initializes the application-scoped provider once.
    with TestClient(fastapi_app) as client:
        for index, case in enumerate(selected_cases, start=1):
            print(
                f"\nEvaluating case {index}/{len(selected_cases)}: {case.id}"
            )

            if chunking_strategy == "original":
                result = _execute_case(
                    client=client,
                    case=case,
                    document_ids=list(document_ids.values()),
                )
            else:
                result = _execute_case(
                    client=client,
                    case=case,
                    document_ids=list(document_ids.values()),
                    source_filename_mapping=source_filename_mapping,
                )

            case_results.append(result)
            latencies.append(result["latency_ms"])

            behavior_score = result["metrics"]["behavior_correct"]
            behavior_label = (
                "not assessable"
                if behavior_score is None
                else "correct"
                if behavior_score
                else "incorrect"
            )

            print(
                f"  Status: {result['actual_status']} | "
                f"Behavior: {behavior_label} | "
                f"Latency: {result['latency_ms']:.2f} ms"
            )

    report = {
        "experiment": {
            "name": "Answer-quality evaluation",
            "method": "Live requests through the public FastAPI endpoint",
            "dataset_name": dataset.dataset_name,
            "dataset_version": dataset.version,
            "chunking_strategy": chunking_strategy,
            "case_count": len(case_results),
            "corpus_document_count": len(document_ids),
            "generated_at": datetime.now(UTC).isoformat(),
            "quality_methodology": (
                "Deterministic lexical and structural measurements. "
                "Lexical fact coverage uses contiguous normalized phrase "
                "matching against the required facts. The legacy "
                "required_fact_coverage field contains the same score. "
                "Expected-source precision and recall use unique logical "
                "benchmark filenames. Evidence coverage checks normalized "
                "evidence phrases in citations from the corresponding "
                "logical benchmark file. For section-aware evaluation, "
                "actual experimental filenames are mapped to their original "
                "logical benchmark filenames for scoring only. Actual "
                "citation filenames remain unchanged in the report. These "
                "measurements are proxies and do not establish semantic "
                "faithfulness, factual correctness, or citation relevance."
            ),
            "metric_definitions": {
                "behavior_accuracy": (
                    "Proportion of assessable cases for which the API "
                    "returned the expected answer-versus-abstention behavior. "
                    "It does not measure answer content correctness."
                ),
                "lexical_fact_coverage": (
                    "Proportion of required facts whose normalized wording "
                    "appears as a contiguous phrase in the generated answer. "
                    "This does not detect paraphrases or establish semantic "
                    "equivalence."
                ),
                "required_fact_coverage": (
                    "Backward-compatible alias of lexical_fact_coverage."
                ),
                "source_precision": (
                    "Expected-source precision: unique cited logical "
                    "benchmark filenames that belong to the expected-source "
                    "set divided by all unique cited logical filenames."
                ),
                "source_recall": (
                    "Expected-source recall: unique expected logical "
                    "benchmark filenames cited divided by all expected "
                    "logical filenames."
                ),
                "evidence_coverage": (
                    "Proportion of expected evidence phrases found in "
                    "citation evidence from the corresponding logical "
                    "benchmark file."
                ),
                "unexpected_sources": (
                    "Cited logical filenames outside the expected-source "
                    "set. These are additional sources, not automatically "
                    "irrelevant or incorrect citations."
                ),
                "logical_source_filename": (
                    "The original benchmark filename used for scoring. "
                    "The filename field retains the actual indexed document "
                    "filename returned by the API."
                ),
            },
            "unimplemented_quality_dimensions": {
                "semantic_fact_coverage": (
                    "Not measured. Requires semantic assessment beyond "
                    "contiguous phrase matching."
                ),
                "faithfulness": (
                    "Not independently measured. Requires claim-level "
                    "verification against retrieved evidence."
                ),
                "citation_relevance": (
                    "Not measured. Additional cited sources are not "
                    "automatically considered irrelevant."
                ),
            },
            "clarification_handling": (
                "Clarification-required cases are not assessable because "
                "the current public response contract does not support a "
                "clarification status."
            ),
            "operational_measurements": (
                "Latency measures end-to-end POST /questions/ask wall-clock "
                "time. Token usage and API cost are not reported because "
                "the current public response contract does not expose them."
            ),
        },
        "corpus_documents": {
            filename: str(document_id)
            for filename, document_id in document_ids.items()
        },
        "source_filename_mapping": source_filename_mapping,
        "aggregate_metrics": calculate_aggregate_metrics(case_results),
        "operational_metrics": {
            "request_latency": _summarize_latency(latencies),
            "token_usage": None,
            "api_cost": None,
            "token_and_cost_note": (
                "Unavailable from the current public API response contract."
            ),
        },
        "case_results": case_results,
    }

    if output_path is None:
        destination = (
            RESULTS_PATH
            if chunking_strategy == "original"
            else SECTION_AWARE_RESULTS_PATH
        )
    else:
        destination = Path(output_path)

    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(report, indent=2),
        encoding="utf-8",
    )

    overall = report["aggregate_metrics"]["overall"]

    print("\n" + "=" * 70)
    print("ANSWER-QUALITY EVALUATION SUMMARY")
    print("=" * 70)
    print(f"Chunking strategy: {chunking_strategy}")
    print(f"Behavior accuracy: {overall['behavior_accuracy']}")
    print(
        "Assessable cases: "
        f"{overall['assessable_behavior_count']}"
    )
    print(
        "Not assessable: "
        f"{overall['unassessable_behavior_count']}"
    )

    for metric_name, summary in overall["quality_metrics"].items():
        print(
            f"{metric_name}: {summary['mean']} "
            f"(n={summary['count']})"
        )

    print(
        "Mean request latency: "
        f"{report['operational_metrics']['request_latency']['mean_ms']} ms"
    )
    print(f"\nResults saved to: {destination.resolve()}")

    return report