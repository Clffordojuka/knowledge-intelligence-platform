"""Pre-handler authorization for explicitly guarded FastAPI routes.

Production composition requires AuthorizedAPIRoute for every operation
and disables built-in documentation routes.
"""

from collections.abc import Awaitable, Callable

from fastapi import HTTPException, Request
from fastapi.routing import APIRoute
from starlette.concurrency import run_in_threadpool
from starlette.responses import Response

from app.security.authentication import (
    AuthenticationUnavailableError,
    CSRFValidationError,
    InvalidSessionError,
)
from app.security.document_access import (
    DocumentAccessDeniedError,
    DocumentAccessUnavailableError,
)
from app.security.http_policy import (
    CSRFRequestError,
    OriginRejectedError,
    SessionCookieError,
    read_csrf_token,
    read_session_cookie,
    require_trusted_origin,
)
from app.security.identity import SessionPrincipal
from app.security.route_policy import (
    EndpointAccess,
    classify_endpoint,
    permits_platform_operation,
)
from app.security.upload_authorization import destination_group, preflight_upload


def _reject(status_code: int, detail: str) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail=detail,
        headers={"Cache-Control": "no-store"},
    )


async def authorize_matched_request(request: Request) -> SessionPrincipal | None:
    """Check the actual server-matched operation before parsing its body.

    The authentication endpoints keep their existing, endpoint-specific checks.
    All other protected operations require the existing server-side session.
    """
    route = request.scope.get("route")
    if not isinstance(route, APIRoute):
        raise _reject(403, "Access denied.")

    access = classify_endpoint(request.method, route.path)
    if access == EndpointAccess.DISABLED:
        raise _reject(403, "Access denied.")

    if access in (EndpointAccess.PUBLIC_LIVENESS, EndpointAccess.AUTH_ENDPOINT):
        return None

    runtime = getattr(request.app.state, "auth_runtime", None)
    if runtime is None:
        raise _reject(503, "Authentication temporarily unavailable.")

    try:
        token = read_session_cookie(request, runtime.policy)
        if request.method in ("GET", "HEAD"):
            principal = await run_in_threadpool(
                runtime.service.authenticate_session, token
            )
        else:
            require_trusted_origin(request, runtime.policy)
            csrf = read_csrf_token(request, runtime.policy)
            principal = await run_in_threadpool(
                runtime.service.authenticate_session_with_csrf, token, csrf
            )
    except (SessionCookieError, InvalidSessionError):
        raise _reject(401, "Authentication is required.") from None
    except (OriginRejectedError, CSRFRequestError, CSRFValidationError):
        raise _reject(403, "Request verification failed.") from None
    except AuthenticationUnavailableError:
        raise _reject(503, "Authentication temporarily unavailable.") from None

    if not isinstance(principal, SessionPrincipal):
        raise _reject(503, "Authentication temporarily unavailable.")
    if not permits_platform_operation(access, principal.role):
        raise _reject(403, "Access denied.")
    if access == EndpointAccess.DOCUMENT_UPLOAD:
        # Destination comes from the URL, not an untrusted multipart body.
        # Check authorization before FastAPI reads or spools the file.
        group_id = destination_group(request)
        try:
            await run_in_threadpool(preflight_upload, principal, group_id)
        except DocumentAccessDeniedError:
            raise _reject(403, "Access denied.") from None
        except DocumentAccessUnavailableError:
            raise _reject(
                503, "Document authorization is temporarily unavailable."
            ) from None
    return principal


class AuthorizedAPIRoute(APIRoute):
    """Run authorization ahead of FastAPI body parsing and dependencies."""

    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        handler = super().get_route_handler()

        async def authorized_handler(request: Request) -> Response:
            # Never trust an identity supplied in headers or request bodies.
            request.state.principal = None
            principal = await authorize_matched_request(request)
            request.state.principal = principal
            response = await handler(request)
            response.headers["Cache-Control"] = "no-store"
            return response

        return authorized_handler
