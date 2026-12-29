"""Canonical identifiers and safe authenticated identity projections."""

import re
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

_USERNAME = re.compile(r"[a-z0-9][a-z0-9._-]{2,63}", re.ASCII)
ACCOUNT_ROLES = frozenset({"administrator", "contributor", "reader"})


def normalize_username(value: str) -> str:
    """Accept ASCII local usernames, normalize case, and reject ambiguous input."""
    if not isinstance(value, str) or not 3 <= len(value) <= 64:
        raise ValueError("Invalid username.")
    if not value.isascii():
        raise ValueError("Invalid username.")
    normalized = value.lower()
    if _USERNAME.fullmatch(normalized) is None:
        raise ValueError("Invalid username.")
    return normalized


@dataclass(frozen=True, slots=True)
class SessionPrincipal:
    """Verified session identity; this is not a document authorization grant."""

    user_id: UUID
    username: str
    role: str
    auth_version: int
    session_id: UUID
    idle_expires_at: datetime
    absolute_expires_at: datetime


@dataclass(frozen=True, slots=True)
class IssuedSession:
    """One-time credentials for the HTTP layer; never serialize this wholesale."""

    principal: SessionPrincipal
    session_token: str = field(repr=False)
    csrf_token: str = field(repr=False)
