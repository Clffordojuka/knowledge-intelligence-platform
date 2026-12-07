
from pathlib import Path

from fastapi import Depends
from sqlalchemy.orm import Session

from app.api.dependencies import get_rag_service
from app.database.dependencies import get_db
from app.evaluation.answer_quality_evaluator import (
    run_answer_quality_evaluation,
)
from app.generation.dependencies import get_generation_service
from app.generation.rag_service import RAGService
from app.generation.service import GenerationService
from app.main import app
from app.retrieval.pipeline import RetrievalPipelineConfig

RETRIEVAL_CONFIG = RetrievalPipelineConfig(
    retrieval_limit=15,
    candidate_limit=40,
    rerank=False,
    context_selection_enabled=True,
    selection_max_context_chars=8000,
)

OUTPUT_PATH = Path(
    "data/evaluation/"
    "answer_quality_results_section_aware_context_selection_"
    "aq016_aq017_v1.json"
)


def get_experimental_rag_service(
    db: Session = Depends(get_db),
    generation_service: GenerationService = Depends(
        get_generation_service
    ),
) -> RAGService:
    """Construct an RAG service with experimental context selection."""
    return RAGService(
        db=db,
        generation_service=generation_service,
        pipeline_config=RETRIEVAL_CONFIG,
    )


def main() -> None:
    previous_overrides = app.dependency_overrides.copy()

    try:
        app.dependency_overrides[get_rag_service] = (
            get_experimental_rag_service
        )

        run_answer_quality_evaluation(
            dry_run=False,
            case_ids=("aq016", "aq017"),
            output_path=OUTPUT_PATH,
            chunking_strategy="section_aware",
        )
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)


if __name__ == "__main__":
    main()