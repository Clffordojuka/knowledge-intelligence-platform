
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.database.base import Base
from app.database.dependencies import get_db
from app.database.models import Chunk, Document
from app.main import app


@pytest.fixture
def db_session():
    """Create an isolated in-memory database for API integration tests."""

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    Base.metadata.create_all(engine)

    with Session(engine) as session:
        yield session

    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def client(db_session, tmp_path, monkeypatch):
    """Provide a test client with isolated database and file storage."""

    monkeypatch.setattr(settings, "upload_storage_dir", tmp_path)
    monkeypatch.setattr(settings, "max_upload_size_bytes", 1024)

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.pop(get_db, None)


def test_upload_valid_txt_document(client, db_session):
    content = b"Internal credit policy document."

    response = client.post(
        "/documents",
        files={
            "file": (
                "credit_policy.txt",
                content,
                "text/plain",
            )
        },
    )

    assert response.status_code == 201

    data = response.json()

    assert data["filename"] == "credit_policy.txt"
    assert data["content_type"] == "text/plain"
    assert data["file_size_bytes"] == len(content)
    assert data["status"] == "completed"
    assert data["chunk_count"] >= 1
    assert "id" in data
    assert "created_at" in data

    document = db_session.scalar(
        select(Document).where(Document.filename == "credit_policy.txt")
    )

    assert document is not None
    assert document.status == "completed"
    assert Path(document.storage_path).exists()
    assert Path(document.storage_path).read_bytes() == content

    persisted_chunks = db_session.scalars(
        select(Chunk).where(Chunk.document_id == document.id)
    ).all()

    assert len(persisted_chunks) == data["chunk_count"]
    assert persisted_chunks[0].content == "Internal credit policy document."


def test_upload_numbered_sections_persists_section_titles(
    client,
    db_session,
    monkeypatch,
):
    content = (
        "INTERNAL CREDIT POLICY\n\n"
        "1. Eligibility\n"
        "Applicants must satisfy the eligibility requirements.\n\n"
        "2. Repayment Capacity\n"
        "The maximum debt service ratio is 40 percent.\n\n"
        "3. Approval Process\n"
        "Applications require authorized approval.\n"
    )

    def mock_index_document(db, document_id, client=None):
        return SimpleNamespace(
            document_id=document_id,
            indexed_chunks=0,
            collection_name="test_collection",
        )

    monkeypatch.setattr(
        "app.api.routes.documents.index_document",
        mock_index_document,
    )

    response = client.post(
        "/documents",
        files={
            "file": (
                "sectioned_credit_policy.txt",
                content.encode("utf-8"),
                "text/plain",
            )
        },
    )

    assert response.status_code == 201

    data = response.json()

    document = db_session.scalar(
        select(Document).where(
            Document.filename == "sectioned_credit_policy.txt"
        )
    )

    assert document is not None

    persisted_chunks = db_session.scalars(
        select(Chunk)
        .where(Chunk.document_id == document.id)
        .order_by(Chunk.chunk_index)
    ).all()

    assert len(persisted_chunks) == data["chunk_count"]
    assert len(persisted_chunks) >= 3

    section_titles = {
        chunk.section_title for chunk in persisted_chunks
    }

    assert section_titles == {
        "1. Eligibility",
        "2. Repayment Capacity",
        "3. Approval Process",
    }

    assert all(chunk.section_title is not None for chunk in persisted_chunks)


def test_upload_duplicate_document_returns_conflict(client, tmp_path):
    content = b"Same internal document content."

    first_response = client.post(
        "/documents",
        files={"file": ("first.txt", content, "text/plain")},
    )

    second_response = client.post(
        "/documents",
        files={"file": ("second.txt", content, "text/plain")},
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 409

    stored_files = list(tmp_path.glob("*.txt"))

    assert len(stored_files) == 1
    assert stored_files[0].read_bytes() == content


def test_upload_invalid_file_returns_bad_request(client, tmp_path):
    response = client.post(
        "/documents",
        files={
            "file": (
                "malicious.exe",
                b"Some executable content",
                "application/octet-stream",
            )
        },
    )

    assert response.status_code == 400
    assert list(tmp_path.iterdir()) == []


def test_upload_oversized_file_returns_payload_too_large(
    client,
    monkeypatch,
    tmp_path,
):
    monkeypatch.setattr(settings, "max_upload_size_bytes", 5)

    response = client.post(
        "/documents",
        files={
            "file": (
                "large.txt",
                b"1234567890",
                "text/plain",
            )
        },
    )

    assert response.status_code == 413
    assert list(tmp_path.iterdir()) == []


def test_upload_indexing_status(client, db_session, monkeypatch):
    def mock_index_document(db, document_id, client=None):
        document = db.get(Document, document_id)
        document.indexing_status = "completed"
        db.commit()

        chunks = db.scalars(
            select(Chunk).where(Chunk.document_id == document_id)
        ).all()

        return SimpleNamespace(
            document_id=document_id,
            indexed_chunks=len(chunks),
            collection_name="test_collection",
        )

    monkeypatch.setattr(
        "app.api.routes.documents.index_document",
        mock_index_document,
    )

    response = client.post(
        "/documents",
        files={
            "file": (
                "indexable.txt",
                b"Document to be indexed.",
                "text/plain",
            )
        },
    )

    assert response.status_code == 201

    data = response.json()
    document = db_session.get(Document, UUID(data["id"]))

    assert data["indexing_status"] == "completed"
    assert document.indexing_status == "completed"


def test_retry_document_indexing(client, db_session):
    upload_response = client.post(
        "/documents",
        files={
            "file": (
                "retry_policy.txt",
                b"Policy content for indexing retry.",
                "text/plain",
            )
        },
    )

    assert upload_response.status_code == 201

    document_id = UUID(upload_response.json()["id"])

    document = db_session.get(Document, document_id)
    assert document is not None

    document.indexing_status = "failed"
    db_session.commit()

    retry_response = client.post(f"/documents/{document_id}/index")

    assert retry_response.status_code == 200
    assert retry_response.json()["indexing_status"] == "completed"
    assert retry_response.json()["status"] == "completed"