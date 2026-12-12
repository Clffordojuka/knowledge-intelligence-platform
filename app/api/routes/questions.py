import logging

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import get_rag_service
from app.api.schemas.questions import QuestionRequest
from app.generation.rag_service import RAGService, RAGServiceError
from app.generation.schemas import QuestionAnswerResponse

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/questions",
    tags=["Questions"],
)


def _get_exception_chain(
    exception: BaseException,
) -> list[BaseException]:
    """Return the chained exceptions without exposing their messages."""

    chain: list[BaseException] = []
    current: BaseException | None = exception

    while current is not None:
        chain.append(current)
        current = current.__cause__ or current.__context__

    return chain


def _log_rag_failure(exception: RAGServiceError) -> None:
    """Log safe structured metadata for a failed RAG request."""

    chain = _get_exception_chain(exception)

    exception_types = " -> ".join(
        type(error).__name__ for error in chain
    )

    provider_error = next(
        (
            error
            for error in chain
            if hasattr(error, "request_id")
            or hasattr(error, "error_code")
        ),
        None,
    )

    provider_status_code = getattr(
        provider_error,
        "status_code",
        None,
    )

    provider_request_id = getattr(
        provider_error,
        "request_id",
        None,
    )

    provider_error_code = getattr(
        provider_error,
        "error_code",
        None,
    )

    logger.error(
        "Question answering failed.",
        extra={
            "event": "question_answering_failed",
            "stage": exception.stage,
            "exception_type": type(exception).__name__,
            "exception_chain": exception_types,
            "provider_status_code": provider_status_code,
            "provider_request_id": provider_request_id,
            "provider_error_code": provider_error_code,
        },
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
        _log_rag_failure(exc)

        if exc.stage == "provider_unavailable":
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    "Question answering is not configured with a generation provider."
                ),
            ) from exc

        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=(
                "The question-answering service could not complete the request."
            ),
        ) from exc