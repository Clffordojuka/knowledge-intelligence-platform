from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database.base import Base
from app.database.models import Chunk, Document
from app.ingestion.services.document_query_service import (
    get_document_with_chunk_count,
    list_documents,
)


@pytest.fixture
def db() -> Iterator[Session]:
    """Provide an isolated database for document query tests."""

    engine = create_engine("sqlite+pysqlite:///:memory:")

    try:
        Base.metadata.create_all(engine)

        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


@pytest.fixture
def seeded_db(db: Session) -> Session:
    """Create documents covering distinct lifecycle states and chunk counts."""

    base_time = datetime(2026, 12, 1, tzinfo=UTC)

    documents = [
        Document(
            id=UUID(int=1),
            filename="credit_policy.txt",
            content_type="text/plain",
            file_size_bytes=1000,
            sha256=f"{1:064x}",
            storage_path="data/raw/credit_policy.txt",
            status="completed",
            indexing_status="completed",
            created_at=base_time,
        ),
        Document(
            id=UUID(int=2),
            filename="loan_operations.txt",
            content_type="text/plain",
            file_size_bytes=2000,
            sha256=f"{2:064x}",
            storage_path="data/raw/loan_operations.txt",
            status="completed",
            indexing_status="failed",
            created_at=base_time + timedelta(days=1),
        ),
        Document(
            id=UUID(int=3),
            filename="risk_policy.txt",
            content_type="text/plain",
            file_size_bytes=500,
            sha256=f"{3:064x}",
            storage_path="data/raw/risk_policy.txt",
            status="pending",
            indexing_status="pending",
            created_at=base_time + timedelta(days=2),
        ),
        Document(
            id=UUID(int=4),
            filename="compliance_policy.txt",
            content_type="text/plain",
            file_size_bytes=800,
            sha256=f"{4:064x}",
            storage_path="data/raw/compliance_policy.txt",
            status="failed",
            indexing_status="pending",
            created_at=base_time + timedelta(days=2),
        ),
    ]

    db.add_all(documents)
    db.flush()

    db.add_all(
        [
            Chunk(
                document_id=UUID(int=1),
                chunk_index=0,
                content="First credit policy passage.",
            ),
            Chunk(
                document_id=UUID(int=1),
                chunk_index=1,
                content="Second credit policy passage.",
            ),
            Chunk(
                document_id=UUID(int=2),
                chunk_index=0,
                content="Loan operations passage.",
            ),
        ]
    )

    db.commit()

    return db


def test_list_documents_returns_empty_collection(db: Session):
    documents, total = list_documents(db)

    assert documents == []
    assert total == 0


def test_list_documents_includes_all_lifecycle_states(
    seeded_db: Session,
):
    documents, total = list_documents(seeded_db)

    assert total == 4
    assert len(documents) == 4

    statuses = {document.status for document, _ in documents}

    assert statuses == {"completed", "pending", "failed"}

    indexing_statuses = {document.indexing_status for document, _ in documents}

    assert indexing_statuses == {
        "completed",
        "failed",
        "pending",
    }


def test_list_documents_returns_accurate_chunk_counts(
    seeded_db: Session,
):
    documents, _ = list_documents(seeded_db)

    counts = {document.id: chunk_count for document, chunk_count in documents}

    assert counts == {
        UUID(int=1): 2,
        UUID(int=2): 1,
        UUID(int=3): 0,
        UUID(int=4): 0,
    }


def test_list_documents_orders_newest_first(
    seeded_db: Session,
):
    documents, _ = list_documents(seeded_db)

    assert [document.id for document, _ in documents] == [
        UUID(int=4),
        UUID(int=3),
        UUID(int=2),
        UUID(int=1),
    ]


def test_list_documents_applies_pagination(
    seeded_db: Session,
):
    documents, total = list_documents(
        seeded_db,
        limit=2,
        offset=1,
    )

    assert total == 4
    assert len(documents) == 2

    assert [document.id for document, _ in documents] == [
        UUID(int=3),
        UUID(int=2),
    ]


def test_list_documents_preserves_total_beyond_last_page(
    seeded_db: Session,
):
    documents, total = list_documents(
        seeded_db,
        limit=2,
        offset=10,
    )

    assert documents == []
    assert total == 4


@pytest.mark.parametrize("limit", [0, -1, 101])
def test_list_documents_rejects_invalid_limit(
    db: Session,
    limit: int,
):
    with pytest.raises(
        ValueError,
        match="limit must be between 1 and 100",
    ):
        list_documents(db, limit=limit)


def test_list_documents_rejects_negative_offset(
    db: Session,
):
    with pytest.raises(
        ValueError,
        match="offset must be non-negative",
    ):
        list_documents(db, offset=-1)


@pytest.mark.parametrize(
    ("document_index", "filename", "status", "indexing_status", "expected_count"),
    [
        (1, "credit_policy.txt", "completed", "completed", 2),
        (2, "loan_operations.txt", "completed", "failed", 1),
        (3, "risk_policy.txt", "pending", "pending", 0),
        (4, "compliance_policy.txt", "failed", "pending", 0),
    ],
)
def test_get_document_returns_expected_document_and_chunk_count(
    seeded_db: Session,
    document_index: int,
    filename: str,
    status: str,
    indexing_status: str,
    expected_count: int,
):
    document_id = UUID(int=document_index)

    result = get_document_with_chunk_count(
        seeded_db,
        document_id,
    )

    assert result is not None

    document, chunk_count = result

    assert isinstance(document, Document)
    assert document.id == document_id
    assert document.filename == filename
    assert document.status == status
    assert document.indexing_status == indexing_status
    assert chunk_count == expected_count


def test_get_document_returns_none_for_missing_document(
    seeded_db: Session,
):
    result = get_document_with_chunk_count(
        seeded_db,
        UUID(int=999),
    )

    assert result is None


def test_get_document_returns_none_for_empty_database(
    db: Session,
):
    result = get_document_with_chunk_count(
        db,
        UUID(int=1),
    )

    assert result is None
