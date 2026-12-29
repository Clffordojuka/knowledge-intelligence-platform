"""Validated settings for the local authentication subsystem."""

from typing import Self

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class AuthSettings(BaseSettings):
    """Server-side session lifetimes, independent of document permissions."""

    session_idle_seconds: int = Field(default=900, ge=60, le=3600)
    session_absolute_seconds: int = Field(default=28800, ge=60, le=86400)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="KIP_AUTH_",
        extra="ignore",
        frozen=True,
    )

    @model_validator(mode="after")
    def validate_session_lifetimes(self) -> Self:
        if self.session_idle_seconds > self.session_absolute_seconds:
            raise ValueError("Session idle timeout cannot exceed absolute timeout.")
        return self
