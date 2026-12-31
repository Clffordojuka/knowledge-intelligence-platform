"""Real document-to-answer handler contracts on disposable dependencies.

Reindexing and question routes remain locked in the served application.
This in-process handler harness retains storage, retrieval and generation
acceptance; real authenticated reads are covered by the authorization suite.
"""

import re
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.api.routes.documents import get_document_upload_principal
from app.api.routes.documents import router as documents_router
from app.api.routes.questions import router as questions_router
from app.core.config import settings
from app.database.models import Chunk, Document, UserAccount
from app.database.session import SessionLocal
from app.generation import dependencies as generation_dependencies
from app.generation.schemas import GenerationOutput, GenerationRequest

PRIMARY_FILENAME = "falcon_transfer_policy.txt"
DISTRACTOR_FILENAME = "peregrine_transfer_policy.txt"
PRIMARY_SENTENCE = "Every Falcon archive transfer requires approval code AMBER-741."
DISTRACTOR_SENTENCE = (
    "Every Peregrine archive transfer requires approval code VIOLET-902."
)
PRIMARY_CONTENT = f"1. Falcon archive transfers\n\n{PRIMARY_SENTENCE}\n"
DISTRACTOR_CONTENT = (
    f"1. Peregrine archive transfers\n\n{DISTRACTOR_SENTENCE}\n"
)
QUESTION = "What approval code must be used for a Falcon archive transfer?"
ABSTENTION = "The supplied evidence does not establish the requested requirement."
INVALID_ID = "C99999"


class EvidenceBoundProvider:
    """Return a sentence only when that sentence is present in actual evidence."""

    def __init__(self):
        self.requests: list[GenerationRequest] = []
        self.unknown_citation = False

    async def generate(self, request: GenerationRequest) -> GenerationOutput:
        self.requests.append(request)
        if request.question == QUESTION:
            for item in request.evidence:
                match = re.search(re.escape(PRIMARY_SENTENCE), item.text)
                if match is not None:
                    citation_id = (
                        INVALID_ID if self.unknown_citation else item.citation_id
                    )
                    return GenerationOutput(
                        answer=match.group(0),
                        citation_ids=(citation_id,),
                    )
        return GenerationOutput(answer=ABSTENTION, insufficient_evidence=True)


@dataclass(frozen=True)
class Corpus:
    primary: UUID
    distractor: UUID
    group_id: UUID


