
import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.generation.providers.openai import (
    OpenAIProvider,
    OpenAIProviderError,
    OpenAIProviderIncompleteResponseError,
    OpenAIProviderRefusalError,
)
from app.generation.schemas import (
    GenerationEvidence,
    GenerationOutput,
    GenerationRequest,
)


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


def make_output_text(
    *,
    answer: str = "Applicants must provide proof of identity and income.",
    citation_ids: list[str] | None = None,
    insufficient_evidence: bool = False,
) -> str:
    return json.dumps(
        {
            "answer": answer,
            "citation_ids": citation_ids if citation_ids is not None else ["C1"],
            "insufficient_evidence": insufficient_evidence,
        }
    )


def make_response(
    *,
    status: str = "completed",
    output_text: str | None = None,
    output: list | None = None,
    incomplete_details=None,
    error=None,
):
    return SimpleNamespace(
        status=status,
        output_text=output_text,
        output=output or [],
        incomplete_details=incomplete_details,
        error=error,
    )


def make_provider(response):
    create = AsyncMock(return_value=response)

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


def test_provider_returns_generation_output_for_valid_response():
    response = make_response(output_text=make_output_text())
    provider, _, _ = make_provider(response)

    result = asyncio.run(provider.generate(make_request()))

    assert isinstance(result, GenerationOutput)
    assert result.answer == (
        "Applicants must provide proof of identity and income."
    )
    assert result.citation_ids == ("C1",)
    assert result.insufficient_evidence is False


def test_provider_rejects_invalid_json():
    response = make_response(output_text='{"answer": invalid json}')
    provider, _, _ = make_provider(response)

    with pytest.raises(
        OpenAIProviderError,
        match="failed GenerationOutput validation",
    ):
        asyncio.run(provider.generate(make_request()))


def test_provider_rejects_schema_invalid_output():
    response = make_response(
        output_text=make_output_text(citation_ids=["INVALID"])
    )
    provider, _, _ = make_provider(response)

    with pytest.raises(
        OpenAIProviderError,
        match="failed GenerationOutput validation",
    ):
        asyncio.run(provider.generate(make_request()))


def test_provider_rejects_empty_output():
    response = make_response(output_text="   ")
    provider, _, _ = make_provider(response)

    with pytest.raises(
        OpenAIProviderError,
        match="empty structured response",
    ):
        asyncio.run(provider.generate(make_request()))


def test_provider_rejects_refusal_response():
    refusal_item = SimpleNamespace(
        type="refusal",
        refusal="I cannot help with this request.",
    )
    message = SimpleNamespace(content=[refusal_item])
    response = make_response(output=[message])
    provider, _, _ = make_provider(response)

    with pytest.raises(OpenAIProviderRefusalError):
        asyncio.run(provider.generate(make_request()))


def test_provider_rejects_incomplete_response():
    response = make_response(
        status="incomplete",
        incomplete_details=SimpleNamespace(reason="max_output_tokens"),
    )
    provider, _, _ = make_provider(response)

    with pytest.raises(
        OpenAIProviderIncompleteResponseError,
        match="max_output_tokens",
    ):
        asyncio.run(provider.generate(make_request()))


def test_provider_rejects_failed_response():
    response = make_response(status="failed")
    provider, _, _ = make_provider(response)

    with pytest.raises(
        OpenAIProviderError,
        match="reported a failed response",
    ):
        asyncio.run(provider.generate(make_request()))


@pytest.mark.parametrize(
    "status",
    ["queued", "in_progress", "cancelled", None],
)
def test_provider_rejects_unexpected_response_status(status):
    response = make_response(status=status)
    provider, _, _ = make_provider(response)

    with pytest.raises(
        OpenAIProviderError,
        match="Unexpected OpenAI response status",
    ):
        asyncio.run(provider.generate(make_request()))


def test_provider_rejects_invalid_request_type():
    response = make_response(output_text=make_output_text())
    provider, _, _ = make_provider(response)

    with pytest.raises(ValueError, match="GenerationRequest"):
        asyncio.run(provider.generate({"question": "Invalid request"}))


def test_provider_sends_structured_output_request():
    response = make_response(output_text=make_output_text())
    provider, _, create = make_provider(response)

    asyncio.run(provider.generate(make_request()))

    create.assert_awaited_once()

    request_arguments = create.await_args.kwargs

    assert request_arguments["model"] == "gpt-6-luna"
    assert request_arguments["max_output_tokens"] == 1200
    assert request_arguments["text"]["format"]["type"] == "json_schema"
    assert request_arguments["text"]["format"]["strict"] is True
    assert (
        request_arguments["text"]["format"]["schema"]
        == OpenAIProvider.OUTPUT_SCHEMA
    )


def test_provider_closes_injected_client():
    response = make_response(output_text=make_output_text())
    provider, client, _ = make_provider(response)

    asyncio.run(provider.close())

    client.close.assert_awaited_once()
