
"""OpenAI Responses API implementation of the semantic judge."""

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

from app.evaluation.answer_quality_semantic_schemas import (
    SemanticAnswerQualityAssessment,
    validate_semantic_assessment_references,
)
from app.evaluation.semantic_judges.base import (
    SemanticJudgeRequest,
)
from app.evaluation.semantic_judges.prompts import (
    build_semantic_judge_prompt,
)


class OpenAISemanticJudgeError(RuntimeError):
    """Base exception for OpenAI semantic judge failures."""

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


class OpenAISemanticJudgeRefusalError(OpenAISemanticJudgeError):
    """Raised when the model refuses an evaluation request."""


class OpenAISemanticJudgeIncompleteResponseError(OpenAISemanticJudgeError):
    """Raised when the model response is incomplete."""


class OpenAISemanticJudgeTimeoutError(OpenAISemanticJudgeError):
    """Raised when an OpenAI evaluation request times out."""


class OpenAISemanticJudgeConnectionError(OpenAISemanticJudgeError):
    """Raised when a connection to OpenAI fails."""


class OpenAISemanticJudgeRateLimitError(OpenAISemanticJudgeError):
    """Raised when OpenAI rate limits an evaluation request."""


class OpenAISemanticJudgeQuotaError(OpenAISemanticJudgeError):
    """Raised when API billing or usage quota is exhausted."""


class OpenAISemanticJudgeAuthenticationError(OpenAISemanticJudgeError):
    """Raised when OpenAI rejects authentication or permissions."""


class OpenAISemanticJudgeRequestError(OpenAISemanticJudgeError):
    """Raised when OpenAI rejects an evaluation request."""


class OpenAISemanticJudgeServerError(OpenAISemanticJudgeError):
    """Raised when OpenAI encounters a server-side failure."""


