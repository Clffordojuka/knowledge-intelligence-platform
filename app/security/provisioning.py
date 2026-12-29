"""Explicit, one-time local administrator provisioning.

No HTTP entry point, default credential, session creation, or document grant.
The write path supports PostgreSQL only.
"""

from collections.abc import Callable, Collection
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.models import UserAccount
from app.security.identity import normalize_username
from app.security.password_policy import validate_provisioning_password
from app.security.passwords import hash_password

SessionFactory = Callable[[], Session]


class BootstrapClosedError(RuntimeError):
    """At least one identity exists; initial provisioning is closed."""


class BootstrapUnavailableError(RuntimeError):
    """The provisioning database could not be safely used."""


@dataclass(frozen=True, slots=True)
class BootstrapStatus:
    account_count: int
    active_administrator_count: int

    @property
    def is_open(self) -> bool:
        return self.account_count == 0


@dataclass(frozen=True, slots=True)
class ProvisionedAdministrator:
    user_id: UUID
    username: str


def get_bootstrap_status(session_factory: SessionFactory) -> BootstrapStatus:
    """Return nonsecret counts; this advisory read does not authorize a write."""
    try:
        with session_factory() as db:
            counts = db.execute(
                select(
                    func.count(UserAccount.id),
                    func.count(UserAccount.id).filter(
                        UserAccount.role == "administrator",
                        UserAccount.is_active.is_(True),
                    ),
                )
            ).one()
            return BootstrapStatus(int(counts[0]), int(counts[1]))
    except SQLAlchemyError:
        raise BootstrapUnavailableError(
            "Could not inspect identity provisioning status."
        ) from None


def bootstrap_first_administrator(
    session_factory: SessionFactory,
    username: str,
    password: str,
    *,
    blocked_passwords: Collection[str] = (),
) -> ProvisionedAdministrator:
    """Atomically create exactly one initial administrator in an empty user table."""
    canonical_username = normalize_username(username)
    normalized = validate_provisioning_password(
        canonical_username, password, blocked_passwords=blocked_passwords
    )
    # Perform expensive hashing before taking a database write lock.
    encoded = hash_password(normalized)
    try:
        with session_factory() as db, db.begin():
            if db.get_bind().dialect.name != "postgresql":
                raise BootstrapUnavailableError("Bootstrap requires PostgreSQL.")

            # Read the table only after acquiring the self-conflicting lock.
            # READ COMMITTED ensures a waiting provisioner observes the first
            # provisioner's committed insert, not a stale transaction snapshot.
            db.execute(text("SET TRANSACTION ISOLATION LEVEL READ COMMITTED"))
            db.execute(text("SET LOCAL lock_timeout = '10s'"))
            db.execute(text("LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE"))

            if db.scalar(select(func.count()).select_from(UserAccount)) != 0:
                raise BootstrapClosedError(
                    "Initial account provisioning is closed."
                )

            account = UserAccount(
                username=canonical_username,
                password_hash=encoded,
                role="administrator",
                is_active=True,
                auth_version=1,
            )
            db.add(account)
            db.flush()
            result = ProvisionedAdministrator(account.id, account.username)
        return result
    except SQLAlchemyError:
        # Database errors may contain statement parameters; never propagate them
        # to an operator terminal or attach them to an exception chain.
        raise BootstrapUnavailableError(
            "Could not complete initial account provisioning."
        ) from None
