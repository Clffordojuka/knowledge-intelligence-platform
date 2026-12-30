"""Browser request and credential transport policy, independent of API routes."""

import ipaddress
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from secrets import compare_digest
from urllib.parse import urlsplit

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from starlette.requests import Request
from starlette.responses import Response

from app.security.identity import IssuedSession
from app.security.session_tokens import is_valid_session_token

CSRF_HEADER = "X-KIP-CSRF-Token"
_DNS_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", re.ASCII)
_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


class HTTPPolicyConfigurationError(ValueError):
    """The configured browser trust policy is unsafe or incomplete."""


class OriginRejectedError(ValueError):
    """An unsafe browser request lacks a single trusted Origin."""


class JSONContentTypeError(ValueError):
    """The request does not have exactly one JSON media-type header."""


class SessionCookieError(ValueError):
    """A session cookie is missing, ambiguous, or malformed."""


class CSRFRequestError(ValueError):
    """A request does not supply an unambiguous matching CSRF cookie/header."""


class HTTPAuthSettings(BaseSettings):
    """Explicit browser origins. No origin is implicitly trusted."""

    allowed_origins: tuple[str, ...] = Field(default=(), max_length=16)
    allow_insecure_loopback: bool = False

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="KIP_AUTH_HTTP_",
        extra="ignore",
        frozen=True,
    )


@dataclass(frozen=True, slots=True)
class HTTPAuthPolicy:
    allowed_origins: frozenset[str]
    secure_cookies: bool

    @property
    def session_cookie(self) -> str:
        return "__Host-kip_session" if self.secure_cookies else "kip_dev_session"

    @property
    def csrf_cookie(self) -> str:
        return "__Host-kip_csrf" if self.secure_cookies else "kip_dev_csrf"


def _parse_origin(origin: str) -> tuple[str, str]:
    """Accept only canonical HTTP(S) origins, not URLs or wildcard patterns."""
    invalid = HTTPPolicyConfigurationError("Invalid trusted browser origin.")
    if not origin.isascii() or any(not 33 <= ord(c) <= 126 for c in origin):
        raise invalid

    try:
        parsed = urlsplit(origin)
        port = parsed.port
        host = parsed.hostname
        if (
            parsed.scheme not in {"http", "https"}
            or not host
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path
            or parsed.query
            or parsed.fragment
            or port == 0
        ):
            raise invalid

        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            if len(host) > 253 or any(
                _DNS_LABEL.fullmatch(label) is None for label in host.split(".")
            ):
                raise invalid from None
            formatted_host = host
        else:
            host = address.compressed
            formatted_host = f"[{host}]" if address.version == 6 else host

        default_port = 443 if parsed.scheme == "https" else 80
        port_suffix = (
            f":{port}" if port is not None and port != default_port else ""
        )
        expected = f"{parsed.scheme}://{formatted_host}{port_suffix}"
        if origin != expected:
            raise invalid
        return parsed.scheme, host
    except ValueError:
        raise invalid from None


def build_http_auth_policy(
    config: HTTPAuthSettings, *, environment: str
) -> HTTPAuthPolicy:
    """Fail closed for unspecified origins, mixed transports or unsafe HTTP."""
    if not config.allowed_origins:
        raise HTTPPolicyConfigurationError("At least one trusted origin is required.")

    if config.allow_insecure_loopback and environment not in {"development", "test"}:
        raise HTTPPolicyConfigurationError(
            "Insecure loopback cookies are restricted to development and test."
        )

    schemes = set()
    for origin in config.allowed_origins:
        scheme, host = _parse_origin(origin)
        schemes.add(scheme)
        if scheme == "http" and (
            not config.allow_insecure_loopback or host not in _LOOPBACK_HOSTS
        ):
            raise HTTPPolicyConfigurationError(
                "HTTP requires explicit local loopback development or test opt-in."
            )

    if len(schemes) != 1:
        raise HTTPPolicyConfigurationError("Do not mix HTTP and HTTPS trusted origins.")

    return HTTPAuthPolicy(
        allowed_origins=frozenset(config.allowed_origins),
        secure_cookies=schemes == {"https"},
    )


