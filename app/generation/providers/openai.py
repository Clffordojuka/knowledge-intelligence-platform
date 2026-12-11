from typing import Any

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    AuthenticationError,
    BadRequestError,
    ConflictError,
    InternalServerError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitError,
    UnprocessableEntityError,
)
from pydantic import ValidationError

from app.generation.prompts import build_grounded_prompt
from app.generation.schemas import GenerationOutput, GenerationRequest
from app.generation.usage import extract_generation_usage


class OpenAIProviderError(RuntimeError):
    """Base exception for OpenAI provider failures."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        request_id: str | None = None,
        error_code: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.request_id = request_id
        self.error_code = error_code


class OpenAIProviderRefusalError(OpenAIProviderError):
    """Raised when the model refuses to answer."""


class OpenAIProviderIncompleteResponseError(OpenAIProviderError):
    """Raised when the model response is incomplete."""


class OpenAIProviderTimeoutError(OpenAIProviderError):
    """Raised when an OpenAI request times out."""


class OpenAIProviderConnectionError(OpenAIProviderError):
    """Raised when a connection to OpenAI fails."""


class OpenAIProviderRateLimitError(OpenAIProviderError):
    """Raised when OpenAI rate limits a request."""


class OpenAIProviderQuotaError(OpenAIProviderError):
    """Raised when API billing or usage quota is exhausted."""


class OpenAIProviderAuthenticationError(OpenAIProviderError):
    """Raised when OpenAI rejects authentication or permissions."""


class OpenAIProviderRequestError(OpenAIProviderError):
    """Raised when OpenAI rejects the request."""


class OpenAIProviderServerError(OpenAIProviderError):
    """Raised when OpenAI encounters a server-side failure."""


class OpenAIProvider:
    """OpenAI Responses API implementation of GenerationProvider.

    The OpenAI SDK handles bounded retries for eligible transient failures.
    This provider translates the final SDK exception into an application-level
    exception without adding a second retry loop.
    """

    OUTPUT_SCHEMA: dict[str, Any] = {
        "type": "object",
        "properties": {
            "answer": {
                "type": "string",
                "description": "The grounded answer to the user's question.",
            },
            "citation_ids": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Citation IDs supporting the answer.",
            },
            "insufficient_evidence": {
                "type": "boolean",
                "description": (
                    "Whether the supplied evidence is insufficient "
                    "to answer the question."
                ),
            },
        },
        "required": [
            "answer",
            "citation_ids",
            "insufficient_evidence",
        ],
        "additionalProperties": False,
    }

    def __init__(
        self,
        *,
        model: str,
        max_output_tokens: int,
        api_key: str | None = None,
        timeout: float = 30.0,
        max_retries: int = 2,
        client: AsyncOpenAI | None = None,
    ) -> None:
        if not isinstance(model, str) or not model.strip():
            raise ValueError("OpenAI model name must be a non-empty string.")

        if (
            isinstance(max_output_tokens, bool)
            or not isinstance(max_output_tokens, int)
            or max_output_tokens <= 0
        ):
            raise ValueError("max_output_tokens must be a positive integer.")

        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or timeout <= 0
        ):
            raise ValueError("timeout must be a positive number.")

        if (
            isinstance(max_retries, bool)
            or not isinstance(max_retries, int)
            or max_retries < 0
        ):
            raise ValueError("max_retries must be a non-negative integer.")

        if client is None and (not isinstance(api_key, str) or not api_key.strip()):
            raise ValueError("An OpenAI API key is required.")

        self._model = model.strip()
        self._max_output_tokens = max_output_tokens

        self._client = client or AsyncOpenAI(
            api_key=api_key,
            timeout=float(timeout),
            max_retries=max_retries,
        )

    @staticmethod
    def _find_refusal(response: Any) -> str | None:
        """Find a refusal item in the Responses API output."""

        for output_item in getattr(response, "output", []) or []:
            content_items = getattr(output_item, "content", []) or []

            for content_item in content_items:
                if getattr(content_item, "type", None) == "refusal":
                    refusal = getattr(content_item, "refusal", None)

                    if isinstance(refusal, str) and refusal.strip():
                        return refusal.strip()

                    return "The model refused to answer."

        return None

    @staticmethod
    def _validate_response_status(response: Any) -> None:
        """Reject failed or incomplete API responses."""

        status = getattr(response, "status", None)

        if status == "incomplete":
            details = getattr(response, "incomplete_details", None)
            reason = getattr(details, "reason", None)

            message = "The OpenAI response was incomplete."

            if reason:
                message += f" Reason: {reason}."

            raise OpenAIProviderIncompleteResponseError(message)

        if status != "completed":
            if status == "failed":
                raise OpenAIProviderError("The OpenAI API reported a failed response.")

            raise OpenAIProviderError(f"Unexpected OpenAI response status: {status!r}.")

    @staticmethod
    def _extract_error_code(exc: APIStatusError) -> str | None:
        """Extract a safe machine-readable error code from an API error."""

        body = getattr(exc, "body", None)

        if not isinstance(body, dict):
            return None

        error = body.get("error")

        if isinstance(error, dict):
            code = error.get("code")
        else:
            code = body.get("code")

        return code if isinstance(code, str) else None

    @classmethod
    def _raise_provider_error(cls, exc: Exception) -> None:
        """Translate SDK exceptions into stable provider exceptions."""

        if isinstance(exc, APITimeoutError):
            raise OpenAIProviderTimeoutError("The OpenAI request timed out.") from exc

        if isinstance(exc, APIConnectionError):
            raise OpenAIProviderConnectionError(
                "Could not connect to the OpenAI API."
            ) from exc

        if isinstance(exc, RateLimitError):
            error_code = cls._extract_error_code(exc)

            quota_codes = {
                "insufficient_quota",
                "billing_hard_limit_reached",
                "credit_balance_exhausted",
                "organization_usage_limit_exceeded",
                "organization_spend_limit_exceeded",
                "project_spend_limit_exceeded",
                "usage_limit_exceeded",
            }

            if error_code in quota_codes:
                raise OpenAIProviderQuotaError(
                    "The OpenAI API usage or billing quota has been reached.",
                    status_code=exc.status_code,
                    request_id=exc.request_id,
                    error_code=error_code,
                ) from exc

            raise OpenAIProviderRateLimitError(
                "The OpenAI API rate limit was reached.",
                status_code=exc.status_code,
                request_id=exc.request_id,
                error_code=error_code,
            ) from exc

        if isinstance(exc, (AuthenticationError, PermissionDeniedError)):
            raise OpenAIProviderAuthenticationError(
                "OpenAI rejected the API credentials or permissions.",
                status_code=exc.status_code,
                request_id=exc.request_id,
                error_code=cls._extract_error_code(exc),
            ) from exc

        if isinstance(
            exc,
            (
                BadRequestError,
                ConflictError,
                NotFoundError,
                UnprocessableEntityError,
            ),
        ):
            raise OpenAIProviderRequestError(
                "OpenAI rejected the generation request.",
                status_code=exc.status_code,
                request_id=exc.request_id,
                error_code=cls._extract_error_code(exc),
            ) from exc

        if isinstance(exc, InternalServerError):
            raise OpenAIProviderServerError(
                "The OpenAI service encountered a server-side error.",
                status_code=exc.status_code,
                request_id=exc.request_id,
                error_code=cls._extract_error_code(exc),
            ) from exc

        if isinstance(exc, APIStatusError):
            raise OpenAIProviderError(
                "The OpenAI API returned an unsuccessful response.",
                status_code=exc.status_code,
                request_id=exc.request_id,
                error_code=cls._extract_error_code(exc),
            ) from exc

        raise OpenAIProviderError("The OpenAI Responses API request failed.") from exc

    async def generate(self, request: GenerationRequest) -> GenerationOutput:
        """Generate a structured answer using supplied evidence only."""

        if not isinstance(request, GenerationRequest):
            raise ValueError("request must be a GenerationRequest instance.")

        grounded_prompt = build_grounded_prompt(request)

        messages = [
            {
                "role": message.role,
                "content": message.content,
            }
            for message in grounded_prompt.messages
        ]

        try:
            response = await self._client.responses.create(
                model=self._model,
                input=messages,
                max_output_tokens=self._max_output_tokens,
                text={
                    "format": {
                        "type": "json_schema",
                        "name": "grounded_answer",
                        "strict": True,
                        "schema": self.OUTPUT_SCHEMA,
                    }
                },
            )
        except Exception as exc:
            self._raise_provider_error(exc)

        self._validate_response_status(response)

        refusal = self._find_refusal(response)

        if refusal is not None:
            raise OpenAIProviderRefusalError("The model refused to answer the request.")

        output_text = getattr(response, "output_text", None)

        if not isinstance(output_text, str) or not output_text.strip():
            raise OpenAIProviderError("OpenAI returned an empty structured response.")

        try:
            output = GenerationOutput.model_validate_json(output_text)
        except ValidationError as exc:
            raise OpenAIProviderError(
                "OpenAI returned output that failed GenerationOutput validation."
            ) from exc

        usage = extract_generation_usage(
            response,
            configured_model=self._model,
        )

        return output.model_copy(update={"usage": usage})

    async def close(self) -> None:
        """Close the underlying asynchronous OpenAI client."""

        await self._client.close()
