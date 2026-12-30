"""PostgreSQL-backed, atomic admission before expensive login work.

No account lookup, password input, session creation, or forwarded-IP trust.
All workers must use the same PostgreSQL database and consistent settings.
"""

from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.models import LoginAttemptBucket
from app.security.login_rate_limit import (
    GLOBAL_BUCKET_KEY,
    LoginAdmission,
    LoginRateSettings,
    account_bucket_key,
    retry_after_if_limited,
)


class LoginRateUnavailableError(RuntimeError):
    """No authentication attempt may proceed when admission cannot be verified."""


class LoginRateLimiter:
    def __init__(
        self, session_factory: Callable[[], Session], config: LoginRateSettings
    ) -> None:
        self._session_factory = session_factory
        self._config = config

    @staticmethod
    def _denial(
        bucket: LoginAttemptBucket | None, limit: int, now: datetime
    ) -> LoginAdmission | None:
        if bucket is None:
            return None
        retry_after = retry_after_if_limited(
            attempts=bucket.attempt_count,
            expires_at=bucket.window_expires_at,
            limit=limit,
            now=now,
        )
        if retry_after is None:
            return None
        return LoginAdmission(False, retry_after)

    @staticmethod
    def _increment(
        db: Session,
        bucket: LoginAttemptBucket | None,
        *,
        scope: str,
        key: str,
        now: datetime,
        window_seconds: int,
    ) -> None:
        if bucket is None:
            db.add(
                LoginAttemptBucket(
                    scope=scope,
                    key_digest=key,
                    attempt_count=1,
                    window_expires_at=now + timedelta(seconds=window_seconds),
                )
            )
        else:
            bucket.attempt_count += 1

    def reserve_attempt(self, username: str) -> LoginAdmission:
        """Commit both counters before admitting one password verification.

        Windows are fixed from their first admitted attempt. Denials neither
        increment counters nor extend expiry. Expired records are removed on
        subsequent requests. A capped global window bounds account cardinality.
        """
        key = account_bucket_key(username)
        try:
            with self._session_factory() as db, db.begin():
                if db.get_bind().dialect.name != "postgresql":
                    raise LoginRateUnavailableError(
                        "Login admission requires PostgreSQL."
                    )
                # Serialize short counter transactions across processes, not
                # expensive Argon2 operations. Observe the DB clock after lock.
                db.execute(text("SET TRANSACTION ISOLATION LEVEL READ COMMITTED"))
                db.execute(text("SET LOCAL lock_timeout = '3s'"))
                db.execute(text("SET LOCAL statement_timeout = '5s'"))
                db.execute(
                    text("LOCK TABLE login_attempt_buckets IN SHARE ROW EXCLUSIVE MODE")
                )
                now = db.scalar(select(func.clock_timestamp()))
                if not isinstance(now, datetime) or now.utcoffset() is None:
                    raise LoginRateUnavailableError(
                        "Login admission clock unavailable."
                    )

                db.execute(
                    delete(LoginAttemptBucket).where(
                        LoginAttemptBucket.window_expires_at <= now
                    )
                )

                global_bucket = db.get(
                    LoginAttemptBucket, ("global", GLOBAL_BUCKET_KEY)
                )
                denial = self._denial(global_bucket, self._config.global_limit, now)
                if denial is not None:
                    return denial

                account_bucket = db.get(LoginAttemptBucket, ("account", key))
                denial = self._denial(
                    account_bucket, self._config.account_limit, now
                )
                if denial is not None:
                    return denial

                self._increment(
                    db,
                    global_bucket,
                    scope="global",
                    key=GLOBAL_BUCKET_KEY,
                    now=now,
                    window_seconds=self._config.global_window_seconds,
                )
                self._increment(
                    db,
                    account_bucket,
                    scope="account",
                    key=key,
                    now=now,
                    window_seconds=self._config.account_window_seconds,
                )
                db.flush()
            return LoginAdmission(True)
        except SQLAlchemyError:
            # Includes failed commits and lock timeouts. Fail closed and avoid
            # leaking statement arguments or database details in exceptions.
            raise LoginRateUnavailableError("Login admission unavailable.") from None
