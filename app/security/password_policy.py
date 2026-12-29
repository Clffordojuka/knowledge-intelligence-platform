"""Offline password screening for local account provisioning."""

import unicodedata
from collections.abc import Collection
from pathlib import Path

from app.security.identity import normalize_username
from app.security.passwords import validate_new_password

# A small development baseline, NOT a comprehensive breached-password list.
_BASELINE = frozenset(
    {
        "passwordpassword",
        "password123456789",
        "123456789012345",
        "1234567890123456",
        "abcdefghijklmnop",
        "qwertyuiopasdfgh",
        "adminadminadmin",
        "administrator123",
        "administrator1234",
        "changemechangeme",
        "letmeinletmeinletmein",
        "correct horse battery staple",
        "knowledgeintelligenceplatform",
        "knowledge intelligence platform",
    }
)
_MAX_BLOCKLIST_BYTES = 16 * 1024 * 1024


class PasswordPolicyError(ValueError):
    """A password or offline blocklist did not satisfy provisioning policy."""


def _comparison_key(value: str) -> str:
    return unicodedata.normalize("NFC", value).casefold()


def load_password_blocklist(path: Path) -> frozenset[str]:
    """Read a bounded UTF-8 list of passwords, never transmitting its contents."""
    try:
        with path.open("rb") as stream:
            raw = stream.read(_MAX_BLOCKLIST_BYTES + 1)
        if len(raw) > _MAX_BLOCKLIST_BYTES:
            raise PasswordPolicyError("Password blocklist exceeds the supported size.")
        content = raw.decode("utf-8-sig")
    except (OSError, UnicodeError):
        raise PasswordPolicyError(
            "Could not read the UTF-8 password blocklist."
        ) from None

    # Only remove line delimiters. Spaces can be part of a password.
    entries = frozenset(
        _comparison_key(line.removesuffix("\r"))
        for line in content.split("\n")
        if line.removesuffix("\r")
    )
    if not entries:
        raise PasswordPolicyError("Password blocklist is empty.")
    return entries


def validate_provisioning_password(
    username: str,
    password: str,
    *,
    blocked_passwords: Collection[str] = (),
) -> str:
    """Check the entire candidate against common and context-specific values."""
    canonical_username = normalize_username(username)
    try:
        normalized = validate_new_password(password)
    except ValueError as exc:
        raise PasswordPolicyError(str(exc)) from None

    candidate = _comparison_key(normalized)
    contextual = {
        canonical_username,
        canonical_username * 2,
        canonical_username * 3,
        *(
            canonical_username + suffix
            for suffix in ("123", "1234", "12345", "123456", "123456789",
                           "password", "!123456")
        ),
    }
    if (
        candidate in _BASELINE
        or candidate in contextual
        or candidate in blocked_passwords
        or len(set(candidate)) == 1
    ):
        raise PasswordPolicyError(
            "Choose a different password; this one is common or predictable."
        )
    return normalized
