"""Opaque, cryptographically random session credentials.

Only the SHA-256 digest is intended for persistence. The raw credential
belongs in a protected session cookie, not in logs, database rows, or URLs.
"""

import base64
import hashlib
import re
import secrets

SESSION_TOKEN_BYTES = 32
SESSION_TOKEN_LENGTH = 43

_TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}")


def is_valid_session_token(token: object) -> bool:
    """Validate the canonical unpadded base64url encoding of 32 bytes."""
    if (
        not isinstance(token, str)
        or len(token) != SESSION_TOKEN_LENGTH
        or _TOKEN_PATTERN.fullmatch(token) is None
    ):
        return False

    # Reject noncanonical encodings with nonzero unused padding bits.
    raw = base64.urlsafe_b64decode(token + "=")
    canonical = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    return len(raw) == SESSION_TOKEN_BYTES and token == canonical


def generate_session_token() -> str:
    """Return a new independent 256-bit bearer credential."""
    return secrets.token_urlsafe(SESSION_TOKEN_BYTES)


def digest_session_token(token: str) -> str:
    """Produce a deterministic, indexed lookup value for a session token."""
    if not is_valid_session_token(token):
        raise ValueError("Invalid session credential.")
    return hashlib.sha256(token.encode("ascii")).hexdigest()
