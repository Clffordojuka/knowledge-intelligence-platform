import asyncio

import pytest

import app.generation.service as generation_service_module
from app.generation.schemas import (
    GenerationEvidence,
    GenerationOutput,
    GenerationRequest,
)
from app.generation.service import (
    GenerationCallDiagnostics,
    GenerationService,
    GenerationServiceError,
)


def make_request() -> GenerationRequest:
    return GenerationRequest(
        question="What identification must a borrower provide?",
        evidence=(
            GenerationEvidence(
                citation_id="C1",
                text="The borrower must provide a valid national identity document.",
            ),
        ),
    )


def make_output() -> GenerationOutput:
    return GenerationOutput(
        answer="The borrower must provide a valid national identity document.",
        citation_ids=("C1",),
        insufficient_evidence=False,
    )


class SuccessfulProvider:
    async def generate(
        self,
        request: GenerationRequest,
    ) -> GenerationOutput:
        assert isinstance(request, GenerationRequest)
        return make_output()


class FailingProvider:
    async def generate(
        self,
        request: GenerationRequest,
    ) -> GenerationOutput:
        raise RuntimeError("Provider connection failed.")


class InvalidOutputProvider:
    async def generate(
        self,
        request: GenerationRequest,
    ):
        return {"answer": "This is not a validated output."}


class InvalidOutputObjectProvider:
    async def generate(
        self,
        request: GenerationRequest,
    ):
        return object()


def test_generation_service_returns_validated_output():
    service = GenerationService(SuccessfulProvider())

    output = asyncio.run(service.generate(make_request()))

    assert isinstance(output, GenerationOutput)
    assert output.answer == (
        "The borrower must provide a valid national identity document."
    )
    assert output.citation_ids == ("C1",)
    assert output.insufficient_evidence is False


def test_generation_service_passes_request_to_provider():
    received_requests = []

    class CapturingProvider:
        async def generate(
            self,
            request: GenerationRequest,
        ) -> GenerationOutput:
            received_requests.append(request)
            return make_output()

    request = make_request()
    service = GenerationService(CapturingProvider())

    asyncio.run(service.generate(request))

    assert received_requests == [request]


def test_generation_service_rejects_invalid_provider():
    with pytest.raises(
        ValueError,
        match="asynchronous generate method",
    ):
        GenerationService(object())


def test_generation_service_rejects_invalid_request():
    service = GenerationService(SuccessfulProvider())

    with pytest.raises(
        ValueError,
        match="GenerationRequest",
    ):
        asyncio.run(service.generate(object()))


def test_generation_service_wraps_provider_failure():
    service = GenerationService(FailingProvider())

    with pytest.raises(
        GenerationServiceError,
        match="provider failed",
    ) as exc_info:
        asyncio.run(service.generate(make_request()))

    assert isinstance(exc_info.value.__cause__, RuntimeError)
    assert str(exc_info.value.__cause__) == "Provider connection failed."


def test_generation_service_rejects_dictionary_output():
    service = GenerationService(InvalidOutputProvider())

    with pytest.raises(
        GenerationServiceError,
        match="invalid output type",
    ):
        asyncio.run(service.generate(make_request()))


def test_generation_service_rejects_unexpected_output_object():
    service = GenerationService(InvalidOutputObjectProvider())

    with pytest.raises(
        GenerationServiceError,
        match="invalid output type",
    ):
        asyncio.run(service.generate(make_request()))


def test_generation_service_preserves_insufficient_evidence_output():
    class InsufficientEvidenceProvider:
        async def generate(
            self,
            request: GenerationRequest,
        ) -> GenerationOutput:
            return GenerationOutput(
                answer="The supplied documents do not contain enough evidence.",
                citation_ids=(),
                insufficient_evidence=True,
            )

    service = GenerationService(InsufficientEvidenceProvider())

    output = asyncio.run(service.generate(make_request()))

    assert output.insufficient_evidence is True
    assert output.citation_ids == ()


def test_generation_service_records_provider_call_duration(
    monkeypatch,
):
    timestamps = iter((10.0, 10.125))
    monkeypatch.setattr(
        generation_service_module,
        "perf_counter",
        lambda: next(timestamps),
        raising=False,
    )

    diagnostics = GenerationCallDiagnostics()
    service = GenerationService(SuccessfulProvider())

    output = asyncio.run(
        service.generate(
            make_request(),
            diagnostics=diagnostics,
        )
    )

    assert isinstance(output, GenerationOutput)
    assert diagnostics.provider_call_ms == pytest.approx(125.0)


def test_generation_service_records_provider_failure_duration(
    monkeypatch,
):
    timestamps = iter((20.0, 20.250))
    monkeypatch.setattr(
        generation_service_module,
        "perf_counter",
        lambda: next(timestamps),
        raising=False,
    )

    diagnostics = GenerationCallDiagnostics()
    service = GenerationService(FailingProvider())

    with pytest.raises(
        GenerationServiceError,
        match="provider failed",
    ):
        asyncio.run(
            service.generate(
                make_request(),
                diagnostics=diagnostics,
            )
        )

    assert diagnostics.provider_call_ms == pytest.approx(250.0)
