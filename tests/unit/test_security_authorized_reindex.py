"""Reindex admission must precede every embedding and vector side effect."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, delete, event, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.base import Base
from app.database.models import (
    AccessGroup,
    AuthSession,
    Chunk,
    Document,
    GroupMembership,
)
from app.security.document_access import (
    DocumentAccessDeniedError,
    DocumentAccessUnavailableError,
)
from app.vector_store import indexing


@pytest.fixture
def reindex_setup(upload_identity_factory):
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            group, actor = upload_identity_factory(db)
            doc_id = uuid4()
            db.add(
                Document(
                    id=doc_id,
                    group_id=group,
                    filename="synthetic.txt",
                    content_type="text/plain",
                    file_size_bytes=20,
                    sha256="a" * 64,
                    storage_path="synthetic-only.txt",
                    status="completed",
                    indexing_status="failed",
                )
            )
            db.flush()
            chunk_id = uuid4()
            db.add(
                Chunk(
                    id=chunk_id,
                    document_id=doc_id,
                    chunk_index=0,
                    content="Synthetic test text.",
                )
            )
            db.commit()
            yield db, group, actor, doc_id, chunk_id
    finally:
        engine.dispose()


@pytest.fixture
def vector_boundary(monkeypatch):
    embedding = Mock(
        side_effect=AssertionError("Embedding must not run before admission")
    )
    client = Mock()
    ensure = Mock()
    monkeypatch.setattr(indexing, "get_embedding_service", embedding)
    monkeypatch.setattr(indexing, "ensure_collection", ensure)
    return SimpleNamespace(embedding=embedding, client=client, ensure=ensure)


def _assert_no_external_work(boundary):
    boundary.embedding.assert_not_called()
    boundary.ensure.assert_not_called()
    boundary.client.upsert.assert_not_called()


@pytest.mark.parametrize(
    "change",
    [
        "missing", "unassigned", "ungranted", "read_only",
        "inactive", "revoked", "expired",
    ],
)
def test_denied_reindex_never_mutates_status_or_vectors(
    reindex_setup, vector_boundary, change
):
    db, group, actor, document_id, chunk_id = reindex_setup
    requested = document_id
    if change == "missing":
        requested = uuid4()
    elif change == "unassigned":
        db.execute(
            update(Document).where(Document.id == document_id).values(group_id=None)
        )
    elif change == "ungranted":
        db.execute(delete(GroupMembership).where(GroupMembership.group_id == group))
    elif change == "read_only":
        db.execute(
            update(GroupMembership)
            .where(GroupMembership.group_id == group)
            .values(access_level="read")
        )
    elif change == "inactive":
        db.execute(
            update(AccessGroup).where(AccessGroup.id == group).values(is_active=False)
        )
    elif change == "revoked":
        db.execute(
            update(AuthSession)
            .where(AuthSession.id == actor.session_id)
            .values(revoked_at=datetime.now(UTC))
        )
    else:
        # Preserve the relational timestamp ordering while expiring the session.
        now = datetime.now(UTC)
        db.execute(
            update(AuthSession)
            .where(AuthSession.id == actor.session_id)
            .values(
                created_at=now - timedelta(minutes=3),
                last_seen_at=now - timedelta(minutes=2),
                idle_expires_at=now - timedelta(minutes=1),
            )
        )
    db.commit()
    before = db.get(Document, document_id).updated_at
    with pytest.raises(DocumentAccessDeniedError):
        indexing.index_authorized_document(
            db, requested, actor, client=vector_boundary.client
        )
    document = db.get(Document, document_id)
    assert document.indexing_status == "failed"
    assert document.updated_at == before
    assert db.get(Chunk, chunk_id).content == "Synthetic test text."
    _assert_no_external_work(vector_boundary)


def test_missing_principal_cannot_use_trusted_internal_path(
    reindex_setup, vector_boundary
):
    db, _, _, document_id, _ = reindex_setup
    with pytest.raises(DocumentAccessDeniedError):
        indexing.index_authorized_document(
            db, document_id, None, client=vector_boundary.client
        )
    assert db.get(Document, document_id).indexing_status == "failed"
    _assert_no_external_work(vector_boundary)


def test_reindex_rechecks_grant_after_processing_state_flush(
    reindex_setup, vector_boundary
):
    db, group, actor, document_id, _ = reindex_setup

    def simulate_change(session, _):
        session.execute(
            update(GroupMembership)
            .where(GroupMembership.group_id == group)
            .values(access_level="read")
        )

    event.listen(db, "after_flush", simulate_change, once=True)
    with pytest.raises(DocumentAccessDeniedError):
        indexing.index_authorized_document(
            db, document_id, actor, client=vector_boundary.client
        )
    assert db.get(Document, document_id).indexing_status == "failed"
    assert db.scalar(
        select(GroupMembership.access_level).where(GroupMembership.group_id == group)
    ) == "write"
    _assert_no_external_work(vector_boundary)


def test_permission_store_failure_does_not_admit_indexing(
    reindex_setup, vector_boundary, monkeypatch
):
    db, _, actor, document_id, _ = reindex_setup
    with monkeypatch.context() as patch:
        patch.setattr(
            db, "scalar", Mock(side_effect=SQLAlchemyError("synthetic DB failure"))
        )
        with pytest.raises(DocumentAccessUnavailableError):
            indexing.index_authorized_document(
                db, document_id, actor, client=vector_boundary.client
            )
    assert db.get(Document, document_id).indexing_status == "failed"
    _assert_no_external_work(vector_boundary)


def test_already_processing_is_not_admitted_twice(reindex_setup, vector_boundary):
    db, _, actor, document_id, _ = reindex_setup
    db.get(Document, document_id).indexing_status = "processing"
    db.commit()
    with pytest.raises(indexing.IndexingError, match="already being indexed"):
        indexing.index_authorized_document(
            db, document_id, actor, client=vector_boundary.client
        )
    assert db.get(Document, document_id).indexing_status == "processing"
    _assert_no_external_work(vector_boundary)


def test_admitted_indexing_commits_before_external_work(
    reindex_setup, vector_boundary
):
    db, _, actor, document_id, chunk_id = reindex_setup
    provider = Mock()
    provider.vector_dimension = settings.embedding_dimension
    provider.embed_texts.return_value = [[0.1] * settings.embedding_dimension]

    def begin_external_work():
        assert not db.in_transaction()
        with Session(db.bind) as observed:
            assert observed.get(Document, document_id).indexing_status == "processing"
        return provider

    vector_boundary.embedding.side_effect = begin_external_work
    result = indexing.index_authorized_document(
        db, document_id, actor, client=vector_boundary.client
    )
    assert result.indexed_chunks == 1
    assert db.get(Document, document_id).indexing_status == "completed"
    points = vector_boundary.client.upsert.call_args.kwargs["points"]
    assert [point.id for point in points] == [str(chunk_id)]
    assert points[0].payload["document_id"] == str(document_id)
