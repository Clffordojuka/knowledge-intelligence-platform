
import asyncio
import json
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

import app.evaluation.semantic_judges.openai as judge_module
from app.evaluation.answer_quality_dataset import ExpectedBehavior
from app.evaluation.semantic_judges.base import (
    SemanticJudgeCitation,
    SemanticJudgeRequest,
)
from app.evaluation.semantic_judges.openai import (
    OpenAISemanticJudge,
    OpenAISemanticJudgeAuthenticationError,
    OpenAISemanticJudgeConnectionError,
    OpenAISemanticJudgeError,
    OpenAISemanticJudgeIncompleteResponseError,
    OpenAISemanticJudgeQuotaError,
    OpenAISemanticJudgeRateLimitError,
    OpenAISemanticJudgeRefusalError,
    OpenAISemanticJudgeRequestError,
    OpenAISemanticJudgeServerError,
    OpenAISemanticJudgeTimeoutError,
)


def make_request(
    *,
    expected_behavior: ExpectedBehavior = ExpectedBehavior.ANSWERABLE,
    citations: tuple[SemanticJudgeCitation, ...] | None = None,
) -> SemanticJudgeRequest:
    return SemanticJudgeRequest(
        question="What documents are required for a loan application?",
        expected_behavior=expected_behavior,
        required_facts=(
            "Applicants must provide proof of identity.",
        ),
        answer=(
            "Applicants must provide proof of identity.",
        )[0],
        answer_status="answered",
        citations=(
            citations
            if citations is not None
            else (
                SemanticJudgeCitation(
                    citation_id="C1",
                    filename="loan_policy.pdf",
                    evidence=(
                        "Applicants must provide proof of identity "
                        "when submitting a loan application."
                    ),
                    section_title="Application Requirements",
                    page_start=2,
                    page_end=2,
                ),
            )
        ),
    )


def make_assessment_payload() -> dict:
    return {
        "fact_assessments": [
            {
                "fact_index": 0,
                "status": "covered",
                "rationale": (
                    "The answer explicitly states the required identity "
                    "document requirement."
                ),
                "supporting_citation_ids": ["C1"],
            }
        ],
        "claim_assessments": [
            {
                "claim_index": 0,
                "claim": (
                    "Applicants must provide proof of identity."
                ),
                "status": "supported",
                "rationale": (
                    "The returned evidence directly supports the claim."
                ),
                "supporting_citation_ids": ["C1"],
            }
        ],
        "citation_assessments": [
            {
                "citation_id": "C1",
                "status": "relevant",
                "rationale": (
                    "The evidence directly addresses the required document."
                ),
                "supported_claim_indices": [0],
            }
        ],
        "scope_assessment": {
            "status": "focused",
            "rationale": "The answer stays within the question's scope.",
            "unnecessary_details": [],
        },
        "abstention_assessment": {
            "status": "not_applicable",
            "rationale": "The case is answerable.",
        },
        "observations": [],
    }


def make_response(
    *,
    payload: dict | None = None,
    output_text: str | None = None,
    status: str = "completed",
    output: list | None = None,
    incomplete_details=None,
):
    if output_text is None and payload is not None:
        output_text = json.dumps(payload)

    return SimpleNamespace(
        status=status,
        output_text=output_text,
        output=output or [],
        incomplete_details=incomplete_details,
    )


def make_judge(
    *,
    response=None,
    error: Exception | None = None,
):
    create = AsyncMock(
        return_value=response,
        side_effect=error,
    )

    client = SimpleNamespace(
        responses=SimpleNamespace(create=create),
        close=AsyncMock(),
    )

    judge = OpenAISemanticJudge(
        model="gpt-6-luna",
        client=client,
    )

    return judge, client, create


def make_http_response(status_code: int) -> httpx.Response:
    request = httpx.Request(
        "POST",
        "https://api.openai.com/v1/responses",
    )

    return httpx.Response(
        status_code=status_code,
        request=request,
        headers={"x-request-id": "req_semantic_test_123"},
    )


def make_rate_limit_error(
    code: str = "rate_limit_exceeded",
) -> RateLimitError:
    return RateLimitError(
        "Rate limit reached.",
        response=make_http_response(429),
        body={"error": {"code": code}},
    )


def test_judge_returns_valid_assessment():
    response = make_response(payload=make_assessment_payload())
    judge, _, create = make_judge(response=response)

    assessment = asyncio.run(judge.assess(make_request()))

    assert assessment.fact_assessments[0].status == "covered"
    assert assessment.claim_assessments[0].status == "supported"
    assert assessment.citation_assessments[0].citation_id == "C1"
    assert assessment.scope_assessment.status == "focused"

    create.assert_awaited_once()


def test_judge_sends_strict_structured_output_request():
    response = make_response(payload=make_assessment_payload())
    judge, _, create = make_judge(response=response)

    asyncio.run(judge.assess(make_request()))

    kwargs = create.call_args.kwargs

    assert kwargs["model"] == "gpt-6-luna"
    assert kwargs["max_output_tokens"] == 2400

    output_format = kwargs["text"]["format"]

    assert output_format["type"] == "json_schema"
    assert output_format["name"] == (
        "semantic_answer_quality_assessment"
    )
    assert output_format["strict"] is True
    assert output_format["schema"] is OpenAISemanticJudge.OUTPUT_SCHEMA

    assert len(kwargs["input"]) == 2


