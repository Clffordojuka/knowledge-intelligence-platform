"""Application-scoped composition of HTTP authentication controls."""

from threading import BoundedSemaphore

from app.security.authentication import (
    AuthenticationService,
    InvalidSessionError,
)
from app.security.config import AuthSettings
from app.security.http_policy import (
    HTTPAuthPolicy,
    HTTPAuthSettings,
    build_http_auth_policy,
)
from app.security.identity import IssuedSession
from app.security.login_rate_limit import LoginRateSettings
from app.security.login_rate_store import LoginRateLimiter

MAX_CONCURRENT_LOGINS = 2


class LoginBusyError(RuntimeError):
    """All local password-verification slots are occupied."""


class LoginRateLimitedError(RuntimeError):
    """The shared admission store rejected a login attempt."""

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__("Login temporarily limited.")
        self.retry_after_seconds = retry_after_seconds


class AlreadyAuthenticatedError(RuntimeError):
    """Sign out before replacing an existing active browser session."""


class AuthenticationRuntime:
    """One shared instance per application process, not per request."""

    def __init__(
        self,
        policy: HTTPAuthPolicy,
        service: AuthenticationService,
        limiter: LoginRateLimiter,
    ) -> None:
        self.policy = policy
        self.service = service
        self.limiter = limiter
        self._slots = BoundedSemaphore(MAX_CONCURRENT_LOGINS)

    def login(
        self, username: str, password: str, *, prior_token: str | None = None
    ) -> IssuedSession:
        """Keep Argon2 work bounded and reserve a committed admission first."""
        if not self._slots.acquire(blocking=False):
            raise LoginBusyError("Login capacity temporarily unavailable.")
        try:
            # Never silently overwrite an active browser session. An expired
            # or invalid cookie may be replaced by a fresh authenticated one.
            if prior_token is not None:
                try:
                    self.service.authenticate_session(prior_token)
                except InvalidSessionError:
                    pass
                else:
                    raise AlreadyAuthenticatedError("Sign out before signing in.")

            admission = self.limiter.reserve_attempt(username)
            if not admission.allowed:
                raise LoginRateLimitedError(admission.retry_after_seconds or 1)

            return self.service.login(username, password)
        finally:
            self._slots.release()


def create_auth_runtime(*, environment: str) -> AuthenticationRuntime | None:
    """Configure once at startup; missing browser origins disable these routes.

    Existing application endpoints remain unchanged in this integration phase.
    An invalid explicit policy is a startup error, not a permissive fallback.
    """
    try:
        config = HTTPAuthSettings()
        if not config.allowed_origins and not config.allow_insecure_loopback:
            return None

        policy = build_http_auth_policy(config, environment=environment)
        from app.database.session import SessionLocal

        return AuthenticationRuntime(
            policy=policy,
            service=AuthenticationService(SessionLocal, AuthSettings()),
            limiter=LoginRateLimiter(SessionLocal, LoginRateSettings()),
        )
    except Exception:
        # Configuration errors may contain environment-derived values.
        # Do not expose the original validation error or database connection.
        raise RuntimeError("Authentication runtime initialization failed.") from None
