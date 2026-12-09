
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment variables."""

    app_name: str = "Knowledge Intelligence Platform"
    environment: str = "development"
    debug: bool = False

    # PostgreSQL configuration
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "knowledge_db"
    postgres_user: str = "kip_user"
    postgres_password: str = "local_dev_password"

    # Embedding configuration
    embedding_model_name: str = "BAAI/bge-small-en-v1.5"
    embedding_batch_size: int = 32
    embedding_dimension: int = 384

    # Reranking configuration
    reranker_model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    reranker_batch_size: int = 16
    reranker_max_length: int = 512

    # Vector database configuration
    qdrant_collection_name: str = "kip_document_chunks"
    qdrant_url: str = "http://localhost:6333"

    # Document upload configuration
    max_upload_size_bytes: int = 10 * 1024 * 1024
    upload_storage_dir: Path = Path("data/raw")

    # OpenAI generation configuration
    openai_api_key: SecretStr | None = None
    openai_model: str = "gpt-6-luna"
    openai_timeout_seconds: float = Field(default=30.0, gt=0)
    openai_max_retries: int = Field(default=2, ge=0)
    openai_max_output_tokens: int = Field(default=1200, gt=0)

    # Semantic answer-quality evaluation configuration
    evaluation_model: str | None = None
    evaluation_timeout_seconds: float = Field(default=45.0, gt=0)
    evaluation_max_retries: int = Field(default=2, ge=0)

    @field_validator("openai_api_key", mode="before")
    @classmethod
    def normalize_empty_openai_api_key(cls, value):
        """Treat an empty environment variable as an unconfigured API key."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("openai_model")
    @classmethod
    def validate_openai_model(cls, value: str) -> str:
        """Reject an empty model identifier."""
        if not value.strip():
            raise ValueError("OpenAI model name cannot be empty.")
        return value.strip()

    @field_validator("evaluation_model", mode="before")
    @classmethod
    def normalize_empty_evaluation_model(cls, value):
        """Treat an empty evaluation model as a request to use the generation model."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("evaluation_model")
    @classmethod
    def validate_evaluation_model(cls, value: str | None) -> str | None:
        """Normalize an explicitly configured evaluation model."""
        if value is None:
            return None
        return value.strip()

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="KIP_",
        extra="ignore",
    )


settings = Settings()