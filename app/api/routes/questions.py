
from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import get_rag_service
from app.api.schemas.questions import QuestionRequest
from app.generation.rag_service import RAGService, RAGServiceError
from app.generation.schemas import QuestionAnswerResponse

router = APIRouter(
    prefix="/questions",
    tags=["Questions"],
)


@router.post(
    "/ask",
    response_model=QuestionAnswerResponse,
    status_code=status.HTTP_200_OK,
)
async def ask_question(
    request: QuestionRequest,
    rag_service: RAGService = Depends(get_rag_service),
) -> QuestionAnswerResponse:
    """Answer a question using evidence from uploaded documents."""

    try:
        return await rag_service.answer(
            request.question,
            document_id=request.document_id,
            document_ids=request.document_ids,
        )

    except RAGServiceError as exc:
        if exc.stage == "provider_unavailable":
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    "Question answering is not configured "
                    "with a generation provider."
                ),
            ) from exc

        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=(
                "The question-answering service could not "
                "complete the request."
            ),
        ) from exc
