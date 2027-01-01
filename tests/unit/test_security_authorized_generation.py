"""Authorization and integrity checks at both sides of provider invocation."""

import asyncio
import logging
from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, delete, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.base import Base
from app.database.models import AuthSession, Chunk, Document, GroupMembership
from app.generation import authorized_rag_service
from app.generation.authorized_rag_service import AuthorizedRAGService
from app.generation.base import GenerationProviderNotConfiguredError
from app.generation.rag_service import INSUFFICIENT_EVIDENCE_ANSWER, RAGServiceError
from app.generation.schemas import GenerationOutput
from app.generation.service import GenerationService
from app.retrieval import authorized_pipeline
from app.retrieval.authorized_search import (
    AuthorizedHybridResult,
    RetrievalIntegrityError,
)
from app.retrieval.fusion import HybridSearchResult
from app.retrieval.pipeline import RetrievalPipelineConfig
from app.security.document_access import (
    DocumentAccessDeniedError,
    DocumentAccessUnavailableError,
)
from app.security.retrieval_access import resolve_retrieval_scope
from app.security.route_policy import EndpointAccess, permits_platform_operation

QUESTION = "What is the synthetic approval code?"
ALLOWED = "Approved synthetic evidence: AMBER-741."
OTHER = "Other included synthetic evidence: BLUE-592."
PRIVATE = "PRIVATE-SYNTHETIC-EVIDENCE-999"


