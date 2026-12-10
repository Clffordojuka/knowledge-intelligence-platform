import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.routes.documents import router as documents_router
from app.api.routes.questions import router as questions_router
from app.core.config import settings
from app.generation.dependencies import (
    close_generation_provider,
    create_generation_service,
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application-scoped generation provider resources."""

    generation_service, generation_provider = create_generation_service()

    app.state.generation_service = generation_service
    app.state.generation_provider = generation_provider

    try:
        yield
    finally:
        await close_generation_provider(generation_provider)


async def handle_unhandled_exception(
    request: Request,
    exception: Exception,
) -> JSONResponse:
    """Log safe diagnostic metadata and return a generic server error."""

    logger.error(
        ("Unhandled application error. method=%s path=%s exception_type=%s"),
        request.method,
        request.url.path,
        type(exception).__name__,
    )

    return JSONResponse(
        status_code=500,
        content={"detail": "An unexpected internal server error occurred."},
    )


app = FastAPI(
    title=settings.app_name,
    description="An AI-powered knowledge intelligence platform.",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_exception_handler(Exception, handle_unhandled_exception)

app.include_router(documents_router)
app.include_router(questions_router)


@app.get("/health", tags=["Health"])
def health_check():
    """Return the application health status."""

    return {
        "status": "ok",
        "service": settings.app_name,
        "environment": settings.environment,
    }
