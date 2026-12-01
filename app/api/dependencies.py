
from fastapi import Depends
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.generation.dependencies import get_generation_service
from app.generation.rag_service import RAGService
from app.generation.service import GenerationService


def get_rag_service(
    db: Session = Depends(get_db),
    generation_service: GenerationService = Depends(get_generation_service),
) -> RAGService:
    """Construct the RAG service using the shared generation service."""

    return RAGService(
        db=db,
        generation_service=generation_service,
    )
