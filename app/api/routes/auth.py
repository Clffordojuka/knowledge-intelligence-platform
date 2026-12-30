"""Local browser-session endpoints with safe, explicit credential transport."""

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect
from starlette.responses import JSONResponse, Response

from app.security.audit import (
    AuthAuditAction,
    AuthAuditReason,
    auth_audit_status,
    record_authentication_event,
)
from app.security.authentication import (
    AuthenticationUnavailableError,
    CSRFValidationError,
    InvalidCredentialsError,
    InvalidSessionError,
)
from app.security.http_auth import (
    AlreadyAuthenticatedError,
    AuthenticationRuntime,
    LoginBusyError,
    LoginRateLimitedError,
)
from app.security.http_policy import (
    CSRFRequestError,
    JSONContentTypeError,
    OriginRejectedError,
    SessionCookieError,
    clear_session_cookies,
    prevent_auth_caching,
    read_csrf_token,
    read_session_cookie,
    require_json_content_type,
    require_trusted_origin,
    set_session_cookies,
)
from app.security.identity import SessionPrincipal
from app.security.login_rate_store import LoginRateUnavailableError
from app.security.passwords import MAX_PASSWORD_LENGTH

router = APIRouter(prefix="/auth", tags=["Authentication"])
logger = logging.getLogger(__name__)
MAX_LOGIN_BODY_BYTES = 4096

_LOGIN_SCHEMA = {
    "requestBody": {
        "required": True,
        "content": {
            "application/json": {
                "schema": {
                    "type": "object",
                    "required": ["username", "password"],
                    "additionalProperties": False,
                    "properties": {
                        "username": {"type": "string", "maxLength": 64},
                        "password": {
                            "type": "string",
                            "format": "password",
                            "writeOnly": True,
                            "maxLength": MAX_PASSWORD_LENGTH,
                        },
                    },
                },
            },
        },
    },
}


class SessionIdentityResponse(BaseModel):
    """An allowlisted identity projection, never a serialized IssuedSession."""

    user_id: UUID
    username: str
    role: Literal["administrator", "contributor", "reader"]
    idle_expires_at: datetime
    absolute_expires_at: datetime


@dataclass(frozen=True, slots=True)
class _LoginCredentials:
    username: str = field(repr=False)
    password: str = field(repr=False)


class _LoginBodyError(ValueError):
    pass


class _LoginBodyTooLargeError(ValueError):
    pass


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise _LoginBodyError()
        result[key] = value
    return result


def _reject_nonfinite(_: str) -> None:
    raise _LoginBodyError()


async def _read_login_credentials(request: Request) -> _LoginCredentials:
    """Read a bounded UTF-8 body instead of exposing Pydantic input errors."""
    encoding = request.headers.getlist("content-encoding")
    if encoding and encoding != ["identity"]:
        raise _LoginBodyError()

    lengths = request.headers.getlist("content-length")
    if lengths:
        value = lengths[0]
        if len(lengths) != 1 or not value.isascii() or not value.isdecimal():
            raise _LoginBodyError()
        if len(value) > 10 or int(value) > MAX_LOGIN_BODY_BYTES:
            raise _LoginBodyTooLargeError()

    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_LOGIN_BODY_BYTES:
            raise _LoginBodyTooLargeError()
        body.extend(chunk)

    try:
        raw = json.loads(
            body.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_nonfinite,
        )
        if not isinstance(raw, dict) or set(raw) != {"username", "password"}:
            raise _LoginBodyError()
        username, password = raw["username"], raw["password"]
        if (
            not isinstance(username, str)
            or not isinstance(password, str)
            or len(username) > 64
            or len(password) > MAX_PASSWORD_LENGTH
        ):
            raise _LoginBodyError()
        # Reject lone surrogates without including input in the response.
        username.encode("utf-8")
        password.encode("utf-8")
    except (UnicodeError, ValueError, RecursionError):
        raise _LoginBodyError() from None

    return _LoginCredentials(username=username, password=password)


def _runtime(request: Request) -> AuthenticationRuntime | None:
    return getattr(request.app.state, "auth_runtime", None)


def _error(
    action: AuthAuditAction,
    reason: AuthAuditReason,
    detail: str,
    *,
    retry_after: int | None = None,
) -> JSONResponse:
    response = JSONResponse(
        status_code=auth_audit_status(reason), content={"detail": detail}
    )
    if retry_after is not None:
        response.headers["Retry-After"] = str(max(1, retry_after))
    prevent_auth_caching(response)
    record_authentication_event(action, reason)
    return response


def _unavailable(action: AuthAuditAction, reason: AuthAuditReason) -> JSONResponse:
    return _error(action, reason, "Authentication temporarily unavailable.")


def _unexpected(action: AuthAuditAction, exception: Exception) -> JSONResponse:
    # Preserve diagnosability without exception text, request body, or secrets.
    logger.error(
        "Authentication operation failed.",
        extra={
            "event": "authentication_operation_failed",
            "exception_type": type(exception).__name__,
        },
    )
    return _unavailable(action, AuthAuditReason.UNEXPECTED_FAILURE)


def _identity(principal: SessionPrincipal) -> JSONResponse:
    response = JSONResponse(
        content=SessionIdentityResponse(
            user_id=principal.user_id,
            username=principal.username,
            role=principal.role,
            idle_expires_at=principal.idle_expires_at,
            absolute_expires_at=principal.absolute_expires_at,
        ).model_dump(mode="json")
    )
    prevent_auth_caching(response)
    return response


