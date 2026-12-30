"""Bounded, account-independent login admission policy."""

import hashlib
import math
from dataclasses import dataclass
from datetime import datetime

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.security.identity import normalize_username

GLOBAL_BUCKET_KEY = "0" * 64
_INVALID_USERNAME_KEY = hashlib.sha256(b"kip-login-invalid-v1").hexdigest()


class LoginRateSettings(BaseSettings):
    """Limits on attempts admitted to password verification, not just failures."""

    account_limit: int = Field(default=5, ge=1, le=20)
    account_window_seconds: int = Field(default=300, ge=60, le=900)
    global_limit: int = Field(default=30, ge=1, le=120)
    global_window_seconds: int = Field(default=60, ge=60, le=300)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="KIP_AUTH_RATE_",
        extra="ignore",
        frozen=True,
    )


@dataclass(frozen=True, slots=True)
class LoginAdmission:
    """No account existence or specific exhausted bucket is exposed."""

    allowed: bool
    retry_after_seconds: int | None = None


def account_bucket_key(username: str) -> str:
    """Use the same canonical bucket for valid usernames regardless of existence.

    The digest is pseudonymous, not anonymous. Discard it when the window
    expires; never log it or accept a client-provided bucket key.
    """
    try:
        canonical = normalize_username(username)
    except ValueError:
        return _INVALID_USERNAME_KEY
    return hashlib.sha256(b"kip-login-account-v1\x00" + canonical.encode()).hexdigest()


def retry_after_if_limited(
    *, attempts: int, expires_at: datetime, limit: int, now: datetime
) -> int | None:
    """Return a whole-second retry delay for an active, exhausted window."""
    if expires_at <= now or attempts < limit:
        return None
    return max(1, math.ceil((expires_at - now).total_seconds()))
