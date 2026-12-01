
import asyncio

import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.generation.dependencies import (
    UnconfiguredGenerationProvider,
    close_generation_provider,
    create_generation_provider,
    create_generation_service,
)
from app.generation.service import GenerationService


def test_missing_api_key_returns_unconfigured_provider():
    config = Settings(_env_file=None, openai_api_key=None)

    provider = create_generation_provider(config)

    assert isinstance(provider, UnconfiguredGenerationProvider)


def test_unconfigured_provider_raises_clear_error():
    from app.generation.base import GenerationProviderNotConfiguredError
    from app.generation.schemas import GenerationRequest

    async def run_test():
        provider = UnconfiguredGenerationProvider()
        request = GenerationRequest(
            question="What is the policy?",
            evidence=(
                {
                    "citation_id": "C1",
                    "text": "Example evidence.",
                },
            ),
        )

        with pytest.raises(GenerationProviderNotConfiguredError):
            await provider.generate(request)

    asyncio.run(run_test())


def test_configured_key_constructs_openai_provider(monkeypatch):
    import app.generation.dependencies as dependencies

    captured = {}

    class FakeOpenAIProvider:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr(
        dependencies,
        "OpenAIProvider",
        FakeOpenAIProvider,
    )

    config = Settings(
        _env_file=None,
        openai_api_key=SecretStr("test-secret-key"),
        openai_model="gpt-6-luna",
        openai_timeout_seconds=45.0,
        openai_max_retries=3,
        openai_max_output_tokens=900,
    )

    provider = create_generation_provider(config)

    assert isinstance(provider, FakeOpenAIProvider)
    assert captured == {
        "api_key": "test-secret-key",
        "model": "gpt-6-luna",
        "timeout": 45.0,
        "max_retries": 3,
        "max_output_tokens": 900,
    }


def test_create_generation_service_returns_service_and_provider():
    config = Settings(_env_file=None, openai_api_key=None)

    service, provider = create_generation_service(config)

    assert isinstance(service, GenerationService)
    assert isinstance(provider, UnconfiguredGenerationProvider)


def test_close_generation_provider_closes_async_client():
    class FakeProvider:
        def __init__(self):
            self.closed = False

        async def close(self):
            self.closed = True

    async def run_test():
        provider = FakeProvider()

        await close_generation_provider(provider)

        assert provider.closed is True

    asyncio.run(run_test())


def test_close_generation_provider_supports_provider_without_close():
    async def run_test():
        provider = UnconfiguredGenerationProvider()

        await close_generation_provider(provider)

    asyncio.run(run_test())
