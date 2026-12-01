
import asyncio
import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from openai import AsyncOpenAI

from app.generation.providers.openai import (
    OpenAIProvider,
    OpenAIProviderIncompleteResponseError,
    OpenAIProviderRateLimitError,
    OpenAIProviderRefusalError,
)
from app.generation.schemas import (
    GenerationEvidence,
    GenerationOutput,
    GenerationRequest,
)

TEST_API_KEY = "test-only-secret-key"
TEST_MODEL = "test-model"


def make_request() -> GenerationRequest:
    return GenerationRequest(
        question="What documents are required for a loan application?",
        evidence=(
            GenerationEvidence(
                citation_id="C1",
                text=(
                    "Applicants must provide proof of identity "
                    "and income."
                ),
            ),
        ),
    )


def make_output_text() -> str:
    return json.dumps(
        {
            "answer": (
                "Applicants must provide proof of identity and income."
            ),
            "citation_ids": ["C1"],
            "insufficient_evidence": False,
        }
    )


def make_response_payload(
    *,
    status: str = "completed",
    output: list[dict[str, Any]] | None = None,
    incomplete_details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "id": "resp_mock_123",
        "object": "response",
        "created_at": 1764600000,
        "status": status,
        "error": None,
        "incomplete_details": incomplete_details,
        "instructions": None,
        "max_output_tokens": 1200,
        "model": TEST_MODEL,
        "output": output or [
            {
                "id": "msg_mock_123",
                "type": "message",
                "status": "completed",
                "role": "assistant",
                "content": [
                    {
                        "type": "output_text",
                        "text": make_output_text(),
                        "annotations": [],
                    }
                ],
            }
        ],
        "parallel_tool_calls": True,
        "previous_response_id": None,
        "reasoning": {"effort": None, "summary": None},
        "store": False,
        "temperature": 1.0,
        "text": {
            "format": {
                "type": "json_schema",
                "name": "grounded_answer",
                "schema": {
                    "type": "object",
                    "properties": {
                        "answer": {"type": "string"},
                        "citation_ids": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                        "insufficient_evidence": {"type": "boolean"},
                    },
                    "required": [
                        "answer",
                        "citation_ids",
                        "insufficient_evidence",
                    ],
                    "additionalProperties": False,
                },
                "strict": True,
            }
        },
        "tool_choice": "auto",
        "tools": [],
        "top_p": 1.0,
        "truncation": "disabled",
        "usage": {
            "input_tokens": 100,
            "input_tokens_details": {"cached_tokens": 0},
            "output_tokens": 30,
            "output_tokens_details": {"reasoning_tokens": 0},
            "total_tokens": 130,
        },
        "metadata": {},
        "background": False,
    }


def run_with_mock_sdk(
    handler: Callable[[httpx.Request], httpx.Response],
    operation: Callable[[OpenAIProvider], Any],
) -> Any:
    async def run() -> Any:
        transport = httpx.MockTransport(handler)
        http_client = httpx.AsyncClient(transport=transport)

        sdk_client = AsyncOpenAI(
            api_key=TEST_API_KEY,
            base_url="https://mock-openai.test/v1",
            http_client=http_client,
            max_retries=0,
        )

        provider = OpenAIProvider(
            model=TEST_MODEL,
            max_output_tokens=1200,
            client=sdk_client,
        )

        try:
            return await operation(provider)
        finally:
            await provider.close()

    return asyncio.run(run())


def test_real_sdk_handles_successful_structured_response():
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.method
        captured["url"] = str(request.url)
        captured["authorization"] = request.headers.get("authorization")
        captured["body"] = json.loads(request.content)

        return httpx.Response(
            status_code=200,
            headers={
                "content-type": "application/json",
                "x-request-id": "req_mock_success",
            },
            json=make_response_payload(),
        )

    result = run_with_mock_sdk(
        handler,
        lambda provider: provider.generate(make_request()),
    )

    assert isinstance(result, GenerationOutput)
    assert result.answer == (
        "Applicants must provide proof of identity and income."
    )
    assert result.citation_ids == ("C1",)
    assert result.insufficient_evidence is False

    assert captured["method"] == "POST"
    assert captured["url"] == (
        "https://mock-openai.test/v1/responses"
    )
    assert captured["authorization"] == f"Bearer {TEST_API_KEY}"

    request_body = captured["body"]

    assert request_body["model"] == TEST_MODEL
    assert request_body["max_output_tokens"] == 1200
    assert request_body["text"]["format"]["type"] == "json_schema"
    assert request_body["text"]["format"]["strict"] is True

    serialized_input = json.dumps(request_body["input"])

    assert "What documents are required for a loan application?" in (
        serialized_input
    )
    assert "Applicants must provide proof of identity and income." in (
        serialized_input
    )


def test_real_sdk_rate_limit_becomes_provider_rate_limit_error():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status_code=429,
            headers={
                "content-type": "application/json",
                "x-request-id": "req_mock_rate_limit",
            },
            json={
                "error": {
                    "message": "Rate limit reached.",
                    "type": "requests",
                    "param": None,
                    "code": "rate_limit_exceeded",
                }
            },
        )

    with pytest.raises(OpenAIProviderRateLimitError) as exc_info:
        run_with_mock_sdk(
            handler,
            lambda provider: provider.generate(make_request()),
        )

    error = exc_info.value

    assert error.status_code == 429
    assert error.request_id == "req_mock_rate_limit"
    assert error.error_code == "rate_limit_exceeded"
    assert TEST_API_KEY not in str(error)


def test_real_sdk_refusal_becomes_provider_refusal_error():
    refusal_output = [
        {
            "id": "msg_refusal_123",
            "type": "message",
            "status": "completed",
            "role": "assistant",
            "content": [
                {
                    "type": "refusal",
                    "refusal": "I cannot answer this request.",
                }
            ],
        }
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status_code=200,
            headers={"content-type": "application/json"},
            json=make_response_payload(output=refusal_output),
        )

    with pytest.raises(OpenAIProviderRefusalError):
        run_with_mock_sdk(
            handler,
            lambda provider: provider.generate(make_request()),
        )


def test_real_sdk_incomplete_response_becomes_provider_error():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status_code=200,
            headers={"content-type": "application/json"},
            json=make_response_payload(
                status="incomplete",
                output=[],
                incomplete_details={"reason": "max_output_tokens"},
            ),
        )

    with pytest.raises(
        OpenAIProviderIncompleteResponseError,
        match="max_output_tokens",
    ):
        run_with_mock_sdk(
            handler,
            lambda provider: provider.generate(make_request()),
        )