def test_judge_accepts_insufficient_evidence_case():
    payload = make_assessment_payload()
    payload["abstention_assessment"] = {
        "status": "appropriate_abstention",
        "rationale": (
            "The answer correctly explains that the supplied evidence "
            "does not establish the requested information."
        ),
    }

    request = make_request(
        expected_behavior=ExpectedBehavior.INSUFFICIENT_EVIDENCE,
        citations=(),
    )
    payload["fact_assessments"][0]["supporting_citation_ids"] = []
    payload["claim_assessments"] = []
    payload["citation_assessments"] = []

    response = make_response(payload=payload)
    judge, _, _ = make_judge(response=response)

    assessment = asyncio.run(judge.assess(request))

    assert (
        assessment.abstention_assessment.status
        == "appropriate_abstention"
    )
    assert assessment.citation_assessments == []


def test_judge_accepts_clarification_required_case():
    request = make_request(
        expected_behavior=ExpectedBehavior.CLARIFICATION_REQUIRED,
        citations=(),
    )

    payload = make_assessment_payload()
    payload["fact_assessments"][0]["supporting_citation_ids"] = []
    payload["claim_assessments"] = []
    payload["citation_assessments"] = []
    payload["abstention_assessment"] = {
        "status": "not_applicable",
        "rationale": (
            "The API does not expose a clarification-required status."
        ),
    }
    payload["observations"] = [
        "Clarification behavior cannot be directly assessed."
    ]

    judge, _, _ = make_judge(
        response=make_response(payload=payload)
    )

    assessment = asyncio.run(judge.assess(request))

    assert assessment.abstention_assessment.status == "not_applicable"
    assert len(assessment.observations) == 1


def test_judge_rejects_invalid_json():
    judge, _, _ = make_judge(
        response=make_response(output_text="{invalid json")
    )

    with pytest.raises(
        OpenAISemanticJudgeError,
        match="schema validation",
    ):
        asyncio.run(judge.assess(make_request()))


def test_judge_rejects_schema_invalid_output():
    payload = make_assessment_payload()
    payload["scope_assessment"]["status"] = "excellent"

    judge, _, _ = make_judge(
        response=make_response(payload=payload)
    )

    with pytest.raises(
        OpenAISemanticJudgeError,
        match="schema validation",
    ):
        asyncio.run(judge.assess(make_request()))


def test_judge_rejects_missing_required_fact_assessment():
    payload = make_assessment_payload()
    payload["fact_assessments"] = []

    judge, _, _ = make_judge(
        response=make_response(payload=payload)
    )

    with pytest.raises(
        OpenAISemanticJudgeError,
        match="invalid case references",
    ):
        asyncio.run(judge.assess(make_request()))


def test_judge_rejects_invented_citation_reference():
    payload = make_assessment_payload()
    payload["fact_assessments"][0]["supporting_citation_ids"] = [
        "C999"
    ]

    judge, _, _ = make_judge(
        response=make_response(payload=payload)
    )

    with pytest.raises(
        OpenAISemanticJudgeError,
        match="invalid case references",
    ):
        asyncio.run(judge.assess(make_request()))


def test_judge_rejects_missing_citation_assessment():
    payload = make_assessment_payload()
    payload["citation_assessments"] = []

    judge, _, _ = make_judge(
        response=make_response(payload=payload)
    )

    with pytest.raises(
        OpenAISemanticJudgeError,
        match="invalid case references",
    ):
        asyncio.run(judge.assess(make_request()))


def test_judge_rejects_unknown_claim_reference():
    payload = make_assessment_payload()
    payload["citation_assessments"][0]["supported_claim_indices"] = [
        99
    ]

    judge, _, _ = make_judge(
        response=make_response(payload=payload)
    )

    with pytest.raises(
        OpenAISemanticJudgeError,
        match="schema validation",
    ):
        asyncio.run(judge.assess(make_request()))


def test_judge_rejects_empty_output():
    judge, _, _ = make_judge(
        response=make_response(output_text="  ")
    )

    with pytest.raises(
        OpenAISemanticJudgeError,
        match="empty semantic evaluation response",
    ):
        asyncio.run(judge.assess(make_request()))


def test_judge_detects_refusal():
    refusal_output = [
        SimpleNamespace(
            content=[
                SimpleNamespace(
                    type="refusal",
                    refusal="I cannot perform this evaluation.",
                )
            ]
        )
    ]

    judge, _, _ = make_judge(
        response=make_response(output=refusal_output)
    )

    with pytest.raises(OpenAISemanticJudgeRefusalError):
        asyncio.run(judge.assess(make_request()))


