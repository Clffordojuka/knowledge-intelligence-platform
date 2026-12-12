
import re
from contextvars import ContextVar
from uuid import uuid4

CORRELATION_ID_HEADER = b"x-correlation-id"
_CORRELATION_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")

_correlation_id: ContextVar[str | None] = ContextVar(
    "correlation_id",
    default=None,
)


def get_correlation_id() -> str | None:
    """Return the correlation ID associated with the current execution context."""
    return _correlation_id.get()


def validate_correlation_id(value: str | None) -> str | None:
    """Accept only bounded, safe correlation ID values."""
    if value is None or not _CORRELATION_ID_PATTERN.fullmatch(value):
        return None
    return value


def set_correlation_id(value: str):
    """Set the correlation ID and return its context reset token."""
    return _correlation_id.set(value)


def reset_correlation_id(token) -> None:
    """Restore the previous correlation ID context."""
    _correlation_id.reset(token)


class RequestCorrelationMiddleware:
    """Propagate a safe correlation ID through an HTTP ASGI request."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        incoming_value = headers.get(CORRELATION_ID_HEADER, b"")

        try:
            incoming_id = incoming_value.decode("ascii")
        except UnicodeDecodeError:
            incoming_id = None

        correlation_id = validate_correlation_id(incoming_id) or uuid4().hex

        # Request state remains available to outer exception handlers even
        # after this middleware resets the ContextVar.
        scope.setdefault("state", {})["correlation_id"] = correlation_id

        token = set_correlation_id(correlation_id)

        async def send_with_correlation_id(message):
            if message["type"] == "http.response.start":
                response_headers = [
                    (key, value)
                    for key, value in message.get("headers", [])
                    if key.lower() != CORRELATION_ID_HEADER
                ]
                response_headers.append(
                    (CORRELATION_ID_HEADER, correlation_id.encode("ascii"))
                )
                message = {**message, "headers": response_headers}

            await send(message)

        try:
            await self.app(scope, receive, send_with_correlation_id)
        finally:
            reset_correlation_id(token)