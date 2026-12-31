"""Explicit upload destination and pre-body permission checks."""

from uuid import UUID

from fastapi import HTTPException, Request
from sqlalchemy.exc import SQLAlchemyError

from app.database.session import SessionLocal
from app.security.document_access import (
    DocumentAccessService,
    DocumentAccessUnavailableError,
)
from app.security.identity import SessionPrincipal


def destination_group(request: Request) -> UUID:
    """Require one unambiguous group UUID in the query string."""
    values = request.query_params.getlist("group_id")
    if len(values) == 1 and set(request.query_params.keys()) == {"group_id"}:
        try:
            return UUID(values[0])
        except ValueError:
            pass
    raise HTTPException(
        status_code=400,
        detail="Exactly one valid group_id is required.",
        headers={"Cache-Control": "no-store"},
    )


def preflight_upload(principal: SessionPrincipal, group_id: UUID) -> None:
    """Use a short independent transaction before multipart parsing."""
    try:
        with SessionLocal() as db:
            DocumentAccessService(db, principal).require_group_write(group_id)
    except SQLAlchemyError:
        raise DocumentAccessUnavailableError() from None
