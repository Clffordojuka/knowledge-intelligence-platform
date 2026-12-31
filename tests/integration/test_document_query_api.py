from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.routes.documents import router
from app.core.config import settings
from app.database.base import Base
from app.database.dependencies import get_db
from app.database.models import (
    AccessGroup,
    Chunk,
    Document,
    GroupMembership,
    UserAccount,
)
from app.main import app
from app.security.authentication import AuthenticationService
from app.security.config import AuthSettings
from app.security.http_policy import HTTPAuthPolicy
from app.security.passwords import hash_password

ORIGIN = "https://kip.example.test"
PASSWORD = "synthetic document metadata test passphrase"


@pytest.fixture
def db_session():
    """Create an isolated database for document query API tests."""

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    Base.metadata.create_all(engine)

    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


@pytest.fixture(scope="module")
def encoded_password():
    return hash_password(PASSWORD)


@pytest.fixture
def reader_access(db_session, encoded_password):
    """Create a real persisted identity, active group grant and session."""
    group_id, user_id = uuid4(), uuid4()
    username = "synthetic-document-reader"
    db_session.execute(
        AccessGroup.__table__.insert().values(
            id=group_id, slug="test-group", display_name="Test group", is_active=True
        )
    )
    db_session.execute(
        UserAccount.__table__.insert().values(
            id=user_id, username=username, password_hash=encoded_password,
            role="reader", is_active=True,
        )
    )
    db_session.execute(
        GroupMembership.__table__.insert().values(
            group_id=group_id, user_id=user_id, access_level="read"
        )
    )
    db_session.commit()
    service = AuthenticationService(
        sessionmaker(bind=db_session.bind), AuthSettings(_env_file=None)
    )
    issued = service.login(username, PASSWORD)
    return SimpleNamespace(
        group_id=group_id, service=service, token=issued.session_token
    )


@pytest.fixture
def client(db_session, reader_access, monkeypatch):
    """Exercise the production guard with an isolated real authentication store."""
    policy = HTTPAuthPolicy(frozenset({ORIGIN}), secure_cookies=True)
    monkeypatch.setattr(
        app.state, "auth_runtime",
        SimpleNamespace(policy=policy, service=reader_access.service),
        raising=False,
    )

    def override_get_db():
        yield db_session

    monkeypatch.setitem(app.dependency_overrides, get_db, override_get_db)
    # No production lifespan or real development database is used.
    client = TestClient(
        app, base_url=ORIGIN,
        headers={"Cookie": f"{policy.session_cookie}={reader_access.token}"},
    )
    try:
        yield client
    finally:
        client.close()


@pytest.fixture
def contract_upload_client(
    db_session, tmp_path, monkeypatch, contract_application_factory
):
    """Keep the previous upload handler test separate from production policy."""
    monkeypatch.setattr(settings, "upload_storage_dir", tmp_path)
    monkeypatch.setattr(settings, "max_upload_size_bytes", 1024)

    def override_get_db():
        yield db_session

    contract_app = contract_application_factory(router)
    contract_app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(contract_app) as test_client:
            yield test_client
    finally:
        contract_app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def seeded_documents(db_session, reader_access):
    """Persist documents representing different lifecycle states."""

    base_time = datetime(2026, 12, 1, tzinfo=UTC)

    records = [
        (1, "completed", "completed", 2, 0),
        (2, "completed", "failed", 1, 1),
        (3, "pending", "pending", 0, 2),
        (4, "failed", "pending", 0, 2),
    ]

    documents = []

    for index, status, indexing_status, chunk_count, day in records:
        document = Document(
            id=UUID(int=index),
            group_id=reader_access.group_id,
            filename=f"document_{index}.txt",
            content_type="text/plain",
            file_size_bytes=100 * index,
            sha256=f"{index:064x}",
            storage_path=f"/internal/storage/document_{index}.txt",
            status=status,
            indexing_status=indexing_status,
            created_at=base_time + timedelta(days=day),
            error_message="Internal processing error" if status == "failed" else None,
        )

        db_session.add(document)

        for chunk_index in range(chunk_count):
            db_session.add(
                Chunk(
                    document_id=document.id,
                    chunk_index=chunk_index,
                    content=f"Document {index} chunk {chunk_index}",
                )
            )

        documents.append(document)

    db_session.commit()

    return documents


def test_list_documents_empty_collection(client):
    response = client.get("/documents")

    assert response.status_code == 200
    assert response.json() == {
        "items": [],
        "total": 0,
        "limit": 25,
        "offset": 0,
    }


