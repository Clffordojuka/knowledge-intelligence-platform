from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.routes.documents import get_document_upload_principal, router
from app.core.config import settings
from app.database.base import Base
from app.database.dependencies import get_db
from app.database.models import Chunk, Document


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
def client(
    db_session, tmp_path, monkeypatch, contract_application_factory,
    upload_identity_factory,
):
    """Provide a test client with isolated database and file storage."""

    monkeypatch.setattr(settings, "upload_storage_dir", tmp_path)
    monkeypatch.setattr(settings, "max_upload_size_bytes", 1024)

    def override_get_db():
        yield db_session

    group_id, principal = upload_identity_factory(db_session)
    contract_app = contract_application_factory(router)
    contract_app.dependency_overrides[get_db] = override_get_db
    contract_app.dependency_overrides[get_document_upload_principal] = lambda: principal

    with TestClient(contract_app) as test_client:
        test_client.params = {"group_id": str(group_id)}
        yield test_client

    contract_app.dependency_overrides.clear()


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
        select(Document).where(Document.filename == "sectioned_credit_policy.txt")
    )

    assert document is not None

    persisted_chunks = db_session.scalars(
        select(Chunk)
        .where(Chunk.document_id == document.id)
        .order_by(Chunk.chunk_index)
    ).all()

    assert len(persisted_chunks) == data["chunk_count"]
    assert len(persisted_chunks) >= 3

    section_titles = {chunk.section_title for chunk in persisted_chunks}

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

        chunks = db.scalars(select(Chunk).where(Chunk.document_id == document_id)).all()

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


def test_upload_processing_failure_returns_safe_error_and_logs_metadata(
    client,
    monkeypatch,
    caplog,
):
    import logging

    from app.ingestion.services.processing_service import DocumentProcessingError

    secret_message = "Sensitive internal processing failure."

    def fail_processing(**kwargs):
        raise DocumentProcessingError(secret_message)

    monkeypatch.setattr(
        "app.api.routes.documents.process_document",
        fail_processing,
    )

    with caplog.at_level(logging.ERROR, logger="app.api.routes.documents"):
        response = client.post(
            "/documents",
            files={
                "file": (
                    "processing_failure.txt",
                    b"Valid document text.",
                    "text/plain",
                )
            },
        )

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["message"] == "Document was uploaded but processing failed."
    assert detail["error"] == ("The document could not be processed. Please try again.")
    assert secret_message not in response.text

    assert any(
        "Document processing failed." in record.getMessage()
        and getattr(record, "exception_type", None) == "DocumentProcessingError"
        for record in caplog.records
    )
    assert secret_message not in caplog.text


def test_upload_indexing_failure_is_logged_and_preserves_created_response(
    client,
    db_session,
    monkeypatch,
    caplog,
):
    import logging

    from app.database.models import Document
    from app.vector_store.indexing import IndexingError

    secret_message = "Sensitive internal vector-store failure."

    def fail_indexing(*, db, document_id):
        document = db.get(Document, document_id)
        document.indexing_status = "failed"
        db.commit()
        raise IndexingError(secret_message)

    monkeypatch.setattr(
        "app.api.routes.documents.index_document",
        fail_indexing,
    )

    with caplog.at_level(logging.ERROR, logger="app.api.routes.documents"):
        response = client.post(
            "/documents",
            files={
                "file": ("indexing_failure.txt", b"Valid document text.", "text/plain")
            },
        )

    assert response.status_code == 201
    assert response.json()["indexing_status"] == "failed"
    assert secret_message not in response.text

    document = db_session.get(Document, UUID(response.json()["id"]))
    assert document is not None
    assert document.indexing_status == "failed"

    assert any(
        "Document indexing failed." in record.getMessage()
        and getattr(record, "exception_type", None) == "IndexingError"
        for record in caplog.records
    )
    assert secret_message not in caplog.text


def test_retry_indexing_failure_returns_safe_error_and_logs_metadata(
    client,
    db_session,
    monkeypatch,
    caplog,
):
    import logging

    from app.database.models import Document
    from app.vector_store.indexing import IndexingError

    def successful_indexing(*, db, document_id):
        return SimpleNamespace(indexed_chunks=1)

    monkeypatch.setattr(
        "app.api.routes.documents.index_document",
        successful_indexing,
    )

    upload_response = client.post(
        "/documents",
        files={"file": ("retry_failure.txt", b"Valid document text.", "text/plain")},
    )

    assert upload_response.status_code == 201

    document_id = UUID(upload_response.json()["id"])
    document = db_session.get(Document, document_id)
    document.indexing_status = "failed"
    db_session.commit()

    secret_message = "Sensitive retry indexing failure."

    def fail_indexing(*, db, document_id, principal):
        raise IndexingError(secret_message)

    monkeypatch.setattr(
        "app.api.routes.documents.index_authorized_document",
        fail_indexing,
    )

    with caplog.at_level(logging.ERROR, logger="app.api.routes.documents"):
        response = client.post(f"/documents/{document_id}/index")

    assert response.status_code == 422
    assert response.json()["detail"] == (
        "Document indexing failed. Please try again later."
    )
    assert secret_message not in response.text

    assert any(
        "Document indexing retry failed." in record.getMessage()
        and getattr(record, "exception_type", None) == "IndexingError"
        for record in caplog.records
    )
    assert secret_message not in caplog.text
