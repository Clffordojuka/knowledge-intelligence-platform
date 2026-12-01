
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from openai import (
    APIConnectionError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    InternalServerError,
    RateLimitError,
)

import app.generation.providers.openai as openai_provider_module
from app.generation.providers.openai import (
    OpenAIProvider,
    OpenAIProviderAuthenticationError,
    OpenAIProviderConnectionError,
    OpenAIProviderError,
    OpenAIProviderQuotaError,
    OpenAIProviderRateLimitError,
    OpenAIProviderRequestError,
    OpenAIProviderServerError,
    OpenAIProviderTimeoutError,
)
from app.generation.schemas import GenerationEvidence, GenerationRequest


def make_request() -> GenerationRequest:
    return GenerationRequest(
        question="What documents are required for a loan application?",
        evidence=(
            GenerationEvidence(
                citation_id="C1",
                text="Applicants must provide proof of identity and income.",
            ),
        ),
    )


def make_provider_with_error(error: Exception):
    create = AsyncMock(side_effect=error)

    client = SimpleNamespace(
        responses=SimpleNamespace(create=create),
        close=AsyncMock(),
    )

    provider = OpenAIProvider(
        model="gpt-6-luna",
        max_output_tokens=1200,
        client=client,
    )

    return provider, client, create


def make_http_response(status_code: int) -> httpx.Response:
    request = httpx.Request(
        "POST",
        "https://api.openai.com/v1/responses",
    )

    return httpx.Response(
        status_code=status_code,
        request=request,
        headers={"x-request-id": "req_test_123"},
    )


def make_rate_limit_error(
    code: str = "rate_limit_exceeded",
) -> RateLimitError:
    return RateLimitError(
        "Rate limit reached.",
        response=make_http_response(429),
        body={"error": {"code": code}},
    )


@pytest.mark.parametrize(
    ("error", "expected_exception"),
    [
        (
            APITimeoutError(
                request=httpx.Request(
                    "POST",
                    "https://api.openai.com/v1/responses",
                )
            ),
            OpenAIProviderTimeoutError,
        ),
        (
            APIConnectionError(
                request=httpx.Request(
                    "POST",
                    "https://api.openai.com/v1/responses",
                )
            ),
            OpenAIProviderConnectionError,
        ),
        (
            AuthenticationError(
                "Invalid API key.",
                response=make_http_response(401),
                body={"error": {"code": "invalid_api_key"}},
            ),
            OpenAIProviderAuthenticationError,
        ),
        (
            BadRequestError(
                "Invalid request.",
                response=make_http_response(400),
                body={"error": {"code": "invalid_request_error"}},
            ),
            OpenAIProviderRequestError,
        ),
        (
            InternalServerError(
                "Internal server error.",
                response=make_http_response(500),
                body={"error": {"code": "internal_error"}},
            ),
            OpenAIProviderServerError,
        ),
        (
            make_rate_limit_error(),
            OpenAIProviderRateLimitError,
        ),
        (
            make_rate_limit_error("insufficient_quota"),
            OpenAIProviderQuotaError,
        ),
    ],
)
def test_provider_translates_sdk_errors(error, expected_exception):
    provider, _, _ = make_provider_with_error(error)

    with pytest.raises(expected_exception) as exc_info:
        import asyncio

        asyncio.run(provider.generate(make_request()))

    assert exc_info.value.__cause__ is error


def test_provider_preserves_http_status_and_request_id():
    provider, _, _ = make_provider_with_error(make_rate_limit_error())

    with pytest.raises(OpenAIProviderRateLimitError) as exc_info:
        import asyncio

        asyncio.run(provider.generate(make_request()))

    assert exc_info.value.status_code == 429
    assert exc_info.value.request_id == "req_test_123"
    assert exc_info.value.error_code == "rate_limit_exceeded"


@pytest.mark.parametrize(
    "quota_code",
    [
        "insufficient_quota",
        "billing_hard_limit_reached",
        "credit_balance_exhausted",
        "organization_usage_limit_exceeded",
        "organization_spend_limit_exceeded",
        "project_spend_limit_exceeded",
        "usage_limit_exceeded",
    ],
)
def test_provider_classifies_billing_and_quota_errors(quota_code):
    provider, _, _ = make_provider_with_error(
        make_rate_limit_error(quota_code)
    )

    with pytest.raises(OpenAIProviderQuotaError):
        import asyncio

        asyncio.run(provider.generate(make_request()))


def test_provider_classifies_unknown_status_errors():
    error = httpx.Response(
        418,
        request=httpx.Request(
            "POST",
            "https://api.openai.com/v1/responses",
        ),
    )

    from openai import APIStatusError

    sdk_error = APIStatusError(
        "Unexpected API status.",
        response=error,
        body={"error": {"code": "unexpected_error"}},
    )

    provider, _, _ = make_provider_with_error(sdk_error)

    with pytest.raises(OpenAIProviderError) as exc_info:
        import asyncio

        asyncio.run(provider.generate(make_request()))

    assert exc_info.value.status_code == 418
    assert exc_info.value.error_code == "unexpected_error"


def test_provider_uses_configured_sdk_timeout_and_retries(monkeypatch):
    fake_client = SimpleNamespace(
        responses=SimpleNamespace(create=AsyncMock()),
        close=AsyncMock(),
    )
    client_factory = Mock(return_value=fake_client)

    monkeypatch.setattr(
        openai_provider_module,
        "AsyncOpenAI",
        client_factory,
    )

    provider = OpenAIProvider(
        model="gpt-6-luna",
        max_output_tokens=1200,
        api_key="test-key",
        timeout=45.0,
        max_retries=4,
    )

    client_factory.assert_called_once_with(
        api_key="test-key",
        timeout=45.0,
        max_retries=4,
    )

    assert provider is not None


def test_provider_allows_zero_sdk_retries(monkeypatch):
    fake_client = SimpleNamespace(
        responses=SimpleNamespace(create=AsyncMock()),
        close=AsyncMock(),
    )
    client_factory = Mock(return_value=fake_client)

    monkeypatch.setattr(
        openai_provider_module,
        "AsyncOpenAI",
        client_factory,
    )

    OpenAIProvider(
        model="gpt-6-luna",
        max_output_tokens=1200,
        api_key="test-key",
        max_retries=0,
    )

    assert client_factory.call_args.kwargs["max_retries"] == 0


def test_provider_rejects_boolean_retry_count():
    with pytest.raises(ValueError, match="max_retries"):
        OpenAIProvider(
            model="gpt-6-luna",
            max_output_tokens=1200,
            api_key="test-key",
            max_retries=True,
        )
