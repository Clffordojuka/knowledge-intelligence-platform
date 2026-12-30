
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.routes.analytics import router as analytics_router
from app.api.routes.auth import router as auth_router
from app.api.routes.documents import router as documents_router
from app.api.routes.health import router as health_router
from app.api.routes.questions import router as questions_router
from app.core.config import settings
from app.core.logging import configure_logging
from app.core.request_context import RequestCorrelationMiddleware
from app.generation.dependencies import (
    close_generation_provider,
    create_generation_service,
)
from app.security.application_boundary import (
    ApplicationBoundaryMiddleware,
    guarded_route_inventory,
    register_guarded_router,
)
from app.security.http_auth import create_auth_runtime
from app.security.request_authorization import AuthorizedAPIRoute

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application-scoped generation provider resources."""

    configure_logging()

    logger.info(
        "Application startup initiated.",
        extra={
            "event": "application_startup",
            "service": settings.app_name,
            "environment": settings.environment,
        },
    )

    app.state.auth_runtime = create_auth_runtime(environment=settings.environment)

    generation_service, generation_provider = create_generation_service()

    app.state.generation_service = generation_service
    app.state.generation_provider = generation_provider

    logger.info(
        "Application startup completed.",
        extra={
            "event": "application_started",
            "service": settings.app_name,
            "environment": settings.environment,
        },
    )

    try:
        yield
    finally:
        app.state.auth_runtime = None
        try:
            await close_generation_provider(generation_provider)
        except Exception as exception:
            logger.error(
                "Application shutdown encountered an error.",
                extra={
                    "event": "application_shutdown_failed",
                    "service": settings.app_name,
                    "exception_type": type(exception).__name__,
                },
            )
            raise
        else:
            logger.info(
                "Application shutdown completed.",
                extra={
                    "event": "application_stopped",
                    "service": settings.app_name,
                },
            )


async def handle_unhandled_exception(
    request: Request,
    exception: Exception,
) -> JSONResponse:
    """Log safe diagnostic metadata and return a generic server error."""

    correlation_id = getattr(request.state, "correlation_id", None)

    logger.error(
        "Unhandled application error. method=%s path=%s exception_type=%s",
        request.method,
        request.url.path,
        type(exception).__name__,
        extra={
            "event": "unhandled_application_error",
            "method": request.method,
            "path": request.url.path,
            "exception_type": type(exception).__name__,
            "correlation_id": correlation_id,
        },
    )

    response_headers = {"Cache-Control": "no-store"}
    if correlation_id is not None:
        response_headers["X-Correlation-ID"] = correlation_id

    return JSONResponse(
        status_code=500,
        content={"detail": "An unexpected internal server error occurred."},
        headers=response_headers,
    )


app = FastAPI(
    title=settings.app_name,
    description="An AI-powered knowledge intelligence platform.",
    version="0.1.0",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    redirect_slashes=False,
)

app.router.route_class = AuthorizedAPIRoute
app.add_middleware(ApplicationBoundaryMiddleware)
app.add_middleware(RequestCorrelationMiddleware)

app.add_exception_handler(Exception, handle_unhandled_exception)

register_guarded_router(app, auth_router)
register_guarded_router(app, documents_router)
register_guarded_router(app, questions_router)
register_guarded_router(app, health_router)
register_guarded_router(app, analytics_router)


@app.get("/health", tags=["Health"])
def health_check():
    """Return the application health status."""

    return {"status": "ok"}


# Reject insecure route composition at import as well as request time.
guarded_route_inventory(app)