class OpenAISemanticJudge:
    """OpenAI Responses API implementation of SemanticJudge.

    The OpenAI SDK handles bounded retries for eligible transient failures.
    This provider translates the final SDK exception into an application-level
    exception without introducing a second retry loop.
    """

    OUTPUT_SCHEMA: dict[str, Any] = {
        "type": "object",
        "properties": {
            "fact_assessments": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "fact_index": {"type": "integer"},
                        "status": {
                            "type": "string",
                            "enum": [
                                "covered",
                                "partial",
                                "not_covered",
                                "uncertain",
                            ],
                        },
                        "rationale": {"type": "string"},
                        "supporting_citation_ids": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                    },
                    "required": [
                        "fact_index",
                        "status",
                        "rationale",
                        "supporting_citation_ids",
                    ],
                    "additionalProperties": False,
                },
            },
            "claim_assessments": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "claim_index": {"type": "integer"},
                        "claim": {"type": "string"},
                        "status": {
                            "type": "string",
                            "enum": [
                                "supported",
                                "partially_supported",
                                "unsupported",
                                "uncertain",
                            ],
                        },
                        "rationale": {"type": "string"},
                        "supporting_citation_ids": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                    },
                    "required": [
                        "claim_index",
                        "claim",
                        "status",
                        "rationale",
                        "supporting_citation_ids",
                    ],
                    "additionalProperties": False,
                },
            },
            "citation_assessments": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "citation_id": {"type": "string"},
                        "status": {
                            "type": "string",
                            "enum": [
                                "relevant",
                                "partially_relevant",
                                "irrelevant",
                                "uncertain",
                            ],
                        },
                        "rationale": {"type": "string"},
                        "supported_claim_indices": {
                            "type": "array",
                            "items": {"type": "integer"},
                        },
                    },
                    "required": [
                        "citation_id",
                        "status",
                        "rationale",
                        "supported_claim_indices",
                    ],
                    "additionalProperties": False,
                },
            },
            "scope_assessment": {
                "type": "object",
                "properties": {
                    "status": {
                        "type": "string",
                        "enum": [
                            "focused",
                            "partially_over_scoped",
                            "over_scoped",
                            "uncertain",
                        ],
                    },
                    "rationale": {"type": "string"},
                    "unnecessary_details": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                },
                "required": [
                    "status",
                    "rationale",
                    "unnecessary_details",
                ],
                "additionalProperties": False,
            },
            "abstention_assessment": {
                "type": "object",
                "properties": {
                    "status": {
                        "type": "string",
                        "enum": [
                            "appropriate_abstention",
                            "inappropriate_answer",
                            "partial_abstention",
                            "uncertain",
                            "not_applicable",
                        ],
                    },
                    "rationale": {"type": "string"},
                },
                "required": ["status", "rationale"],
                "additionalProperties": False,
            },
            "observations": {
                "type": "array",
                "items": {"type": "string"},
            },
        },
        "required": [
            "fact_assessments",
            "claim_assessments",
            "citation_assessments",
            "scope_assessment",
            "abstention_assessment",
            "observations",
        ],
        "additionalProperties": False,
    }

    def __init__(
        self,
        *,
        model: str,
        api_key: str | None = None,
        timeout: float = 45.0,
        max_retries: int = 2,
        max_output_tokens: int = 2400,
        client: AsyncOpenAI | None = None,
    ) -> None:
        if not isinstance(model, str) or not model.strip():
            raise ValueError("OpenAI evaluation model must be non-empty.")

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

        if (
            isinstance(max_output_tokens, bool)
            or not isinstance(max_output_tokens, int)
            or max_output_tokens <= 0
        ):
            raise ValueError("max_output_tokens must be a positive integer.")

        if client is None and (
            not isinstance(api_key, str) or not api_key.strip()
        ):
            raise ValueError("An OpenAI API key is required.")

        self._model = model.strip()
        self._max_output_tokens = max_output_tokens

        self._client = (
            client
            if client is not None
            else AsyncOpenAI(
                api_key=api_key,
                timeout=float(timeout),
                max_retries=max_retries,
            )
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

                    return "The model refused the evaluation request."

        return None

    @staticmethod
    def _validate_response_status(response: Any) -> None:
        """Reject failed or incomplete API responses."""

        status = getattr(response, "status", None)

        if status == "incomplete":
            details = getattr(response, "incomplete_details", None)
            reason = getattr(details, "reason", None)

            message = "The OpenAI semantic evaluation response was incomplete."

            if reason:
                message += f" Reason: {reason}."

            raise OpenAISemanticJudgeIncompleteResponseError(message)

        if status != "completed":
            if status == "failed":
                raise OpenAISemanticJudgeError(
                    "The OpenAI API reported a failed semantic evaluation."
                )

            raise OpenAISemanticJudgeError(
                f"Unexpected OpenAI response status: {status!r}."
            )

    @staticmethod
    def _extract_error_code(exc: APIStatusError) -> str | None:
        """Extract a safe machine-readable error code."""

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
        """Translate SDK exceptions into semantic judge exceptions."""

        if isinstance(exc, APITimeoutError):
            raise OpenAISemanticJudgeTimeoutError(
                "The OpenAI semantic evaluation request timed out."
            ) from exc

        if isinstance(exc, APIConnectionError):
            raise OpenAISemanticJudgeConnectionError(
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
                raise OpenAISemanticJudgeQuotaError(
                    "The OpenAI API usage or billing quota has been reached.",
                    status_code=exc.status_code,
                    request_id=exc.request_id,
                    error_code=error_code,
                ) from exc

            raise OpenAISemanticJudgeRateLimitError(
                "The OpenAI API rate limit was reached.",
                status_code=exc.status_code,
                request_id=exc.request_id,
                error_code=error_code,
            ) from exc

        if isinstance(exc, (AuthenticationError, PermissionDeniedError)):
            raise OpenAISemanticJudgeAuthenticationError(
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
            raise OpenAISemanticJudgeRequestError(
                "OpenAI rejected the semantic evaluation request.",
                status_code=exc.status_code,
                request_id=exc.request_id,
                error_code=cls._extract_error_code(exc),
            ) from exc

        if isinstance(exc, InternalServerError):
            raise OpenAISemanticJudgeServerError(
                "The OpenAI service encountered a server-side error.",
                status_code=exc.status_code,
                request_id=exc.request_id,
                error_code=cls._extract_error_code(exc),
            ) from exc

        if isinstance(exc, APIStatusError):
            raise OpenAISemanticJudgeError(
                "The OpenAI API returned an unsuccessful response.",
                status_code=exc.status_code,
                request_id=exc.request_id,
                error_code=cls._extract_error_code(exc),
            ) from exc

        raise OpenAISemanticJudgeError(
            "The OpenAI semantic evaluation request failed."
        ) from exc

    async def assess(
        self,
        request: SemanticJudgeRequest,
    ) -> SemanticAnswerQualityAssessment:
        """Assess one answer using its supplied facts and returned evidence."""

        if not isinstance(request, SemanticJudgeRequest):
            raise ValueError(
                "request must be a SemanticJudgeRequest instance."
            )

        prompt = build_semantic_judge_prompt(request)

        messages = [
            {
                "role": message.role,
                "content": message.content,
            }
            for message in prompt.messages
        ]

        try:
            response = await self._client.responses.create(
                model=self._model,
                input=messages,
                max_output_tokens=self._max_output_tokens,
                text={
                    "format": {
                        "type": "json_schema",
                        "name": "semantic_answer_quality_assessment",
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
            raise OpenAISemanticJudgeRefusalError(
                "The model refused the semantic evaluation request."
            )

        output_text = getattr(response, "output_text", None)

        if not isinstance(output_text, str) or not output_text.strip():
            raise OpenAISemanticJudgeError(
                "OpenAI returned an empty semantic evaluation response."
            )

        try:
            assessment = SemanticAnswerQualityAssessment.model_validate_json(
                output_text
            )
        except ValidationError as exc:
            raise OpenAISemanticJudgeError(
                "OpenAI returned output that failed semantic assessment "
                "schema validation."
            ) from exc

        try:
            validate_semantic_assessment_references(
                assessment,
                required_fact_count=len(request.required_facts),
                citation_ids=[
                    citation.citation_id for citation in request.citations
                ],
            )
        except ValueError as exc:
            raise OpenAISemanticJudgeError(
                "OpenAI returned an assessment with invalid case references."
            ) from exc

        return assessment

    async def close(self) -> None:
        """Close the underlying asynchronous OpenAI client."""

        await self._client.close()