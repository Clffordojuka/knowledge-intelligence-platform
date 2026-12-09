
import argparse

from app.evaluation.answer_quality_evaluator import (
    CHUNKING_STRATEGIES,
    AnswerQualityEvaluationError,
    run_answer_quality_evaluation,
)
from app.evaluation.semantic_judges.evaluator import (
    SemanticEvaluationError,
)

DEFAULT_RETRIEVAL_LIMIT = 10
DEFAULT_SEMANTIC_WEIGHT = 1.0
DEFAULT_BM25_WEIGHT = 1.0


def parse_arguments() -> argparse.Namespace:
    """Parse answer-quality evaluation command-line arguments."""

    parser = argparse.ArgumentParser(
        description=(
            "Evaluate RAG answer quality using the configured retrieval "
            "pipeline. Defaults to a safe dry run; live generation requires "
            "--run-live."
        )
    )

    parser.add_argument(
        "--run-live",
        action="store_true",
        help="Send live requests to the configured generation provider.",
    )

    parser.add_argument(
        "--chunking-strategy",
        choices=CHUNKING_STRATEGIES,
        default="original",
        help=(
            "Select the indexed document collection: original character "
            "chunks or existing section-aware experimental copies."
        ),
    )

    parser.add_argument(
        "--retrieval-limit",
        type=int,
        default=DEFAULT_RETRIEVAL_LIMIT,
        help=(
            "Number of fused retrieval results passed to context expansion. "
            "Defaults to 10. The current candidate limit is 20."
        ),
    )

    parser.add_argument(
        "--semantic-weight",
        type=float,
        default=DEFAULT_SEMANTIC_WEIGHT,
        help=(
            "Positive weight applied to semantic retrieval contributions "
            "during reciprocal rank fusion. Defaults to 1.0."
        ),
    )

    parser.add_argument(
        "--bm25-weight",
        type=float,
        default=DEFAULT_BM25_WEIGHT,
        help=(
            "Positive weight applied to BM25 retrieval contributions "
            "during reciprocal rank fusion. Defaults to 1.0."
        ),
    )

    parser.add_argument(
        "--limit",
        type=int,
        help="Evaluate only the first N cases in dataset order.",
    )

    parser.add_argument(
        "--case-ids",
        type=str,
        help="Comma-separated case IDs to evaluate.",
    )

    parser.add_argument(
        "--output",
        type=str,
        help="Optional output JSON path for a live evaluation report.",
    )

    parser.add_argument(
        "--run-semantic-eval",
        action="store_true",
        help=(
            "Run opt-in model-assisted semantic judging after the live "
            "deterministic benchmark. Requires --run-live."
        ),
    )

    parser.add_argument(
        "--semantic-output",
        type=str,
        help="Optional output JSON path for the separate semantic report.",
    )

    return parser.parse_args()


def main() -> None:
    """Run the requested answer-quality evaluation mode."""

    args = parse_arguments()

    if args.run_semantic_eval and not args.run_live:
        raise SystemExit("--run-semantic-eval requires --run-live.")

    if args.semantic_output and not args.run_semantic_eval:
        raise SystemExit(
            "--semantic-output requires --run-semantic-eval."
        )

    case_ids = None

    if args.case_ids:
        case_ids = tuple(
            case_id.strip()
            for case_id in args.case_ids.split(",")
            if case_id.strip()
        )

    kwargs = {
        "dry_run": not args.run_live,
        "limit": args.limit,
        "case_ids": case_ids,
        "chunking_strategy": args.chunking_strategy,
        "retrieval_limit": args.retrieval_limit,
        "semantic_weight": args.semantic_weight,
        "bm25_weight": args.bm25_weight,
        "run_semantic_eval": args.run_semantic_eval,
    }

    if args.output:
        kwargs["output_path"] = args.output

    if args.semantic_output is not None:
        kwargs["semantic_output_path"] = args.semantic_output

    try:
        run_answer_quality_evaluation(**kwargs)
    except (AnswerQualityEvaluationError, SemanticEvaluationError) as exc:
        raise SystemExit(f"Evaluation failed: {exc}") from exc


if __name__ == "__main__":
    main()