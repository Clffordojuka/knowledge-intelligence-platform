"""Password hashing and verification for locally provisioned accounts."""

import unicodedata

from argon2 import PasswordHasher, extract_parameters
from argon2.exceptions import InvalidHashError, VerificationError
from argon2.low_level import Type

MIN_PASSWORD_LENGTH = 15
MAX_PASSWORD_LENGTH = 128
MAX_ENCODED_HASH_LENGTH = 512

# Explicit parameters avoid silently changing the work factor when the
# library changes its defaults. Revisit after deployment benchmarking.
_HASHER = PasswordHasher(
    time_cost=3,
    memory_cost=32768,  # KiB (32 MiB)
    parallelism=1,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)


def _normalize_password(password: str) -> str:
    """Normalize canonically equivalent Unicode without trimming or truncating."""
    if not isinstance(password, str) or not password:
        raise ValueError("Password must be a non-empty string.")
    if len(password) > MAX_PASSWORD_LENGTH:
        raise ValueError("Password exceeds the supported length.")

    normalized = unicodedata.normalize("NFC", password)
    if len(normalized) > MAX_PASSWORD_LENGTH:
        raise ValueError("Password exceeds the supported length.")

    try:
        normalized.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("Password must be valid Unicode text.") from None

    return normalized


def validate_new_password(password: str) -> str:
    """Validate length and encoding for a new password.

    The account-provisioning layer must also check a compromised/common
    password blocklist. Return the normalized value, not a truncated value.
    """
    normalized = _normalize_password(password)
    if len(normalized) < MIN_PASSWORD_LENGTH:
        raise ValueError(
            f"Password must contain at least {MIN_PASSWORD_LENGTH} characters."
        )
    return normalized


def hash_password(password: str) -> str:
    """Hash a new password with Argon2id and an automatically generated salt."""
    return _HASHER.hash(validate_new_password(password))


def _is_supported_hash(encoded_hash: str) -> bool:
    """Reject malformed or excessive encoded work factors before verification.

    Accept bounded Argon2id records, including older work factors that can
    be upgraded after successful authentication. Never accept alternate
    algorithms via a caller-supplied hash.
    """
    if (
        not isinstance(encoded_hash, str)
        or not encoded_hash.startswith("$argon2id$")
        or len(encoded_hash) > MAX_ENCODED_HASH_LENGTH
        or not encoded_hash.isascii()
    ):
        return False

    try:
        params = extract_parameters(encoded_hash)
    except (InvalidHashError, TypeError, ValueError, OverflowError):
        return False

    return (
        params.type == Type.ID
        and params.version == 19
        and 1 <= params.parallelism <= 4
        and 8 * params.parallelism <= params.memory_cost <= 131072
        and 1 <= params.time_cost <= 6
        and 16 <= params.salt_len <= 64
        and 16 <= params.hash_len <= 64
    )


def verify_password(password: str, encoded_hash: str) -> bool:
    """Verify a submitted password against a trusted persisted hash.

    Malformed input, an unsupported hash, or a nonmatching password must
    never authenticate. The login service is responsible for rate limits,
    equivalent failure handling, and authentication audit events.
    """
    try:
        normalized = _normalize_password(password)
    except ValueError:
        return False

    if not _is_supported_hash(encoded_hash):
        return False

    try:
        return _HASHER.verify(encoded_hash, normalized)
    except (InvalidHashError, VerificationError, ValueError, TypeError):
        return False


def password_needs_rehash(encoded_hash: str) -> bool:
    """Check for parameter changes only after verifying a submitted password."""
    if not _is_supported_hash(encoded_hash):
        raise ValueError("Unsupported password hash.")
    try:
        return _HASHER.check_needs_rehash(encoded_hash)
    except (InvalidHashError, ValueError, TypeError):
        raise ValueError("Unsupported password hash.") from None
