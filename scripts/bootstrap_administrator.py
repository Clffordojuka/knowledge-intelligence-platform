"""Inspect or create the first administrator on the local development database.

Run from the repository root:
    python -m scripts.bootstrap_administrator
    python -m scripts.bootstrap_administrator --apply
"""

import argparse
import getpass
import sys
import warnings
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.security.identity import normalize_username
from app.security.password_policy import PasswordPolicyError, load_password_blocklist
from app.security.provisioning import (
    BootstrapClosedError,
    BootstrapUnavailableError,
    SessionFactory,
    bootstrap_first_administrator,
    get_bootstrap_status,
)


def _check_local_target(settings) -> None:
    if (
        settings.environment != "development"
        or settings.postgres_host not in {"127.0.0.1", "localhost"}
        or settings.postgres_port != 5432
        or settings.postgres_db != "knowledge_db"
    ):
        raise BootstrapUnavailableError(
            "Refusing a database other than local development knowledge_db."
        )


def _verify_database(session_factory: SessionFactory, expected_user: str) -> None:
    try:
        with session_factory() as db:
            if db.get_bind().dialect.name != "postgresql":
                raise BootstrapUnavailableError("Bootstrap requires PostgreSQL.")
            identity = db.execute(text("SELECT current_database(), current_user")).one()
            if tuple(identity) != ("knowledge_db", expected_user):
                raise BootstrapUnavailableError("Unexpected database identity.")
    except SQLAlchemyError:
        raise BootstrapUnavailableError("Could not verify database identity.") from None


def _read_password(prompt: str) -> str:
    # Refuse getpass's fallback if a terminal cannot disable password echo.
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        return getpass.getpass(prompt)


def run_operator(
    session_factory: SessionFactory,
    *,
    apply: bool = False,
    blocklist: Path | None = None,
) -> int:
    """Run after target verification; keep all secrets inside this terminal."""
    status = get_bootstrap_status(session_factory)
    print(f"Accounts: {status.account_count}")
    print(f"Active administrators: {status.active_administrator_count}")
    print("Initial provisioning:", "open" if status.is_open else "closed")

    if not apply:
        print("Read-only inspection. No identity or session was modified.")
        return 0
    if not status.is_open:
        raise BootstrapClosedError("Initial account provisioning is closed.")
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise BootstrapUnavailableError("An interactive local terminal is required.")

    if blocklist is None:
        blocked = frozenset()
        print("Development-only password screening; no external blocklist supplied.")
    else:
        blocked = load_password_blocklist(blocklist)
        print("Offline password blocklist loaded.")

    username = normalize_username(input("Administrator username: "))
    password = _read_password("New password: ")
    confirmation = _read_password("Confirm password: ")
    if password != confirmation:
        raise PasswordPolicyError("Passwords do not match.")
    result = bootstrap_first_administrator(
        session_factory, username, password, blocked_passwords=blocked
    )
    print(f"Created initial administrator: {result.user_id}")
    print("No session or document access grant was created.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply", action="store_true", help="Explicitly create the first account."
    )
    parser.add_argument(
        "--blocklist", type=Path, help="Optional local UTF-8 common-password list."
    )
    args = parser.parse_args(argv)
    if args.blocklist is not None and not args.apply:
        parser.error("--blocklist requires --apply")

    try:
        from app.core.config import settings

        _check_local_target(settings)
        from app.database.session import SessionLocal

        _verify_database(SessionLocal, settings.postgres_user)
        return run_operator(SessionLocal, apply=args.apply, blocklist=args.blocklist)
    except (
        BootstrapClosedError, BootstrapUnavailableError, PasswordPolicyError
    ) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
    except ValueError:
        print(
            "ERROR: Invalid username, password, or configuration.", file=sys.stderr
        )
    except (KeyboardInterrupt, EOFError, getpass.GetPassWarning):
        print(
            "ERROR: Provisioning cancelled or secure input unavailable.",
            file=sys.stderr,
        )
    except Exception:
        # Never print a traceback or exception repr containing config/secrets.
        print("ERROR: Unable to complete administrator provisioning.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
