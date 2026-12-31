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


@pytest.fixture(scope="session")
def upload_identity_factory():
    """Provision a synthetic contributor and write membership in a test DB."""
    from uuid import uuid4

    from sqlalchemy.orm import sessionmaker

    from app.database.models import AccessGroup, GroupMembership, UserAccount
    from app.security.authentication import AuthenticationService
    from app.security.config import AuthSettings
    from app.security.passwords import hash_password

    password = "synthetic upload acceptance passphrase"
    encoded = hash_password(password)

    def create(db):
        group_id, user_id = uuid4(), uuid4()
        username = f"test-upload-{user_id.hex}"
        db.add(
            AccessGroup(
                id=group_id, slug=f"test-{group_id.hex}",
                display_name="Synthetic upload group", is_active=True,
            )
        )
        db.add(
            UserAccount(
                id=user_id, username=username, password_hash=encoded,
                role="contributor", is_active=True,
            )
        )
        db.flush()
        db.add(
            GroupMembership(group_id=group_id, user_id=user_id, access_level="write")
        )
        db.commit()
        service = AuthenticationService(
            sessionmaker(bind=db.bind), AuthSettings(_env_file=None)
        )
        return group_id, service.login(username, password).principal

    return create