def test_list_documents_returns_metadata(client, seeded_documents):
    response = client.get("/documents")

    assert response.status_code == 200

    data = response.json()

    assert data["total"] == 4
    assert len(data["items"]) == 4

    items = {item["id"]: item for item in data["items"]}

    completed = items[str(UUID(int=1))]
    indexing_failed = items[str(UUID(int=2))]
    pending = items[str(UUID(int=3))]
    failed = items[str(UUID(int=4))]

    assert completed["filename"] == "document_1.txt"
    assert completed["content_type"] == "text/plain"
    assert completed["file_size_bytes"] == 100
    assert completed["status"] == "completed"
    assert completed["indexing_status"] == "completed"
    assert completed["chunk_count"] == 2
    assert completed["created_at"]

    assert indexing_failed["status"] == "completed"
    assert indexing_failed["indexing_status"] == "failed"
    assert indexing_failed["chunk_count"] == 1

    assert pending["status"] == "pending"
    assert pending["indexing_status"] == "pending"
    assert pending["chunk_count"] == 0

    assert failed["status"] == "failed"
    assert failed["chunk_count"] == 0


def test_list_documents_does_not_expose_internal_metadata(
    client,
    seeded_documents,
):
    response = client.get("/documents")

    assert response.status_code == 200

    public_fields = {
        "id",
        "filename",
        "content_type",
        "file_size_bytes",
        "status",
        "indexing_status",
        "created_at",
        "chunk_count",
    }

    for item in response.json()["items"]:
        assert set(item) == public_fields


def test_list_documents_pagination_and_ordering(
    client,
    seeded_documents,
):
    first_response = client.get(
        "/documents",
        params={"limit": 2, "offset": 0},
    )

    second_response = client.get(
        "/documents",
        params={"limit": 2, "offset": 2},
    )

    assert first_response.status_code == 200
    assert second_response.status_code == 200

    first = first_response.json()
    second = second_response.json()

    assert first["total"] == 4
    assert second["total"] == 4

    assert first["limit"] == 2
    assert first["offset"] == 0
    assert second["limit"] == 2
    assert second["offset"] == 2

    assert [item["id"] for item in first["items"]] == [
        str(UUID(int=4)),
        str(UUID(int=3)),
    ]

    assert [item["id"] for item in second["items"]] == [
        str(UUID(int=2)),
        str(UUID(int=1)),
    ]


def test_list_documents_offset_beyond_last_page(
    client,
    seeded_documents,
):
    response = client.get(
        "/documents",
        params={"limit": 10, "offset": 100},
    )

    assert response.status_code == 200
    assert response.json() == {
        "items": [],
        "total": 4,
        "limit": 10,
        "offset": 100,
    }


@pytest.mark.parametrize(
    "params",
    [
        {"limit": 0},
        {"limit": -1},
        {"limit": 101},
        {"limit": "invalid"},
        {"offset": -1},
        {"offset": "invalid"},
    ],
)
def test_list_documents_rejects_invalid_pagination(client, params):
    response = client.get("/documents", params=params)

    assert response.status_code == 422


def test_legacy_upload_is_hidden_until_explicitly_assigned(
    client,
    contract_upload_client,
    db_session,
    reader_access,
    monkeypatch,
):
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

    upload_response = contract_upload_client.post(
        "/documents",
        files={
            "file": (
                "credit_policy.txt",
                b"Internal credit policy document.",
                "text/plain",
            ),
        },
    )

    assert upload_response.status_code == 201

    uploaded = upload_response.json()
    document_id = UUID(uploaded["id"])

    # The still-locked upload handler produces a legacy, unassigned document.
    assert client.get("/documents").json()["total"] == 0
    assert client.get(f"/documents/{document_id}").status_code == 404
    document = db_session.get(Document, document_id)
    assert document is not None and document.group_id is None

    # Synthetic assignment is explicit; the production API cannot do this yet.
    document.group_id = reader_access.group_id
    db_session.commit()

    list_response = client.get("/documents")

    assert list_response.status_code == 200

    data = list_response.json()

    assert data["total"] == 1
    assert len(data["items"]) == 1

    listed = data["items"][0]

    assert listed["id"] == uploaded["id"]
    assert listed["filename"] == uploaded["filename"]
    assert listed["status"] == "completed"
    assert listed["indexing_status"] == uploaded["indexing_status"]
    assert listed["chunk_count"] == uploaded["chunk_count"]
    assert listed["chunk_count"] >= 1


def test_document_detail_returns_metadata(
    client,
    db_session,
    seeded_documents,
):
    document_id = UUID(int=1)

    document = db_session.get(Document, document_id)

    assert document is not None

    document.filename = "credit_policy.pdf"
    document.content_type = "application/pdf"
    document.page_count = 3
    document.extracted_char_count = 2400

    db_session.commit()

    response = client.get(f"/documents/{document_id}")

    assert response.status_code == 200

    data = response.json()

    assert data["id"] == str(document_id)
    assert data["filename"] == "credit_policy.pdf"
    assert data["content_type"] == "application/pdf"
    assert data["file_size_bytes"] == 100
    assert data["status"] == "completed"
    assert data["indexing_status"] == "completed"
    assert data["chunk_count"] == 2
    assert data["page_count"] == 3
    assert data["extracted_char_count"] == 2400
    assert data["created_at"]
    assert data["updated_at"]

    datetime.fromisoformat(data["created_at"])
    datetime.fromisoformat(data["updated_at"])