def test_judge_detects_incomplete_response():
    response = make_response(
        status="incomplete",
        incomplete_details=SimpleNamespace(reason="max_output_tokens"),
    )

    judge, _, _ = make_judge(response=response)

    with pytest.raises(
        OpenAISemanticJudgeIncompleteResponseError,
        match="max_output_tokens",
    ):
        asyncio.run(judge.assess(make_request()))


def test_judge_rejects_failed_response():
    judge, _, _ = make_judge(
        response=make_response(status="failed")
    )

    with pytest.raises(
        OpenAISemanticJudgeError,
        match="failed semantic evaluation",
    ):
        asyncio.run(judge.assess(make_request()))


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
            OpenAISemanticJudgeTimeoutError,
        ),
        (
            APIConnectionError(
                request=httpx.Request(
                    "POST",
                    "https://api.openai.com/v1/responses",
                )
            ),
            OpenAISemanticJudgeConnectionError,
        ),
        (
            AuthenticationError(
                "Invalid API key.",
                response=make_http_response(401),
                body={"error": {"code": "invalid_api_key"}},
            ),
            OpenAISemanticJudgeAuthenticationError,
        ),
        (
            BadRequestError(
                "Invalid request.",
                response=make_http_response(400),
                body={"error": {"code": "invalid_request_error"}},
            ),
            OpenAISemanticJudgeRequestError,
        ),
        (
            InternalServerError(
                "Internal server error.",
                response=make_http_response(500),
                body={"error": {"code": "internal_error"}},
            ),
            OpenAISemanticJudgeServerError,
        ),
        (
            make_rate_limit_error(),
            OpenAISemanticJudgeRateLimitError,
        ),
        (
            make_rate_limit_error("insufficient_quota"),
            OpenAISemanticJudgeQuotaError,
        ),
    ],
)
def test_judge_translates_sdk_errors(error, expected_exception):
    judge, _, _ = make_judge(error=error)

    with pytest.raises(expected_exception) as exc_info:
        asyncio.run(judge.assess(make_request()))

    assert exc_info.value.__cause__ is error


def test_judge_preserves_http_status_and_request_id():
    judge, _, _ = make_judge(
        error=make_rate_limit_error()
    )

    with pytest.raises(
        OpenAISemanticJudgeRateLimitError
    ) as exc_info:
        asyncio.run(judge.assess(make_request()))

    assert exc_info.value.status_code == 429
    assert exc_info.value.request_id == "req_semantic_test_123"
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
def test_judge_classifies_quota_errors(quota_code):
    judge, _, _ = make_judge(
        error=make_rate_limit_error(quota_code)
    )

    with pytest.raises(OpenAISemanticJudgeQuotaError):
        asyncio.run(judge.assess(make_request()))


def test_judge_closes_injected_client():
    judge, client, _ = make_judge(
        response=make_response(payload=make_assessment_payload())
    )

    asyncio.run(judge.close())

    client.close.assert_awaited_once()


def test_judge_uses_configured_sdk_timeout_and_retries(monkeypatch):
    fake_client = SimpleNamespace(
        responses=SimpleNamespace(create=AsyncMock()),
        close=AsyncMock(),
    )
    client_factory = Mock(return_value=fake_client)

    monkeypatch.setattr(
        judge_module,
        "AsyncOpenAI",
        client_factory,
    )

    judge = OpenAISemanticJudge(
        model="evaluation-model",
        api_key="test-key",
        timeout=60.0,
        max_retries=3,
        max_output_tokens=3000,
    )

    client_factory.assert_called_once_with(
        api_key="test-key",
        timeout=60.0,
        max_retries=3,
    )

    assert judge is not None


def test_judge_allows_zero_sdk_retries(monkeypatch):
    fake_client = SimpleNamespace(
        responses=SimpleNamespace(create=AsyncMock()),
        close=AsyncMock(),
    )
    client_factory = Mock(return_value=fake_client)

    monkeypatch.setattr(
        judge_module,
        "AsyncOpenAI",
        client_factory,
    )

    OpenAISemanticJudge(
        model="evaluation-model",
        api_key="test-key",
        max_retries=0,
    )

    assert client_factory.call_args.kwargs["max_retries"] == 0


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"model": " "}, "model"),
        ({"timeout": 0}, "timeout"),
        ({"timeout": True}, "timeout"),
        ({"max_retries": -1}, "max_retries"),
        ({"max_retries": True}, "max_retries"),
        ({"max_output_tokens": 0}, "max_output_tokens"),
        ({"max_output_tokens": True}, "max_output_tokens"),
    ],
)
def test_judge_rejects_invalid_configuration(kwargs, message):
    defaults = {
        "model": "evaluation-model",
        "client": SimpleNamespace(
            responses=SimpleNamespace(create=AsyncMock()),
            close=AsyncMock(),
        ),
    }
    defaults.update(kwargs)

    with pytest.raises(ValueError, match=message):
        OpenAISemanticJudge(**defaults)


def test_judge_rejects_non_judge_request():
    judge, _, create = make_judge(
        response=make_response(payload=make_assessment_payload())
    )

    with pytest.raises(
        ValueError,
        match="SemanticJudgeRequest",
    ):
        asyncio.run(judge.assess(object()))

    create.assert_not_awaited()
