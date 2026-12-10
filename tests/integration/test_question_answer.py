from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_rag_service
from app.generation.rag_service import RAGServiceError
from app.generation.schemas import Citation, QuestionAnswerResponse
from app.main import app


class FakeRAGService:
    """Deterministic RAG service test double."""

    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.received_question = None
        self.received_document_id = None
        self.received_document_ids = None

    async def answer(
        self,
        question,
        *,
        document_id=None,
        document_ids=None,
    ):
        self.received_question = question
        self.received_document_id = document_id
        self.received_document_ids = document_ids

        if self.error is not None:
            raise self.error

        return self.response


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()


def make_answer_response():
    document_id = uuid4()
    chunk_id = uuid4()

    citation = Citation(
        citation_id="C1",
        document_id=document_id,
        filename="credit_policy.txt",
        section_title="Repayment Capacity",
        page_start=1,
        page_end=1,
        chunk_ids=(chunk_id,),
        evidence="Applicants must demonstrate repayment capacity.",
    )

    return QuestionAnswerResponse(
        question="What must applicants demonstrate?",
        answer="Applicants must demonstrate repayment capacity.",
        status="answered",
        citations=(citation,),
    )


def test_ask_question_returns_grounded_answer(client):
    service = FakeRAGService(response=make_answer_response())
    app.dependency_overrides[get_rag_service] = lambda: service

    response = client.post(
        "/questions/ask",
        json={"question": "What must applicants demonstrate?"},
    )

    assert response.status_code == 200

    body = response.json()

    assert body["status"] == "answered"
    assert body["answer"] == ("Applicants must demonstrate repayment capacity.")
    assert len(body["citations"]) == 1
    assert body["citations"][0]["citation_id"] == "C1"
    assert service.received_question == ("What must applicants demonstrate?")


def test_ask_question_passes_single_document_filter(client):
    document_id = uuid4()
    service = FakeRAGService(response=make_answer_response())
    app.dependency_overrides[get_rag_service] = lambda: service

    response = client.post(
        "/questions/ask",
        json={
            "question": "What does the policy require?",
            "document_id": str(document_id),
        },
    )

    assert response.status_code == 200
    assert service.received_document_id == document_id
    assert service.received_document_ids is None


def test_ask_question_passes_multiple_document_filters(client):
    document_ids = [uuid4(), uuid4()]
    service = FakeRAGService(response=make_answer_response())
    app.dependency_overrides[get_rag_service] = lambda: service

    response = client.post(
        "/questions/ask",
        json={
            "question": "What do the documents require?",
            "document_ids": [str(item) for item in document_ids],
        },
    )

    assert response.status_code == 200
    assert service.received_document_id is None
    assert service.received_document_ids == tuple(document_ids)


def test_ask_question_returns_insufficient_evidence(client):
    response_body = QuestionAnswerResponse(
        question="What is the interest rate?",
        answer=(
            "The available documents do not contain sufficient "
            "information to answer this question."
        ),
        status="insufficient_evidence",
        citations=(),
    )

    service = FakeRAGService(response=response_body)
    app.dependency_overrides[get_rag_service] = lambda: service

    response = client.post(
        "/questions/ask",
        json={"question": "What is the interest rate?"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "insufficient_evidence"
    assert response.json()["citations"] == []


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"question": ""},
        {"question": "   "},
        {"question": "A" * 4001},
        {
            "question": "What is required?",
            "document_id": str(uuid4()),
            "document_ids": [str(uuid4())],
        },
        {
            "question": "What is required?",
            "document_ids": [],
        },
    ],
)
def test_ask_question_rejects_invalid_requests(client, payload):
    response = client.post("/questions/ask", json=payload)

    assert response.status_code == 422


def test_ask_question_rejects_duplicate_document_ids(client):
    document_id = str(uuid4())

    response = client.post(
        "/questions/ask",
        json={
            "question": "What is required?",
            "document_ids": [document_id, document_id],
        },
    )

    assert response.status_code == 422


def test_ask_question_returns_gateway_error_for_rag_failure(client):
    service = FakeRAGService(
        error=RAGServiceError(
            stage="generation",
            message="Sensitive internal provider error.",
        )
    )
    app.dependency_overrides[get_rag_service] = lambda: service

    response = client.post(
        "/questions/ask",
        json={"question": "What does the policy require?"},
    )

    assert response.status_code == 502
    assert response.json()["detail"] == (
        "The question-answering service could not complete the request."
    )
    assert "Sensitive internal provider error" not in response.text


def test_ask_question_returns_503_when_provider_is_not_configured(client):
    service = FakeRAGService(
        error=RAGServiceError(
            stage="provider_unavailable",
            message="No generation provider is configured.",
        )
    )
    app.dependency_overrides[get_rag_service] = lambda: service

    response = client.post(
        "/questions/ask",
        json={"question": "What does the policy require?"},
    )

    assert response.status_code == 503
    assert response.json()["detail"] == (
        "Question answering is not configured with a generation provider."
    )


def test_ask_question_returns_safe_500_for_unexpected_failure(caplog):
    import logging

    service = FakeRAGService(error=RuntimeError("Sensitive internal database failure."))
    app.dependency_overrides[get_rag_service] = lambda: service

    try:
        with TestClient(app, raise_server_exceptions=False) as test_client:
            with caplog.at_level(logging.ERROR, logger="app.main"):
                response = test_client.post(
                    "/questions/ask",
                    json={"question": "What does the policy require?"},
                )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 500
    assert response.json()["detail"] == "An unexpected internal server error occurred."
    assert "Sensitive internal database failure" not in response.text

    assert any(
        "Unhandled application error" in record.getMessage()
        and "RuntimeError" in record.getMessage()
        and "/questions/ask" in record.getMessage()
        for record in caplog.records
    )
