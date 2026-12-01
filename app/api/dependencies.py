
from fastapi import Depends
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.generation.dependencies import get_generation_service
from app.generation.rag_service import RAGService


def get_rag_service(
    db: Session = Depends(get_db),
) -> RAGService:
    """Construct the RAG service when the endpoint executes."""

    return RAGService(
        db=db,
        generation_service=get_generation_service(),
    )