@router.post(
    "/login",
    response_model=SessionIdentityResponse,
    openapi_extra=_LOGIN_SCHEMA,
)
async def login(request: Request) -> Response:
    action = AuthAuditAction.LOGIN
    runtime = _runtime(request)
    if runtime is None:
        return _unavailable(action, AuthAuditReason.RUNTIME_DISABLED)

    try:
        require_trusted_origin(request, runtime.policy)
        require_json_content_type(request)
        credentials = await _read_login_credentials(request)
        try:
            prior_token = read_session_cookie(request, runtime.policy)
        except SessionCookieError:
            prior_token = None

        issued = await run_in_threadpool(
            runtime.login,
            credentials.username,
            credentials.password,
            prior_token=prior_token,
        )
        response = _identity(issued.principal)
        set_session_cookies(response, runtime.policy, issued)
        record_authentication_event(
            action, AuthAuditReason.AUTHENTICATED,
            actor_user_id=issued.principal.user_id,
        )
        return response
    except OriginRejectedError:
        return _error(
            action, AuthAuditReason.ORIGIN_REJECTED, "Request origin is not trusted."
        )
    except JSONContentTypeError:
        return _error(
            action, AuthAuditReason.CONTENT_TYPE_REJECTED,
            "Request must use application/json.",
        )
    except _LoginBodyTooLargeError:
        return _error(
            action, AuthAuditReason.BODY_TOO_LARGE, "Login request is too large."
        )
    except (_LoginBodyError, ClientDisconnect):
        return _error(action, AuthAuditReason.INVALID_REQUEST, "Invalid login request.")
    except InvalidCredentialsError:
        return _error(
            action, AuthAuditReason.INVALID_CREDENTIALS, "Invalid username or password."
        )
    except AlreadyAuthenticatedError:
        return _error(
            action, AuthAuditReason.ALREADY_AUTHENTICATED,
            "Sign out before signing in again.",
        )
    except LoginBusyError:
        return _error(
            action, AuthAuditReason.LOGIN_BUSY, "Login temporarily limited.",
            retry_after=1,
        )
    except LoginRateLimitedError as exc:
        return _error(
            action, AuthAuditReason.RATE_LIMITED, "Login temporarily limited.",
            retry_after=exc.retry_after_seconds,
        )
    except AuthenticationUnavailableError:
        return _unavailable(action, AuthAuditReason.AUTH_STORE_UNAVAILABLE)
    except LoginRateUnavailableError:
        return _unavailable(action, AuthAuditReason.RATE_STORE_UNAVAILABLE)
    except Exception as exc:
        return _unexpected(action, exc)


@router.get("/me", response_model=SessionIdentityResponse)
def me(request: Request) -> Response:
    action = AuthAuditAction.CURRENT_SESSION
    runtime = _runtime(request)
    if runtime is None:
        return _unavailable(action, AuthAuditReason.RUNTIME_DISABLED)

    try:
        token = read_session_cookie(request, runtime.policy)
        principal = runtime.service.authenticate_session(token)
        response = _identity(principal)
        record_authentication_event(
            action, AuthAuditReason.SESSION_VERIFIED, actor_user_id=principal.user_id
        )
        return response
    except (SessionCookieError, InvalidSessionError):
        # Do not clear cookies on a safe GET; a cross-site navigation could
        # otherwise trigger cookie deletion when SameSite omits the cookie.
        return _error(
            action, AuthAuditReason.INVALID_SESSION, "Authentication required."
        )
    except AuthenticationUnavailableError:
        return _unavailable(action, AuthAuditReason.AUTH_STORE_UNAVAILABLE)
    except Exception as exc:
        return _unexpected(action, exc)


@router.post("/logout", status_code=204, response_class=Response)
def logout(request: Request) -> Response:
    action = AuthAuditAction.LOGOUT
    runtime = _runtime(request)
    if runtime is None:
        return _unavailable(action, AuthAuditReason.RUNTIME_DISABLED)

    try:
        require_trusted_origin(request, runtime.policy)
        token = read_session_cookie(request, runtime.policy)
        csrf = read_csrf_token(request, runtime.policy)
        # The service verifies the session-bound digest AND revokes in one
        # transaction. A matching cookie/header alone is never authorization.
        principal = runtime.service.logout(token, csrf)
        response = Response(status_code=204)
        clear_session_cookies(response, runtime.policy)
        record_authentication_event(
            action, AuthAuditReason.SESSION_REVOKED, actor_user_id=principal.user_id
        )
        return response
    except OriginRejectedError:
        return _error(
            action, AuthAuditReason.ORIGIN_REJECTED, "Request origin is not trusted."
        )
    except (SessionCookieError, InvalidSessionError):
        return _error(
            action, AuthAuditReason.INVALID_SESSION, "Authentication required."
        )
    except CSRFRequestError:
        return _error(
            action, AuthAuditReason.CSRF_TRANSPORT_REJECTED, "CSRF validation failed."
        )
    except CSRFValidationError:
        return _error(
            action, AuthAuditReason.CSRF_SESSION_REJECTED, "CSRF validation failed."
        )
    except AuthenticationUnavailableError:
        return _unavailable(action, AuthAuditReason.AUTH_STORE_UNAVAILABLE)
    except Exception as exc:
        return _unexpected(action, exc)