@pytest.fixture
def corpus(upload_identity_factory, monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            allowed_group, actor = upload_identity_factory(db)
            foreign_group, foreign_actor = upload_identity_factory(db)
            candidates = []
            for group, name, content in (
                (allowed_group, "first.txt", ALLOWED),
                (allowed_group, "second.txt", OTHER),
                (foreign_group, "foreign.txt", PRIVATE),
            ):
                doc = Document(
                    id=uuid4(),
                    group_id=group,
                    filename=name,
                    content_type="text/plain",
                    file_size_bytes=len(content),
                    sha256=uuid4().hex + uuid4().hex,
                    storage_path=f"synthetic/{name}",
                    status="completed",
                    indexing_status="completed",
                )
                db.add(doc)
                db.flush()
                chunk = Chunk(
                    id=uuid4(), document_id=doc.id, chunk_index=0,
                    content=content, section_title="Synthetic section",
                    page_start=1, page_end=1,
                )
                db.add(chunk)
                db.flush()
                candidates.append(
                    HybridSearchResult(
                        chunk_id=chunk.id, document_id=doc.id,
                        chunk_index=0, content=content, filename=name,
                        page_start=1, page_end=1, rrf_score=0.03,
                        semantic_score=0.8, bm25_score=3.0,
                        section_title=chunk.section_title,
                    )
                )
            db.commit()

            def search(db, principal, query, **kwargs):
                scope = resolve_retrieval_scope(
                    db, principal,
                    document_id=kwargs.get("document_id"),
                    document_ids=kwargs.get("document_ids"),
                )
                chunks = tuple(
                    item for item in candidates
                    if item.document_id in scope.document_ids
                )[:kwargs["limit"]]
                return AuthorizedHybridResult(scope=scope, chunks=chunks)

            monkeypatch.setattr(
                authorized_pipeline, "search_authorized_hybrid_chunks", search
            )
            yield SimpleNamespace(
                db=db, actor=actor, foreign_actor=foreign_actor,
                allowed_group=allowed_group, foreign_group=foreign_group,
                first=candidates[0], second=candidates[1], foreign=candidates[2],
            )
    finally:
        engine.dispose()


class Provider:
    def __init__(self, *, output=None, callback=None):
        self.requests = []
        self.output = output
        self.callback = callback

    async def generate(self, request):
        self.requests.append(request.model_copy(deep=True))
        if self.callback is not None:
            self.callback(request)
        if self.output is not None:
            return self.output
        return GenerationOutput(answer=ALLOWED, citation_ids=("C1",))


def _approve(_db, _principal, _request, _sources):
    # Synthetic test provider only; there is no real approval policy here.
    return True


def _service(corpus, provider, **kwargs):
    kwargs.setdefault("transfer_gate", _approve)
    return AuthorizedRAGService(
        corpus.db, GenerationService(provider), **kwargs
    )


def _answer(corpus, provider, *, service_options=None, **scope):
    service = _service(corpus, provider, **(service_options or {}))
    return asyncio.run(service.answer(corpus.actor, QUESTION, **scope))


def _revoke(corpus):
    corpus.db.execute(
        delete(GroupMembership).where(
            GroupMembership.group_id == corpus.allowed_group,
            GroupMembership.user_id == corpus.actor.user_id,
        )
    )
    corpus.db.commit()


@pytest.mark.parametrize("selection", ["all", "one", "many"])
def test_only_included_authorized_evidence_reaches_provider(corpus, selection):
    provider = Provider()
    scope = {}
    if selection == "one":
        scope["document_id"] = corpus.first.document_id
    if selection == "many":
        scope["document_ids"] = [
            corpus.first.document_id, corpus.second.document_id
        ]
    response = _answer(corpus, provider, **scope)
    assert response.status == "answered"
    assert response.answer == ALLOWED
    assert len(provider.requests) == 1
    request = provider.requests[0]
    assert request.question == QUESTION
    texts = tuple(item.text for item in request.evidence)
    assert texts == ((ALLOWED,) if selection == "one" else (ALLOWED, OTHER))
    assert PRIVATE not in repr(response)
    assert PRIVATE not in repr(request)
    citation = response.citations[0]
    assert citation.document_id == corpus.first.document_id
    assert citation.chunk_ids == (corpus.first.chunk_id,)
    assert citation.filename == "first.txt"
    assert citation.page_start == 1
    assert citation.section_title == "Synthetic section"
    assert citation.evidence == ALLOWED


def test_truncated_evidence_is_exactly_what_provider_and_citation_receive(corpus):
    provider = Provider(output=GenerationOutput(answer="AMBER", citation_ids=("C1",)))
    response = _answer(
        corpus, provider,
        document_id=corpus.first.document_id,
        service_options={
            "pipeline_config": RetrievalPipelineConfig(max_context_chars=60)
        },
    )
    text = provider.requests[0].evidence[0].text
    assert 0 < len(text) < len(ALLOWED)
    assert ALLOWED.startswith(text)
    assert response.citations[0].evidence == text


@pytest.mark.parametrize("decision", [None, False, 1, "approved"])
def test_missing_or_non_boolean_transfer_approval_never_calls_provider(
    corpus, decision
):
    provider = Provider()
    gate = None if decision is None else Mock(return_value=decision)
    with pytest.raises(RAGServiceError) as raised:
        _answer(corpus, provider, service_options={"transfer_gate": gate})
    assert raised.value.stage == "transfer_policy"
    assert provider.requests == []


def test_transfer_policy_error_does_not_leak_details(corpus, caplog):
    provider = Provider()
    gate = Mock(side_effect=RAGServiceError("transfer_policy", PRIVATE))
    with pytest.raises(RAGServiceError) as raised, caplog.at_level(logging.INFO):
        _answer(corpus, provider, service_options={"transfer_gate": gate})
    assert raised.value.stage == "transfer_policy"
    assert PRIVATE not in str(raised.value)
    assert PRIVATE not in caplog.text
    assert provider.requests == []


@pytest.mark.parametrize(
    "scope_kind", ["foreign", "mixed", "empty", "duplicate", "both"]
)
def test_invalid_explicit_scope_never_calls_provider(corpus, scope_kind):
    provider = Provider()
    first, foreign = corpus.first.document_id, corpus.foreign.document_id
    scopes = {
        "foreign": {"document_id": foreign},
        "mixed": {"document_ids": [first, foreign]},
        "empty": {"document_ids": []},
        "duplicate": {"document_ids": [first, first]},
        "both": {"document_id": first, "document_ids": [first]},
    }
    with pytest.raises(DocumentAccessDeniedError):
        _answer(corpus, provider, **scopes[scope_kind])
    assert provider.requests == []


def test_empty_scope_bypasses_policy_and_provider(corpus):
    _revoke(corpus)
    provider = Provider()
    gate = Mock(side_effect=AssertionError("Gate must not run"))
    response = _answer(corpus, provider, service_options={"transfer_gate": gate})
    assert response.status == "insufficient_evidence"
    assert response.answer == INSUFFICIENT_EVIDENCE_ANSWER
    assert response.citations == ()
    assert provider.requests == []
    gate.assert_not_called()


def test_no_included_evidence_bypasses_policy_and_provider(corpus):
    provider = Provider()
    gate = Mock(side_effect=AssertionError("Gate must not run"))
    response = _answer(
        corpus, provider, service_options={
            "transfer_gate": gate,
            "pipeline_config": RetrievalPipelineConfig(max_context_chars=1),
        },
    )
    assert response.status == "insufficient_evidence"
    assert response.citations == ()
    assert provider.requests == []
    gate.assert_not_called()


@pytest.mark.parametrize("kind", ["wrong_principal", "wrong_query", "forged_context"])
def test_tampered_retrieval_result_never_reaches_provider(corpus, kind):
    def runner(db, principal, question, **kwargs):
        result = authorized_pipeline.run_authorized_retrieval_pipeline(
            db, principal, question, **kwargs
        )
        if kind == "wrong_principal":
            return replace(
                result, scope=resolve_retrieval_scope(db, corpus.foreign_actor)
            )
        if kind == "wrong_query":
            return replace(result, query=PRIVATE)
        assembled = replace(result.assembled_context, content=PRIVATE)
        return replace(result, assembled_context=assembled)

    provider = Provider()
    with pytest.raises(RetrievalIntegrityError):
        _answer(corpus, provider, service_options={"retrieval_runner": runner})
    assert provider.requests == []


@pytest.mark.parametrize("kind", ["text", "document", "filename", "chunk"])
def test_forged_citation_bundle_never_reaches_provider(corpus, monkeypatch, kind):
    build = authorized_rag_service.build_citation_bundle

    def corrupt(question, assembled):
        bundle = build(question, assembled)
        if kind == "text":
            bundle.request.evidence[0].text = PRIVATE
        elif kind == "document":
            bundle.citations[0].document_id = corpus.foreign.document_id
        elif kind == "filename":
            bundle.citations[0].filename = "forged.txt"
        else:
            bundle.citations[0].chunk_ids = (corpus.foreign.chunk_id,)
        return bundle

    monkeypatch.setattr(authorized_rag_service, "build_citation_bundle", corrupt)
    provider = Provider()
    with pytest.raises(RetrievalIntegrityError):
        _answer(corpus, provider)
    assert provider.requests == []


@pytest.mark.parametrize("kind", ["revoke", "alter_request"])
def test_transfer_gate_cannot_use_a_stale_or_mutated_request(corpus, kind):
    def gate(_db, _principal, request, _sources):
        if kind == "revoke":
            _revoke(corpus)
        else:
            request.evidence[0].text = PRIVATE
        return True

    provider = Provider()
    error = DocumentAccessDeniedError if kind == "revoke" else RetrievalIntegrityError
    with pytest.raises(error):
        _answer(corpus, provider, service_options={"transfer_gate": gate})
    assert provider.requests == []


@pytest.mark.parametrize(
    "kind", ["grant", "content", "filename", "indexing", "database"]
)
def test_live_scope_and_evidence_are_rechecked_after_inflight_generation(
    corpus, monkeypatch, kind
):
    def change(_request):
        if kind == "grant":
            _revoke(corpus)
        elif kind == "content":
            corpus.db.execute(
                update(Chunk).where(Chunk.id == corpus.second.chunk_id)
                .values(content=PRIVATE)
            )
        elif kind == "filename":
            corpus.db.execute(
                update(Document).where(Document.id == corpus.first.document_id)
                .values(filename="renamed.txt")
            )
        elif kind == "indexing":
            corpus.db.execute(
                update(Document).where(Document.id == corpus.second.document_id)
                .values(indexing_status="pending")
            )
        else:
            # Simulate an unavailable authorization store on the next read.
            monkeypatch.setattr(
                corpus.db, "scalars", Mock(side_effect=SQLAlchemyError(PRIVATE))
            )
        if kind not in ("grant", "database"):
            corpus.db.commit()

    provider = Provider(callback=change)
    expected = {
        "grant": DocumentAccessDeniedError,
        "content": RetrievalIntegrityError,
        "filename": RetrievalIntegrityError,
        "indexing": DocumentAccessDeniedError,
        "database": DocumentAccessUnavailableError,
    }
    with pytest.raises(expected[kind]) as raised:
        _answer(corpus, provider)
    assert len(provider.requests) == 1
    assert PRIVATE not in str(raised.value)


@pytest.mark.parametrize("kind", ["unknown", "duplicate", "none", "abstain_with_id"])
def test_invalid_provider_citations_are_rejected(corpus, kind):
    output = GenerationOutput(answer=ALLOWED, citation_ids=("C1",))
    updates = {
        "unknown": {"citation_ids": ("C99999",)},
        "duplicate": {"citation_ids": ("C1", "C1")},
        "none": {"citation_ids": ()},
        "abstain_with_id": {"insufficient_evidence": True},
    }
    provider = Provider(output=output.model_copy(update=updates[kind]))
    with pytest.raises(RAGServiceError) as raised:
        _answer(corpus, provider)
    assert raised.value.stage == "citation_validation"


def test_citation_registry_cannot_be_altered_after_validation(corpus, monkeypatch):
    validate = authorized_rag_service.validate_generation_citations

    def corrupt(output, citations):
        selected = validate(output, citations)
        selected[0].evidence = PRIVATE
        return selected

    monkeypatch.setattr(
        authorized_rag_service, "validate_generation_citations", corrupt
    )
    with pytest.raises(RetrievalIntegrityError):
        _answer(corpus, Provider())


def test_provider_abstention_uses_only_canonical_abstention_text(corpus):
    provider = Provider(
        output=GenerationOutput(answer=PRIVATE, insufficient_evidence=True)
    )
    result = _answer(corpus, provider)
    assert result.status == "insufficient_evidence"
    assert result.answer == INSUFFICIENT_EVIDENCE_ANSWER
    assert result.citations == ()


def test_provider_abstention_is_also_blocked_by_revocation(corpus):
    provider = Provider(
        output=GenerationOutput(answer="Abstain", insufficient_evidence=True),
        callback=lambda _: _revoke(corpus),
    )
    with pytest.raises(DocumentAccessDeniedError):
        _answer(corpus, provider)


def test_provider_error_is_sanitized(corpus, caplog):
    def fail(_request):
        raise RuntimeError(PRIVATE)

    provider = Provider(callback=fail)
    with pytest.raises(RAGServiceError) as raised, caplog.at_level(logging.INFO):
        _answer(corpus, provider)
    assert raised.value.stage == "generation"
    assert PRIVATE not in str(raised.value)
    assert PRIVATE not in caplog.text
    assert QUESTION not in caplog.text
    assert ALLOWED not in caplog.text
    record = next(
        item for item in caplog.records
        if getattr(item, "event", None) == "authorized_rag_request_completed"
    )
    assert record.outcome == "failed"
    assert record.failed_stage == "generation"
    assert record.actor_user_id == str(corpus.actor.user_id)


def test_provider_unavailable_remains_distinct(corpus):
    def fail(_request):
        raise GenerationProviderNotConfiguredError(PRIVATE)

    with pytest.raises(RAGServiceError) as raised:
        _answer(corpus, Provider(callback=fail))
    assert raised.value.stage == "provider_unavailable"
    assert PRIVATE not in str(raised.value)


@pytest.mark.parametrize("role", ["reader", "contributor", "administrator"])
def test_public_question_route_remains_closed(role):
    assert not permits_platform_operation(EndpointAccess.QUESTION_ANSWER, role)


def test_provider_cannot_mutate_the_approved_request(corpus):
    def alter(request):
        request.evidence[0].text = PRIVATE

    with pytest.raises(RetrievalIntegrityError):
        _answer(corpus, Provider(callback=alter))


def test_new_grant_while_provider_runs_does_not_widen_evidence(corpus):
    def grant(_request):
        corpus.db.add(
            GroupMembership(
                group_id=corpus.foreign_group,
                user_id=corpus.actor.user_id,
                access_level="read",
            )
        )
        corpus.db.commit()

    provider = Provider(callback=grant)
    response = _answer(corpus, provider)
    assert tuple(item.text for item in provider.requests[0].evidence) == (
        ALLOWED, OTHER
    )
    assert all(
        item.document_id != corpus.foreign.document_id for item in response.citations
    )
    assert PRIVATE not in repr(response)


def test_citation_order_uses_provider_claimed_ids_but_canonical_sources(corpus):
    provider = Provider(
        output=GenerationOutput(answer="Combined evidence", citation_ids=("C2", "C1"))
    )
    response = _answer(corpus, provider)
    assert tuple(item.citation_id for item in response.citations) == ("C2", "C1")
    assert tuple(item.evidence for item in response.citations) == (OTHER, ALLOWED)


def test_session_revocation_while_generation_is_in_flight(corpus):
    def revoke(_request):
        corpus.db.execute(
            update(AuthSession)
            .where(AuthSession.id == corpus.actor.session_id)
            .values(revoked_at=datetime.now(UTC))
        )
        corpus.db.commit()

    provider = Provider(callback=revoke)
    with pytest.raises(DocumentAccessDeniedError):
        _answer(corpus, provider)
    assert len(provider.requests) == 1


def test_permission_lookup_failure_before_provider_fails_closed(corpus, monkeypatch):
    def gate(_db, _principal, _request, _sources):
        monkeypatch.setattr(
            corpus.db, "scalars", Mock(side_effect=SQLAlchemyError(PRIVATE))
        )
        return True

    provider = Provider()
    with pytest.raises(DocumentAccessUnavailableError):
        _answer(corpus, provider, service_options={"transfer_gate": gate})
    assert provider.requests == []