def test_document_detail_returns_nullable_metadata(
    client,
    seeded_documents,
):
    response = client.get(f"/documents/{UUID(int=3)}")

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "pending"
    assert data["indexing_status"] == "pending"
    assert data["chunk_count"] == 0
    assert data["page_count"] is None
    assert data["extracted_char_count"] is None


def test_document_detail_does_not_expose_internal_metadata(
    client,
    seeded_documents,
):
    response = client.get(f"/documents/{UUID(int=4)}")

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "failed"

    public_fields = {
        "id",
        "filename",
        "content_type",
        "file_size_bytes",
        "status",
        "indexing_status",
        "created_at",
        "updated_at",
        "chunk_count",
        "page_count",
        "extracted_char_count",
    }

    assert set(data) == public_fields

    assert "storage_path" not in data
    assert "sha256" not in data
    assert "error_message" not in data
    assert "Internal processing error" not in response.text


def test_document_detail_returns_not_found(
    client,
    seeded_documents,
):
    response = client.get(f"/documents/{UUID(int=999)}")

    assert response.status_code == 404
    assert response.json()["detail"] == "Document not found."


def test_document_detail_rejects_invalid_uuid(client):
    response = client.get("/documents/not-a-valid-uuid")

    assert response.status_code == 422


def test_document_detail_is_consistent_with_document_list(
    client,
    seeded_documents,
):
    list_response = client.get("/documents")

    assert list_response.status_code == 200

    for item in list_response.json()["items"]:
        detail_response = client.get(f"/documents/{item['id']}")

        assert detail_response.status_code == 200

        detail = detail_response.json()

        for field, value in item.items():
            assert detail[field] == value


def test_document_reads_without_verified_principal_fail_closed(
    contract_upload_client,
):
    for path in ("/documents", f"/documents/{UUID(int=1)}"):
        response = contract_upload_client.get(path)
        assert response.status_code == 401
        assert response.json() == {"detail": "Authentication is required."}
        assert response.headers["cache-control"] == "no-store"


def test_scoped_database_failures_do_not_expose_sql_details(
    client, db_session, monkeypatch
):
    def unavailable(*args, **kwargs):
        raise SQLAlchemyError("synthetic confidential database error")

    monkeypatch.setattr(db_session, "execute", unavailable)
    for path in ("/documents", f"/documents/{UUID(int=1)}"):
        response = client.get(path)
        assert response.status_code == 503
        assert response.json() == {
            "detail": "Document authorization is temporarily unavailable."
        }
        assert "synthetic confidential" not in response.text
        assert response.headers["cache-control"] == "no-store"


def test_pagination_excludes_other_groups_inactive_groups_and_legacy_rows(
    client, db_session, seeded_documents, reader_access
):
    principal = reader_access.service.authenticate_session(reader_access.token)
    hidden_group = uuid4()
    inactive_group = uuid4()
    for group_id, slug, active in (
        (hidden_group, "hidden-group", True),
        (inactive_group, "inactive-group", False),
    ):
        db_session.execute(
            AccessGroup.__table__.insert().values(
                id=group_id, slug=slug, display_name=slug, is_active=active
            )
        )
    # Deliberately grant membership in the inactive group.
    db_session.execute(
        GroupMembership.__table__.insert().values(
            group_id=inactive_group, user_id=principal.user_id, access_level="read"
        )
    )
    hidden_documents = []
    for group_id in (hidden_group, inactive_group, None):
        document_id = uuid4()
        hidden_documents.append(document_id)
        db_session.execute(
            Document.__table__.insert().values(
                id=document_id, group_id=group_id, filename="hidden.txt",
                content_type="text/plain", file_size_bytes=100,
                sha256=uuid4().hex + uuid4().hex, storage_path="hidden-storage-path",
                created_at=datetime(2027, 1, 1, tzinfo=UTC),
            )
        )
    db_session.commit()

    response = client.get("/documents", params={"limit": 1, "offset": 0})
    assert response.status_code == 200
    assert response.json()["total"] == 4
    assert [row["id"] for row in response.json()["items"]] == [str(UUID(int=4))]
    empty = client.get("/documents", params={"limit": 1, "offset": 4})
    assert empty.status_code == 200
    assert empty.json() == {"items": [], "total": 4, "limit": 1, "offset": 4}
    for document_id in hidden_documents:
        detail = client.get(f"/documents/{document_id}")
        assert detail.status_code == 404
        assert detail.json() == {"detail": "Document not found."}
