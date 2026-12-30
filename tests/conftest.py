"""Shared test fixtures; no authorization bypass in the production app."""

import pytest


@pytest.fixture(scope="session")
def contract_application_factory():
    """Create an in-process handler contract app, never a served application.

    These lower-level tests preserve existing business assertions while
    document/analytics policy remains closed. They do not exercise the
    production authorization boundary; separate security tests do that.
    """
    from fastapi import FastAPI

    from app.core.request_context import RequestCorrelationMiddleware
    from app.main import handle_unhandled_exception, lifespan

    def create(*routers):
        application = FastAPI(
            lifespan=lifespan,
            docs_url=None,
            redoc_url=None,
            openapi_url=None,
            redirect_slashes=False,
        )
        application.add_middleware(RequestCorrelationMiddleware)
        application.add_exception_handler(Exception, handle_unhandled_exception)
        for router in routers:
            application.include_router(router)
        return application

    return create
