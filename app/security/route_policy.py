"""Explicit endpoint policy; classification never grants document access."""

from enum import StrEnum
from types import MappingProxyType

from app.security.identity import ACCOUNT_ROLES


class EndpointAccess(StrEnum):
    PUBLIC_LIVENESS = "public_liveness"
    AUTH_ENDPOINT = "auth_endpoint"
    ADMIN_OPERATION = "admin_operation"
    DOCUMENT_READ = "document_read"
    DOCUMENT_UPLOAD = "document_upload"
    DOCUMENT_REINDEX = "document_reindex"
    DOCUMENT_WRITE = "document_write"
    QUESTION_ANSWER = "question_answer"
    ANALYTICS = "analytics"
    DISABLED = "disabled"


# Keys are server-resolved route templates, not client-supplied path patterns.
# Framework documentation is intentionally disabled at the enforcement boundary.
ENDPOINT_POLICIES = MappingProxyType({
    ("GET", "/health"): EndpointAccess.PUBLIC_LIVENESS,
    ("POST", "/auth/login"): EndpointAccess.AUTH_ENDPOINT,
    ("GET", "/auth/me"): EndpointAccess.AUTH_ENDPOINT,
    ("POST", "/auth/logout"): EndpointAccess.AUTH_ENDPOINT,
    ("GET", "/health/ready"): EndpointAccess.ADMIN_OPERATION,
    ("GET", "/documents"): EndpointAccess.DOCUMENT_READ,
    ("GET", "/documents/{document_id}"): EndpointAccess.DOCUMENT_READ,
    ("POST", "/documents"): EndpointAccess.DOCUMENT_UPLOAD,
    ("POST", "/documents/{document_id}/index"): EndpointAccess.DOCUMENT_REINDEX,
    ("POST", "/questions/ask"): EndpointAccess.QUESTION_ANSWER,
    ("GET", "/analytics/reports"): EndpointAccess.ANALYTICS,
    ("GET", "/analytics/reports/{report_id}"): EndpointAccess.ANALYTICS,
    **{
        (method, path): EndpointAccess.DISABLED
        for method in ("GET", "HEAD")
        for path in ("/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json")
    },
})


def classify_endpoint(method: str, route_template: str) -> EndpointAccess:
    """Deny undeclared methods, routes, and framework endpoints."""
    return ENDPOINT_POLICIES.get(
        (method, route_template), EndpointAccess.DISABLED
    )


def permits_platform_operation(access: EndpointAccess, role: str) -> bool:
    """Admit only implemented operations; resource authorization is separate.

    Document reads require scoped database queries in the document handlers.
    Uploads and reindexing require contributor admission and live write grants.
    Question generation and analytics remain closed for every role.
    """
    if access == EndpointAccess.ADMIN_OPERATION:
        return role == "administrator"
    if access == EndpointAccess.DOCUMENT_READ:
        return isinstance(role, str) and role in ACCOUNT_ROLES
    if access in (EndpointAccess.DOCUMENT_UPLOAD, EndpointAccess.DOCUMENT_REINDEX):
        return role == "contributor"
    return False
