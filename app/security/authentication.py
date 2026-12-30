"""Database-backed account verification and revocable session lifecycle.

This service owns its short database transactions. Callers must not expose
login endpoints until request rate limiting and browser security are in place.
It does not perform document authorization.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from secrets import compare_digest
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.models import AuthSession, UserAccount
from app.security.config import AuthSettings
from app.security.identity import (
    ACCOUNT_ROLES,
    IssuedSession,
    SessionPrincipal,
    normalize_username,
)
from app.security.passwords import (
    hash_password,
    password_needs_rehash,
    verify_password,
)
from app.security.session_tokens import digest_session_token, generate_session_token


class InvalidCredentialsError(Exception):
    """Generic authentication failure without account existence disclosure."""

    def __init__(self) -> None:
        super().__init__("Invalid username or password.")


class InvalidSessionError(Exception):
    """The supplied session is absent, invalid, expired or revoked."""

    def __init__(self) -> None:
        super().__init__("Authentication is required.")


class CSRFValidationError(Exception):
    """The submitted CSRF credential does not match the authenticated session."""

    def __init__(self) -> None:
        super().__init__("Request verification failed.")


class AuthenticationUnavailableError(Exception):
    """Storage failure without SQL details or credential material."""

    def __init__(self) -> None:
        super().__init__("Authentication service is temporarily unavailable.")


@lru_cache(maxsize=1)
def _dummy_password_hash() -> str:
    """Generate one process-local dummy hash using the same work factor."""
    return hash_password(generate_session_token())


def _now_utc() -> datetime:
    return datetime.now(UTC)


def _stored_utc(value: datetime, db: Session) -> datetime:
    """Interpret explicit UTC writes on SQLite; require aware PostgreSQL values."""
    if not isinstance(value, datetime):
        raise InvalidSessionError()
    if value.tzinfo is None or value.utcoffset() is None:
        # SQLite strips timezone information from SQLAlchemy datetime values.
        # This is confined to the in-memory test/portable storage adapter.
        if db.get_bind().dialect.name != "sqlite":
            raise InvalidSessionError()
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class AuthenticationService:
    """Verify locally managed accounts and create/validate/revoke sessions."""

    def __init__(
        self,
        session_factory: Callable[[], Session],
        config: AuthSettings,
        *,
        clock: Callable[[], datetime] = _now_utc,
    ) -> None:
        self._session_factory = session_factory
        self._config = config
        self._clock = clock
        # Warm the dummy hash on the first construction regardless of whether
        # the first submitted username exists.
        self._dummy_hash = _dummy_password_hash()

    def _now(self) -> datetime:
        now = self._clock()
        if not isinstance(now, datetime) or now.utcoffset() is None:
            raise RuntimeError("Authentication clock must return aware timestamps.")
        return now.astimezone(UTC)

    def login(self, username: str, password: str) -> IssuedSession:
        """Verify credentials and issue independent session and CSRF secrets."""
        try:
            return self._login(username, password)
        except SQLAlchemyError:
            raise AuthenticationUnavailableError() from None

    def _login(self, username: str, password: str) -> IssuedSession:
        try:
            canonical = normalize_username(username)
        except ValueError:
            verify_password(password, self._dummy_hash)
            raise InvalidCredentialsError() from None

        # Do not hold a database connection or a row lock while performing
        # the expensive Argon2 verification.
        with self._session_factory() as db:
            snapshot = db.execute(
                select(
                    UserAccount.id,
                    UserAccount.password_hash,
                    UserAccount.auth_version,
                    UserAccount.is_active,
                ).where(UserAccount.username == canonical)
            ).one_or_none()

        encoded_hash = (
            snapshot.password_hash if snapshot is not None else self._dummy_hash
        )
        verified = verify_password(password, encoded_hash)

        if snapshot is None or not verified or not snapshot.is_active:
            raise InvalidCredentialsError()

        replacement_hash = None
        if password_needs_rehash(encoded_hash):
            replacement_hash = hash_password(password)

        # Recheck the account while holding its row lock. A concurrent
        # credential change or deactivation cannot create a valid session
        # using the earlier password verification.
        with self._session_factory() as db, db.begin():
            user = db.scalar(
                select(UserAccount)
                .where(UserAccount.id == snapshot.id)
                .with_for_update()
            )
            if (
                user is None
                or not user.is_active
                or user.username != canonical
                or user.role not in ACCOUNT_ROLES
                or user.auth_version != snapshot.auth_version
                or user.password_hash != encoded_hash
            ):
                raise InvalidCredentialsError()

            if replacement_hash is not None:
                # Rehashing the same password does not change its credential
                # version; actual credential changes must bump auth_version.
                user.password_hash = replacement_hash

            now = self._now()
            absolute = now + timedelta(seconds=self._config.session_absolute_seconds)
            idle = min(
                now + timedelta(seconds=self._config.session_idle_seconds),
                absolute,
            )
            token = generate_session_token()
            csrf = generate_session_token()
            while csrf == token:
                csrf = generate_session_token()

            session = AuthSession(
                id=uuid4(),
                user_id=user.id,
                token_digest=digest_session_token(token),
                csrf_token_digest=digest_session_token(csrf),
                auth_version=user.auth_version,
                created_at=now,
                last_seen_at=now,
                idle_expires_at=idle,
                absolute_expires_at=absolute,
            )
            db.add(session)
            db.flush()
            issued = IssuedSession(
                principal=self._principal(user, session, db),
                session_token=token,
                csrf_token=csrf,
            )

        # The transaction committed before returning any usable credentials.
        return issued

    @staticmethod
    def _principal(
        user: UserAccount, session: AuthSession, db: Session
    ) -> SessionPrincipal:
        return SessionPrincipal(
            user_id=user.id,
            username=user.username,
            role=user.role,
            auth_version=user.auth_version,
            session_id=session.id,
            idle_expires_at=_stored_utc(session.idle_expires_at, db),
            absolute_expires_at=_stored_utc(session.absolute_expires_at, db),
        )

    @staticmethod
    def _locked_identity(db: Session, digest: str) -> tuple[UserAccount, AuthSession]:
        # All session-changing operations acquire user then session row
        # locks in the same order. The first lookup is only an identity hint.
        user_id = db.scalar(
            select(AuthSession.user_id).where(AuthSession.token_digest == digest)
        )
        if user_id is None:
            raise InvalidSessionError()

        user = db.scalar(
            select(UserAccount).where(UserAccount.id == user_id).with_for_update()
        )
        if user is None:
            raise InvalidSessionError()

        session = db.scalar(
            select(AuthSession)
            .where(
                AuthSession.user_id == user.id,
                AuthSession.token_digest == digest,
            )
            .with_for_update()
        )
        if session is None:
            raise InvalidSessionError()

        return user, session

    @staticmethod
    def _check_session(
        db: Session, user: UserAccount, session: AuthSession, now: datetime
    ) -> datetime:
        if (
            not user.is_active
            or user.role not in ACCOUNT_ROLES
            or user.auth_version != session.auth_version
            or session.revoked_at is not None
        ):
            raise InvalidSessionError()

        last_seen = _stored_utc(session.last_seen_at, db)
        idle = _stored_utc(session.idle_expires_at, db)
        absolute = _stored_utc(session.absolute_expires_at, db)
        # At the exact deadline the session is expired. Clock regression
        # also fails closed rather than extending an inconsistent session.
        if now < last_seen or now >= idle or now >= absolute:
            raise InvalidSessionError()

        return absolute

    @staticmethod
    def _check_csrf(session: AuthSession, csrf_token: str) -> None:
        try:
            digest = digest_session_token(csrf_token)
        except ValueError:
            raise CSRFValidationError() from None

        if not compare_digest(digest, session.csrf_token_digest):
            raise CSRFValidationError()

    def _use_session(
        self,
        session_token: str,
        *,
        csrf_token: str | None,
        require_csrf: bool,
        revoke: bool,
    ) -> SessionPrincipal:
        try:
            return self._use_session_transaction(
                session_token,
                csrf_token=csrf_token,
                require_csrf=require_csrf,
                revoke=revoke,
            )
        except SQLAlchemyError:
            raise AuthenticationUnavailableError() from None

    def _use_session_transaction(
        self,
        session_token: str,
        *,
        csrf_token: str | None,
        require_csrf: bool,
        revoke: bool,
    ) -> SessionPrincipal:
        try:
            digest = digest_session_token(session_token)
        except ValueError:
            raise InvalidSessionError() from None

        with self._session_factory() as db, db.begin():
            user, session = self._locked_identity(db, digest)
            # Observe time after lock acquisition, not before waiting on it.
            now = self._now()
            absolute = self._check_session(db, user, session, now)

            if require_csrf:
                if csrf_token is None:
                    raise CSRFValidationError()
                self._check_csrf(session, csrf_token)

            if revoke:
                session.revoked_at = now
            else:
                session.last_seen_at = now
                session.idle_expires_at = min(
                    now + timedelta(seconds=self._config.session_idle_seconds),
                    absolute,
                )

            db.flush()
            principal = self._principal(user, session, db)

        return principal

    def authenticate_session(self, session_token: str) -> SessionPrincipal:
        """Validate a session for a safe/read-only request and refresh idle expiry."""
        return self._use_session(
            session_token, csrf_token=None, require_csrf=False, revoke=False
        )

    def authenticate_session_with_csrf(
        self, session_token: str, csrf_token: str
    ) -> SessionPrincipal:
        """Validate the authenticated session and independent CSRF credential."""
        return self._use_session(
            session_token, csrf_token=csrf_token, require_csrf=True, revoke=False
        )

    def logout(self, session_token: str, csrf_token: str) -> SessionPrincipal:
        """Revoke atomically and return the verified actor after commit."""
        return self._use_session(
            session_token, csrf_token=csrf_token, require_csrf=True, revoke=True
        )