def require_trusted_origin(request: Request, policy: HTTPAuthPolicy) -> None:
    """Call before processing every unsafe browser request, including login."""
    origins = request.headers.getlist("origin")
    if len(origins) != 1 or origins[0] not in policy.allowed_origins:
        raise OriginRejectedError("Request origin is not trusted.")


def require_json_content_type(request: Request) -> None:
    """Require JSON for login; never accept a cross-site form submission."""
    values = request.headers.getlist("content-type")
    if len(values) != 1 or values[0].split(";", 1)[0].strip().lower() != (
        "application/json"
    ):
        raise JSONContentTypeError("Request must use application/json.")


def _read_unique_cookie(request: Request, name: str) -> str | None:
    # Starlette's cookie dict cannot preserve repeated names. Inspect the
    # original Cookie headers so shadowed/duplicated credentials fail closed.
    matches = []
    for header in request.headers.getlist("cookie"):
        for component in header.split(";"):
            key, separator, value = component.strip().partition("=")
            if key.strip() == name:
                matches.append(value if separator else "")
    if len(matches) != 1 or not is_valid_session_token(matches[0]):
        return None
    return matches[0]


def read_session_cookie(request: Request, policy: HTTPAuthPolicy) -> str:
    """Read only the configured canonical cookie, not a header or URL token."""
    token = _read_unique_cookie(request, policy.session_cookie)
    if token is None:
        raise SessionCookieError("A valid session cookie is required.")
    return token


def read_csrf_token(request: Request, policy: HTTPAuthPolicy) -> str:
    """Validate transport; service must still verify the session-bound digest."""
    headers = request.headers.getlist(CSRF_HEADER)
    cookie = _read_unique_cookie(request, policy.csrf_cookie)
    if (
        len(headers) != 1
        or not is_valid_session_token(headers[0])
        or cookie is None
        or not compare_digest(cookie, headers[0])
    ):
        raise CSRFRequestError("CSRF validation failed.")
    return headers[0]


def prevent_auth_caching(response: Response) -> None:
    """Apply to all authentication responses, including errors."""
    response.headers["Cache-Control"] = "no-store"


def set_session_cookies(
    response: Response,
    policy: HTTPAuthPolicy,
    issued: IssuedSession,
    *,
    now: datetime | None = None,
) -> None:
    """Send opaque credentials through cookies only, bounded by absolute expiry."""
    token = issued.session_token
    csrf = issued.csrf_token
    if (
        not is_valid_session_token(token)
        or not is_valid_session_token(csrf)
        or compare_digest(token, csrf)
    ):
        raise SessionCookieError("Cannot issue invalid session credentials.")

    instant = datetime.now(UTC) if now is None else now
    expiry = issued.principal.absolute_expires_at
    if instant.utcoffset() is None or expiry.utcoffset() is None:
        raise SessionCookieError("Session expiry must be timezone-aware.")
    max_age = int((expiry - instant).total_seconds())
    if max_age <= 0:
        raise SessionCookieError("Cannot issue an expired session.")

    response.set_cookie(
        policy.session_cookie,
        token,
        max_age=max_age,
        path="/",
        secure=policy.secure_cookies,
        httponly=True,
        samesite="strict",
    )
    # Only the independent CSRF value is intentionally readable by browser JS.
    response.set_cookie(
        policy.csrf_cookie,
        csrf,
        max_age=max_age,
        path="/",
        secure=policy.secure_cookies,
        httponly=False,
        samesite="strict",
    )
    prevent_auth_caching(response)


def clear_session_cookies(response: Response, policy: HTTPAuthPolicy) -> None:
    """Expire both host-only cookies using their original security attributes."""
    response.delete_cookie(
        policy.session_cookie,
        path="/",
        secure=policy.secure_cookies,
        httponly=True,
        samesite="strict",
    )
    response.delete_cookie(
        policy.csrf_cookie,
        path="/",
        secure=policy.secure_cookies,
        httponly=False,
        samesite="strict",
    )
    prevent_auth_caching(response)