def _upload(client, filename: str, content: str, group_id: UUID) -> UUID:
    response = client.post(
        "/documents",
        params={"group_id": str(group_id)},
        files={"file": (filename, content.encode("utf-8"), "text/plain")},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["filename"] == filename
    assert body["status"] == "completed"
    assert body["indexing_status"] == "completed"
    assert body["chunk_count"] > 0
    return UUID(body["id"])


@pytest.fixture(scope="module")
def contract_app(contract_application_factory):
    return contract_application_factory(documents_router, questions_router)


@pytest.fixture(scope="module")
def corpus(
    isolated_qdrant, contract_app, upload_identity_factory, remove_upload_test_groups
):
    # This contract harness uses a real persisted contributor, group and
    # session, while the production HTTP guard is tested separately.
    with SessionLocal() as db:
        group_id, principal = upload_identity_factory(db)
    contract_app.dependency_overrides[get_document_upload_principal] = lambda: principal
    try:
        with TestClient(contract_app) as client:
            primary = _upload(client, PRIMARY_FILENAME, PRIMARY_CONTENT, group_id)
            distractor = _upload(
                client, DISTRACTOR_FILENAME, DISTRACTOR_CONTENT, group_id
            )
        assert primary != distractor
        yield Corpus(primary=primary, distractor=distractor, group_id=group_id)
    finally:
        contract_app.dependency_overrides.pop(get_document_upload_principal, None)
        remove_upload_test_groups([group_id])
        with SessionLocal() as db, db.begin():
            db.execute(delete(UserAccount).where(UserAccount.id == principal.user_id))


@pytest.fixture
def provider():
    return EvidenceBoundProvider()


@pytest.fixture
def client(corpus, provider, monkeypatch, contract_app):
    # Replace only the external provider factory. The shared provider
    # lifespan, GenerationService, get_rag_service and retrieval remain active.
    monkeypatch.setattr(
        generation_dependencies,
        "create_generation_provider",
        lambda config: provider,
    )
    assert set(contract_app.dependency_overrides) == {get_document_upload_principal}
    with TestClient(contract_app) as test_client:
        yield test_client


def _relational_snapshot():
    with SessionLocal() as session:
        documents = list(session.scalars(select(Document)).all())
        chunks = list(session.scalars(select(Chunk)).all())
        return {doc.id: doc for doc in documents}, {chunk.id: chunk for chunk in chunks}


def _vector_snapshot(qdrant):
    collection = settings.qdrant_collection_name
    points, offset = qdrant.scroll(
        collection_name=collection,
        limit=100,
        with_payload=True,
        with_vectors=False,
    )
    assert offset is None, "The small synthetic corpus must fit one scroll page."
    assert qdrant.count(collection_name=collection, exact=True).count == len(points)
    return {str(point.id): point.payload for point in points}


def _ask(client, scope=None):
    response = client.post(
        "/questions/ask",
        json={"question": QUESTION, **(scope or {})},
        headers={"X-Correlation-ID": "kip-system-grounded-answer"},
    )
    assert response.headers["X-Correlation-ID"] == "kip-system-grounded-answer"
    return response


def test_upload_persists_consistent_relational_and_vector_data(
    client, corpus, isolated_qdrant
):
    documents, chunks = _relational_snapshot()
    points = _vector_snapshot(isolated_qdrant)

    assert set(documents) == {corpus.primary, corpus.distractor}
    assert set(points) == {str(chunk_id) for chunk_id in chunks}
    assert chunks

    expected = {
        corpus.primary: (PRIMARY_FILENAME, PRIMARY_SENTENCE),
        corpus.distractor: (DISTRACTOR_FILENAME, DISTRACTOR_SENTENCE),
    }
    for doc_id, (filename, sentence) in expected.items():
        document = documents[doc_id]
        assert document.filename == filename
        assert document.status == document.indexing_status == "completed"
        path = Path(document.storage_path).resolve()
        assert path.is_relative_to(Path(settings.upload_storage_dir).resolve())
        assert path.is_file()

        matching = [chunk for chunk in chunks.values() if chunk.document_id == doc_id]
        assert matching
        assert any(sentence in chunk.content for chunk in matching)

        # Upload ownership is explicit; read identity is not bypassed.
        assert document.group_id == corpus.group_id
        detail = client.get(f"/documents/{doc_id}")
        assert detail.status_code == 401
        assert detail.json() == {"detail": "Authentication is required."}

        for chunk in matching:
            payload = points[str(chunk.id)]
            assert payload is not None
            assert payload["chunk_id"] == str(chunk.id)
            assert payload["document_id"] == str(doc_id)
            assert payload["filename"] == filename
            assert payload["chunk_index"] == chunk.chunk_index
            assert payload["section_title"] == chunk.section_title
            assert payload["content"] == chunk.content
            assert payload["page_start"] == chunk.page_start
            assert payload["page_end"] == chunk.page_end

    listing = client.get("/documents", params={"limit": 10, "offset": 0})
    assert listing.status_code == 401
    assert listing.json() == {"detail": "Authentication is required."}


def test_duplicate_upload_does_not_create_documents_or_points(
    client, corpus, isolated_qdrant
):
    before_docs, before_chunks = _relational_snapshot()
    before_points = _vector_snapshot(isolated_qdrant)

    response = client.post(
        "/documents",
        params={"group_id": str(corpus.group_id)},
        files={
            "file": (
                "duplicate_falcon.txt",
                PRIMARY_CONTENT.encode("utf-8"),
                "text/plain",
            )
        },
    )
    assert response.status_code == 409, response.text

    after_docs, after_chunks = _relational_snapshot()
    assert set(after_docs) == set(before_docs) == {corpus.primary, corpus.distractor}
    assert set(after_chunks) == set(before_chunks)
    assert _vector_snapshot(isolated_qdrant) == before_points


def test_reindexing_is_idempotent(client, corpus, isolated_qdrant):
    before_docs, before_chunks = _relational_snapshot()
    before_points = _vector_snapshot(isolated_qdrant)

    response = client.post(f"/documents/{corpus.primary}/index")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["indexing_status"] == "completed"
    assert body["chunk_count"] == sum(
        chunk.document_id == corpus.primary for chunk in before_chunks.values()
    )

    after_docs, after_chunks = _relational_snapshot()
    assert set(after_docs) == set(before_docs)
    assert set(after_chunks) == set(before_chunks)
    assert _vector_snapshot(isolated_qdrant) == before_points


@pytest.mark.parametrize("scope_kind", ["corpus", "document_id", "document_ids"])
def test_grounded_answer_uses_real_retrieved_evidence(
    client, corpus, provider, scope_kind
):
    scope = {}
    if scope_kind == "document_id":
        scope = {"document_id": str(corpus.primary)}
    elif scope_kind == "document_ids":
        scope = {"document_ids": [str(corpus.primary)]}

    response = _ask(client, scope)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["question"] == QUESTION
    assert body["status"] == "answered"
    assert body["answer"] == PRIMARY_SENTENCE
    assert len(body["citations"]) == 1

    assert len(provider.requests) == 1
    request = provider.requests[0]
    assert request.question == QUESTION
    texts = "\n".join(item.text for item in request.evidence)
    assert PRIMARY_SENTENCE in texts
    if scope_kind != "corpus":
        # Check evidence before generation, not merely the returned citations.
        assert "VIOLET-902" not in texts
        assert "Peregrine" not in texts

    citation = body["citations"][0]
    assert citation["document_id"] == str(corpus.primary)
    assert citation["filename"] == PRIMARY_FILENAME
    assert PRIMARY_SENTENCE in citation["evidence"]
    assert any(
        item.citation_id == citation["citation_id"] and PRIMARY_SENTENCE in item.text
        for item in request.evidence
    )

    _, chunks = _relational_snapshot()
    assert citation["chunk_ids"]
    cited_chunks = [chunks[UUID(chunk_id)] for chunk_id in citation["chunk_ids"]]
    assert all(chunk.document_id == corpus.primary for chunk in cited_chunks)
    assert any(PRIMARY_SENTENCE in chunk.content for chunk in cited_chunks)
    assert citation["page_start"] == min(chunk.page_start for chunk in cited_chunks)
    assert citation["page_end"] == max(chunk.page_end for chunk in cited_chunks)
    assert all(
        citation["section_title"] == chunk.section_title for chunk in cited_chunks
    )


def test_out_of_scope_evidence_cannot_supply_answer(client, corpus, provider):
    response = _ask(client, {"document_id": str(corpus.distractor)})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "insufficient_evidence"
    assert body["answer"] == ABSTENTION
    assert body["citations"] == []

    assert len(provider.requests) == 1
    texts = "\n".join(item.text for item in provider.requests[0].evidence)
    assert DISTRACTOR_SENTENCE in texts
    assert "AMBER-741" not in texts
    assert PRIMARY_SENTENCE not in texts


def test_empty_retrieval_scope_bypasses_generation(client, provider):
    response = _ask(client, {"document_id": str(uuid4())})
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "insufficient_evidence"
    assert response.json()["citations"] == []
    assert provider.requests == []


def test_unknown_generated_citation_is_rejected_safely(client, corpus, provider):
    provider.unknown_citation = True
    response = _ask(client, {"document_id": str(corpus.primary)})

    assert len(provider.requests) == 1
    assert any(
        PRIMARY_SENTENCE in item.text for item in provider.requests[0].evidence
    )
    assert response.status_code == 502
    assert response.json() == {
        "detail": "The question-answering service could not complete the request."
    }
    assert INVALID_ID not in response.text
    assert PRIMARY_SENTENCE not in response.text
