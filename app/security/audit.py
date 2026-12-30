"""Content-minimized authentication event hooks for structured logging.

These are operational security events, not yet a durable or tamper-evident
audit ledger. Only server-defined codes and verified identity IDs are accepted.
"""

import logging
from enum import StrEnum
from uuid import UUID

from app.core.request_context import get_correlation_id

logger = logging.getLogger(__name__)
# Do not silently lose successful authentication events due to the root
# logger's default WARNING level. Handler/sink configuration is still required.
logger.setLevel(logging.INFO)


class AuthAuditAction(StrEnum):
    LOGIN = "login"
    CURRENT_SESSION = "current_session"
    LOGOUT = "logout"


class AuthAuditReason(StrEnum):
    AUTHENTICATED = "authenticated"
    SESSION_VERIFIED = "session_verified"
    SESSION_REVOKED = "session_revoked"
    RUNTIME_DISABLED = "runtime_disabled"
    ORIGIN_REJECTED = "origin_rejected"
    CONTENT_TYPE_REJECTED = "content_type_rejected"
    BODY_TOO_LARGE = "body_too_large"
    INVALID_REQUEST = "invalid_request"
    INVALID_CREDENTIALS = "invalid_credentials"
    ALREADY_AUTHENTICATED = "already_authenticated"
    LOGIN_BUSY = "login_capacity_exhausted"
    RATE_LIMITED = "login_rate_limited"
    AUTH_STORE_UNAVAILABLE = "auth_store_unavailable"
    RATE_STORE_UNAVAILABLE = "rate_store_unavailable"
    UNEXPECTED_FAILURE = "unexpected_failure"
    INVALID_SESSION = "invalid_session"
    CSRF_TRANSPORT_REJECTED = "csrf_transport_rejected"
    CSRF_SESSION_REJECTED = "csrf_session_rejected"


_STATUS = {
    AuthAuditReason.AUTHENTICATED: 200,
    AuthAuditReason.SESSION_VERIFIED: 200,
    AuthAuditReason.SESSION_REVOKED: 204,
    AuthAuditReason.RUNTIME_DISABLED: 503,
    AuthAuditReason.ORIGIN_REJECTED: 403,
    AuthAuditReason.CONTENT_TYPE_REJECTED: 415,
    AuthAuditReason.BODY_TOO_LARGE: 413,
    AuthAuditReason.INVALID_REQUEST: 400,
    AuthAuditReason.INVALID_CREDENTIALS: 401,
    AuthAuditReason.ALREADY_AUTHENTICATED: 409,
    AuthAuditReason.LOGIN_BUSY: 429,
    AuthAuditReason.RATE_LIMITED: 429,
    AuthAuditReason.AUTH_STORE_UNAVAILABLE: 503,
    AuthAuditReason.RATE_STORE_UNAVAILABLE: 503,
    AuthAuditReason.UNEXPECTED_FAILURE: 503,
    AuthAuditReason.INVALID_SESSION: 401,
    AuthAuditReason.CSRF_TRANSPORT_REJECTED: 403,
    AuthAuditReason.CSRF_SESSION_REJECTED: 403,
}

_SUCCESS = {
    AuthAuditAction.LOGIN: AuthAuditReason.AUTHENTICATED,
    AuthAuditAction.CURRENT_SESSION: AuthAuditReason.SESSION_VERIFIED,
    AuthAuditAction.LOGOUT: AuthAuditReason.SESSION_REVOKED,
}


def auth_audit_status(reason: AuthAuditReason) -> int:
    if not isinstance(reason, AuthAuditReason):
        raise ValueError("Authentication audit reason must be a defined code.")
    return _STATUS[reason]


def record_authentication_event(
    action: AuthAuditAction,
    reason: AuthAuditReason,
    *,
    actor_user_id: UUID | None = None,
) -> None:
    """Record a completed outcome; never accept request or exception content."""
    if not isinstance(action, AuthAuditAction):
        raise ValueError("Authentication audit action must be a defined code.")
    status = auth_audit_status(reason)
    success = status < 300

    if success:
        if reason != _SUCCESS[action] or not isinstance(actor_user_id, UUID):
            raise ValueError(
                "Successful authentication audit requires verified identity."
            )
    elif actor_user_id is not None:
        # Do not attach an identity inferred from a submitted username/cookie.
        raise ValueError("Rejected authentication events cannot claim an actor.")

    outcome = "success" if success else "unavailable" if status >= 500 else "rejected"
    fields = {
        "event": "authentication_audit",
        "security_action": action.value,
        "reason_code": reason.value,
        "outcome": outcome,
        "status": status,
    }
    if actor_user_id is not None:
        fields["actor_user_id"] = str(actor_user_id)

    # Capture the correlation value at event emission, not at delayed
    # formatting time. Never read arbitrary request headers in this module.
    correlation_id = get_correlation_id()
    if correlation_id is not None:
        fields["correlation_id"] = correlation_id

    level = logging.INFO
    if status >= 500 and reason != AuthAuditReason.RUNTIME_DISABLED:
        level = logging.ERROR
    elif status in {403, 429} or reason == AuthAuditReason.INVALID_CREDENTIALS:
        level = logging.WARNING

    logger.log(level, "Authentication security event.", extra=fields)
