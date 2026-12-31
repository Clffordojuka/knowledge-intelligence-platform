"""Exercise the mounted FastAPI authentication router on disposable PostgreSQL."""

import json
import logging
import os
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import DBAPIError

from app.api.routes import documents as document_routes
from app.core.config import settings
from app.core.logging import JSONFormatter
from app.database.models import (
    AccessGroup,
    AuthSession,
    Chunk,
    Document,
    GroupMembership,
    LoginAttemptBucket,
    UserAccount,
)
from app.database.session import SessionLocal, engine
from app.main import app
from app.security.document_access import DocumentAccessService
from app.security.http_policy import CSRF_HEADER
from app.security.passwords import hash_password
from app.security.session_tokens import digest_session_token

ORIGIN = "http://127.0.0.1:3000"
SESSION_COOKIE = "kip_dev_session"
CSRF_COOKIE = "kip_dev_csrf"
PASSWORD = "synthetic isolated browser authentication phrase"


@pytest.fixture
def auth_client(monkeypatch, request):
    run_id = os.environ.get("KIP_SYSTEM_TEST_RUN_ID")
    if run_id is None:
        pytest.skip("Use scripts/run_isolated_backend_tests.py --system.")
    if re.fullmatch(r"[0-9a-f]{16}", run_id) is None:
        pytest.fail("Invalid isolated system-test identifier.")

    target = f"kip_test_{run_id}"
    assert settings.environment == "test"
    assert settings.postgres_db == target
    assert settings.postgres_user == "kip_test_runner"
    assert settings.postgres_host == "127.0.0.1"
    assert settings.postgres_port != 5432
    assert settings.openai_api_key is None

    with engine.connect() as db:
        identity = db.execute(text("SELECT current_database(), current_user")).one()
        assert tuple(identity) == (target, "kip_test_runner")

    monkeypatch.setenv("KIP_AUTH_HTTP_ALLOWED_ORIGINS", json.dumps([ORIGIN]))
    monkeypatch.setenv("KIP_AUTH_HTTP_ALLOW_INSECURE_LOOPBACK", "true")
    monkeypatch.setenv("KIP_AUTH_RATE_ACCOUNT_LIMIT", "2")
    monkeypatch.setenv("KIP_AUTH_RATE_ACCOUNT_WINDOW_SECONDS", "300")
    monkeypatch.setenv("KIP_AUTH_RATE_GLOBAL_LIMIT", "8")
    monkeypatch.setenv("KIP_AUTH_RATE_GLOBAL_WINDOW_SECONDS", "60")

    user_id = uuid4()
    username = f"test-http-{user_id.hex}"
    with SessionLocal() as db, db.begin():
        assert db.scalar(select(func.count()).select_from(LoginAttemptBucket)) == 0
        db.add(
            UserAccount(
                id=user_id,
                username=username,
                password_hash=hash_password(PASSWORD),
                role=getattr(request, "param", "reader"),
                is_active=True,
                auth_version=1,
            )
        )
    try:
        with TestClient(app, base_url=ORIGIN) as client:
            yield client, user_id, username
    finally:
        with SessionLocal() as db, db.begin():
            db.execute(delete(AuthSession).where(AuthSession.user_id == user_id))
            db.execute(delete(UserAccount).where(UserAccount.id == user_id))
            # The verified runner database began with an empty admission table.
            db.execute(delete(LoginAttemptBucket))


def test_real_http_login_current_identity_csrf_logout_and_revoked_replay(auth_client):
    client, user_id, username = auth_client
    assert client.get("/auth/me").status_code == 401
    credentials = {"username": username, "password": PASSWORD}
    assert client.post("/auth/login", json=credentials).status_code == 403

    response = client.post(
        "/auth/login", json=credentials, headers={"Origin": ORIGIN}
    )
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["user_id"] == str(user_id)
    assert response.json()["role"] == "reader"
    token = client.cookies.get(SESSION_COOKIE)
    csrf = client.cookies.get(CSRF_COOKIE)
    assert token and csrf and token != csrf
    assert token not in response.text
    assert csrf not in response.text
    assert PASSWORD not in response.text

    with SessionLocal() as db:
        session = db.scalar(select(AuthSession).where(AuthSession.user_id == user_id))
        assert session.token_digest == digest_session_token(token)
        assert session.csrf_token_digest == digest_session_token(csrf)
        assert session.revoked_at is None
        session_id = session.id

    current = client.get("/auth/me")
    assert current.status_code == 200
    assert current.json()["username"] == username
    assert current.headers["cache-control"] == "no-store"

    assert client.post("/auth/logout", headers={"Origin": ORIGIN}).status_code == 403
    with SessionLocal() as db:
        assert db.get(AuthSession, session_id).revoked_at is None

    logout = client.post(
        "/auth/logout", headers={"Origin": ORIGIN, CSRF_HEADER: csrf}
    )
    assert logout.status_code == 204
    assert logout.headers["cache-control"] == "no-store"
    assert client.cookies.get(SESSION_COOKIE) is None
    assert client.cookies.get(CSRF_COOKIE) is None

    with SessionLocal() as db:
        assert db.get(AuthSession, session_id).revoked_at is not None

    replay = client.get("/auth/me", headers={"Cookie": f"{SESSION_COOKIE}={token}"})
    assert replay.status_code == 401
    assert replay.headers["cache-control"] == "no-store"


def test_real_http_login_quota_blocks_correct_password_after_failures(auth_client):
    client, user_id, username = auth_client
    headers = {"Origin": ORIGIN}
    first = client.post(
        "/auth/login",
        json={"username": username, "password": "synthetic incorrect password"},
        headers=headers,
    )
    second = client.post(
        "/auth/login",
        json={"username": username.upper(), "password": "synthetic incorrect password"},
        headers=headers,
    )
    unknown = client.post(
        "/auth/login",
        json={"username": "synthetic-unknown", "password": "synthetic wrong password"},
        headers=headers,
    )
    assert first.status_code == second.status_code == unknown.status_code == 401
    assert first.json() == second.json() == unknown.json()

    blocked = client.post(
        "/auth/login",
        json={"username": username, "password": PASSWORD},
        headers=headers,
    )
    assert blocked.status_code == 429
    assert 1 <= int(blocked.headers["retry-after"]) <= 300
    assert blocked.headers["cache-control"] == "no-store"
    assert client.cookies.get(SESSION_COOKIE) is None

    with SessionLocal() as db:
        assert db.scalar(
            select(func.count()).select_from(AuthSession).where(
                AuthSession.user_id == user_id
            )
        ) == 0


def test_real_authentication_audit_correlates_verified_actor_and_revocation(
    auth_client, caplog
):
    client, user_id, username = auth_client
    credentials = {"username": username, "password": PASSWORD}
    with caplog.at_level(logging.INFO, logger="app.security.audit"):
        denied = client.post(
            "/auth/login",
            json=credentials,
            headers={"X-Correlation-ID": "audit-system-001"},
        )
        assert denied.status_code == 403
        login = client.post(
            "/auth/login",
            json=credentials,
            headers={"Origin": ORIGIN, "X-Correlation-ID": "audit-system-002"},
        )
        assert login.status_code == 200
        token = client.cookies.get(SESSION_COOKIE)
        csrf = client.cookies.get(CSRF_COOKIE)
        assert token and csrf

        me = client.get(
            "/auth/me", headers={"X-Correlation-ID": "audit-system-003"}
        )
        assert me.status_code == 200

        rejected = client.post(
            "/auth/logout",
            headers={"Origin": ORIGIN, "X-Correlation-ID": "audit-system-004"},
        )
        assert rejected.status_code == 403
        logout = client.post(
            "/auth/logout",
            headers={
                "Origin": ORIGIN,
                CSRF_HEADER: csrf,
                "X-Correlation-ID": "audit-system-005",
            },
        )
        assert logout.status_code == 204

        replay = client.get(
            "/auth/me",
            headers={
                "Cookie": f"{SESSION_COOKIE}={token}",
                "X-Correlation-ID": "audit-system-006",
            },
        )
        assert replay.status_code == 401

    payloads = [
        json.loads(JSONFormatter().format(record))
        for record in caplog.records
        if getattr(record, "event", None) == "authentication_audit"
    ]
    assert [item["reason_code"] for item in payloads] == [
        "origin_rejected",
        "authenticated",
        "session_verified",
        "csrf_transport_rejected",
        "session_revoked",
        "invalid_session",
    ]
    assert [item["correlation_id"] for item in payloads] == [
        f"audit-system-{index:03d}" for index in range(1, 7)
    ]
    assert [item["status"] for item in payloads] == [403, 200, 200, 403, 204, 401]
    for index, payload in enumerate(payloads):
        if index in {1, 2, 4}:
            assert payload["actor_user_id"] == str(user_id)
        else:
            assert "actor_user_id" not in payload
    serialized = json.dumps(payloads)
    for secret in (username, PASSWORD, token, csrf):
        assert secret not in serialized

    with SessionLocal() as db:
        session = db.scalar(select(AuthSession).where(AuthSession.user_id == user_id))
        assert session is not None
        assert session.revoked_at is not None


@pytest.mark.parametrize(
    ("auth_client", "expected_role"),
    [
        ("reader", "reader"),
        ("contributor", "contributor"),
        ("administrator", "administrator"),
    ],
    indirect=["auth_client"],
)
def test_real_http_locked_resources_and_role_specific_readiness(
    auth_client, expected_role
):
    client, user_id, username = auth_client
    reads = [
        ("GET", "/documents"),
        ("GET", f"/documents/{uuid4()}"),
    ]
    reindex_path = f"/documents/{uuid4()}/index"
    locked_operations = [
        ("POST", "/questions/ask"),
        ("GET", "/analytics/reports"),
        ("GET", "/analytics/reports/synthetic"),
    ]

    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/health/ready").status_code == 401
    assert client.get("/openapi.json").status_code == 404
    for method, path in (
        *reads, ("POST", "/documents"), ("POST", reindex_path), *locked_operations
    ):
        response = client.request(method, path)
        assert response.status_code == 401
        assert response.headers["cache-control"] == "no-store"

    with SessionLocal() as db:
        counts_before = tuple(
            db.scalar(select(func.count()).select_from(model))
            for model in (Document, Chunk)
        )
    storage = Path(settings.upload_storage_dir)
    files_before = set(storage.iterdir())

    login = client.post(
        "/auth/login",
        json={"username": username, "password": PASSWORD},
        headers={"Origin": ORIGIN},
    )
    assert login.status_code == 200
    assert login.json()["role"] == expected_role
    assert login.json()["user_id"] == str(user_id)

    readiness = client.get("/health/ready")
    if expected_role == "administrator":
        assert readiness.status_code == 200
        assert readiness.json()["dependencies"] == {
            "postgres": "healthy",
            "qdrant": "healthy",
        }
    else:
        assert readiness.status_code == 403

    csrf = client.cookies.get(CSRF_COOKIE)
    assert csrf
    headers = {"Origin": ORIGIN, CSRF_HEADER: csrf}
    listing = client.get("/documents", headers=headers)
    assert listing.status_code == 200
    assert listing.json() == {"items": [], "total": 0, "limit": 25, "offset": 0}
    assert listing.headers["cache-control"] == "no-store"
    detail = client.get(reads[1][1], headers=headers)
    assert detail.status_code == 404
    assert detail.json() == {"detail": "Document not found."}
    assert detail.headers["cache-control"] == "no-store"

    for method, path in locked_operations:
        response = client.request(method, path, headers=headers)
        assert response.status_code == 403
        assert response.json() == {"detail": "Access denied."}
        assert response.headers["cache-control"] == "no-store"

    retry = client.post(reindex_path, headers=headers)
    if expected_role == "contributor":
        assert retry.status_code == 404
        assert retry.json() == {"detail": "Document not found."}
    else:
        assert retry.status_code == 403
        assert retry.json() == {"detail": "Access denied."}
    assert retry.headers["cache-control"] == "no-store"

    # An explicit but ungranted destination still cannot create any data.
    response = client.post(
        "/documents",
        params={"group_id": str(uuid4())},
        files={"file": ("synthetic.txt", b"test document", "text/plain")},
        headers=headers,
    )
    assert response.status_code == 403
    assert set(storage.iterdir()) == files_before
    with SessionLocal() as db:
        assert tuple(
            db.scalar(select(func.count()).select_from(model))
            for model in (Document, Chunk)
        ) == counts_before

    token = client.cookies.get(SESSION_COOKIE)
    assert token
    assert client.post("/auth/logout", headers=headers).status_code == 204
    replay = client.get("/documents", headers={"Cookie": f"{SESSION_COOKIE}={token}"})
    assert replay.status_code == 401
    assert replay.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    "auth_client", ["reader", "contributor", "administrator"], indirect=True
)
def test_real_http_document_metadata_and_pagination_respect_live_group_scope(
    auth_client,
):
    """The actual mounted routes cannot disclose another group's documents."""
    client, user_id, username = auth_client
    groups = {name: uuid4() for name in ("alpha", "beta", "dormant")}
    docs = {
        name: uuid4()
        for name in ("alpha-old", "alpha-new", "beta", "dormant", "legacy")
    }
    group_table = AccessGroup.__table__
    membership_table = GroupMembership.__table__
    doc_table = Document.__table__
    chunk_table = Chunk.__table__
    base_time = datetime(2026, 1, 1, tzinfo=UTC)
    records = [
        ("alpha-old", "alpha", 0, 2),
        ("alpha-new", "alpha", 2, 1),
        ("beta", "beta", 4, 3),
        ("dormant", "dormant", 3, 1),
        ("legacy", None, 5, 1),
    ]

    try:
        with SessionLocal() as db, db.begin():
            for name, group_id in groups.items():
                db.execute(
                    group_table.insert().values(
                        id=group_id,
                        slug=f"test-read-{group_id.hex}",
                        display_name=f"Synthetic {name}",
                        is_active=name != "dormant",
                    )
                )
            for group in ("alpha", "dormant"):
                db.execute(
                    membership_table.insert().values(
                        group_id=groups[group], user_id=user_id, access_level="read"
                    )
                )
            for name, group, day, chunk_count in records:
                db.execute(
                    doc_table.insert().values(
                        id=docs[name],
                        group_id=groups.get(group),
                        filename=f"synthetic-{name}.txt",
                        content_type="text/plain",
                        file_size_bytes=100,
                        sha256=uuid4().hex + uuid4().hex,
                        storage_path="synthetic-secret-storage-path",
                        status="completed",
                        indexing_status="completed",
                        created_at=base_time + timedelta(days=day),
                        page_count=3,
                        extracted_char_count=1200,
                        error_message="synthetic-internal-error",
                    )
                )
                for index in range(chunk_count):
                    db.execute(
                        chunk_table.insert().values(
                            document_id=docs[name], chunk_index=index,
                            content="synthetic-private-chunk-content",
                        )
                    )

        login = client.post(
            "/auth/login",
            json={"username": username, "password": PASSWORD},
            headers={"Origin": ORIGIN},
        )
        assert login.status_code == 200
        # Caller-selected identity and group headers cannot broaden a scope.
        forged_headers = {
            "X-Role": "administrator",
            "X-User-ID": str(uuid4()),
            "X-Group-ID": str(groups["beta"]),
        }
        for offset, expected in (
            (0, [str(docs["alpha-new"])]),
            (1, [str(docs["alpha-old"])]),
            (2, []),
            (100, []),
        ):
            page = client.get(
                "/documents",
                params={
                    "limit": 1, "offset": offset, "group_id": str(groups["beta"])
                },
                headers=forged_headers,
            )
            assert page.status_code == 200
            assert page.headers["cache-control"] == "no-store"
            data = page.json()
            assert data["total"] == 2
            assert data["offset"] == offset and data["limit"] == 1
            assert [item["id"] for item in data["items"]] == expected
            for item in data["items"]:
                assert set(item) == {
                    "id", "filename", "content_type", "file_size_bytes",
                    "status", "indexing_status", "created_at", "chunk_count",
                }

        detail = client.get(f"/documents/{docs['alpha-old']}")
        assert detail.status_code == 200
        assert detail.headers["cache-control"] == "no-store"
        body = detail.json()
        assert body["id"] == str(docs["alpha-old"])
        assert body["filename"] == "synthetic-alpha-old.txt"
        assert body["chunk_count"] == 2
        assert body["page_count"] == 3 and body["extracted_char_count"] == 1200
        assert set(body) == {
            "id", "filename", "content_type", "file_size_bytes", "status",
            "indexing_status", "created_at", "updated_at", "chunk_count",
            "page_count", "extracted_char_count",
        }
        for marker in (
            "synthetic-secret-storage-path",
            "synthetic-internal-error",
            "synthetic-private-chunk-content",
        ):
            assert marker not in detail.text

        absent = client.get(f"/documents/{uuid4()}")
        assert absent.status_code == 404
        for name in ("beta", "dormant", "legacy"):
            denied = client.get(f"/documents/{docs[name]}", headers=forged_headers)
            assert denied.status_code == absent.status_code
            assert denied.json() == absent.json() == {"detail": "Document not found."}
            assert denied.headers["cache-control"] == "no-store"

        # A committed removal affects the next HTTP request without a new login.
        with SessionLocal() as db, db.begin():
            db.execute(
                delete(membership_table).where(
                    membership_table.c.group_id == groups["alpha"],
                    membership_table.c.user_id == user_id,
                )
            )
        empty = client.get("/documents")
        assert empty.status_code == 200
        assert empty.json() == {"items": [], "total": 0, "limit": 25, "offset": 0}
        assert client.get(f"/documents/{docs['alpha-old']}").status_code == 404

        with SessionLocal() as db, db.begin():
            db.execute(
                membership_table.insert().values(
                    group_id=groups["beta"], user_id=user_id, access_level="read"
                )
            )
        replacement = client.get("/documents").json()
        assert replacement["total"] == 1
        assert [item["id"] for item in replacement["items"]] == [str(docs["beta"])]

        with SessionLocal() as db, db.begin():
            db.execute(
                update(group_table)
                .where(group_table.c.id == groups["beta"])
                .values(is_active=False)
            )
        assert client.get("/documents").json()["total"] == 0
        assert client.get(f"/documents/{docs['beta']}").status_code == 404
    finally:
        # This fixture already verified the disposable database identity.
        # Only this test's synthetic documents, chunks and groups are removed.
        with SessionLocal() as db, db.begin():
            db.execute(
                delete(doc_table).where(doc_table.c.id.in_(tuple(docs.values())))
            )
            db.execute(
                delete(group_table).where(group_table.c.id.in_(tuple(groups.values())))
            )

@pytest.mark.parametrize("auth_client", ["contributor"], indirect=True)
def test_real_http_upload_requires_live_group_write_and_isolates_duplicates(
    auth_client, isolated_qdrant, remove_upload_test_groups, monkeypatch
):
    client, user_id, username = auth_client
    groups = {
        name: uuid4()
        for name in ("write-a", "write-b", "readonly", "inactive", "ungranted")
    }
    group_table = AccessGroup.__table__
    grants = GroupMembership.__table__
    storage = Path(settings.upload_storage_dir)
    collection = settings.qdrant_collection_name
    payload = b"1. Synthetic policy\n\nOnly the test group may use this policy."
    file = {"file": ("synthetic.txt", payload, "text/plain")}

    def snapshot():
        with SessionLocal() as db:
            docs = set(db.scalars(select(Document.id)).all())
            chunks = set(db.scalars(select(Chunk.id)).all())
        points, offset = isolated_qdrant.scroll(
            collection_name=collection, limit=100,
            with_payload=True, with_vectors=False,
        )
        assert offset is None
        return docs, chunks, {str(p.id): p.payload for p in points}, set(
            storage.iterdir()
        )

    def post(group_id, headers, **kwargs):
        return client.post(
            "/documents", params={"group_id": str(group_id)},
            headers=headers, **kwargs,
        )

    try:
        with SessionLocal() as db, db.begin():
            for name, group_id in groups.items():
                db.execute(
                    group_table.insert().values(
                        id=group_id, slug=f"test-upload-{group_id.hex}",
                        display_name=f"Synthetic {name}", is_active=name != "inactive",
                    )
                )
                if name != "ungranted":
                    db.execute(
                        grants.insert().values(
                            group_id=group_id, user_id=user_id,
                            access_level="read" if name == "readonly" else "write",
                        )
                    )

        baseline = snapshot()
        assert post(groups["write-a"], {}, files=file).status_code == 401
        login = client.post(
            "/auth/login", json={"username": username, "password": PASSWORD},
            headers={"Origin": ORIGIN},
        )
        assert login.status_code == 200
        csrf = client.cookies.get(CSRF_COOKIE)
        assert csrf
        headers = {"Origin": ORIGIN, CSRF_HEADER: csrf}
        missing_csrf = post(groups["write-a"], {"Origin": ORIGIN}, files=file)
        assert missing_csrf.status_code == 403
        assert post(
            groups["write-a"], {**headers, "Origin": "https://invalid.example"},
            files=file,
        ).status_code == 403

        # Denied groups must not even reach the multipart parser.
        for group_id in (
            groups["readonly"], groups["inactive"], groups["ungranted"], uuid4()
        ):
            denied = post(
                group_id, {**headers, "X-Role": "administrator"},
                content=b"invalid multipart body",
            )
            assert denied.status_code == 403
            assert denied.json() == {"detail": "Access denied."}
            assert denied.headers["cache-control"] == "no-store"

        for query in ("", "?group_id=bad", "?group_id=a&group_id=b"):
            rejected = client.post("/documents" + query, headers=headers, files=file)
            assert rejected.status_code == 400
        assert snapshot() == baseline

        # A second ownership selector in the multipart body is not accepted.
        forged = post(
            groups["write-a"], headers, files=file,
            data={"group_id": str(groups["ungranted"])},
        )
        assert forged.status_code == 400
        repeated = post(
            groups["write-a"], headers,
            files=[
                ("file", ("first.txt", payload, "text/plain")),
                ("file", ("second.txt", payload, "text/plain")),
            ],
        )
        assert repeated.status_code == 400
        assert snapshot() == baseline

        bodies = []
        for name in ("write-a", "write-b"):
            uploaded = post(groups[name], headers, files=file)
            assert uploaded.status_code == 201, uploaded.text
            assert uploaded.headers["cache-control"] == "no-store"
            body = uploaded.json()
            assert body["status"] == body["indexing_status"] == "completed"
            assert body["chunk_count"] > 0
            assert "sha256" not in body and "storage_path" not in body
            bodies.append(body)
        ids = [UUID(body["id"]) for body in bodies]
        assert ids[0] != ids[1]

        with SessionLocal() as db:
            docs = [db.get(Document, doc_id) for doc_id in ids]
            assert [doc.group_id for doc in docs] == [
                groups["write-a"], groups["write-b"]
            ]
            assert docs[0].sha256 == docs[1].sha256
            assert docs[0].storage_path != docs[1].storage_path
            assert all(Path(doc.storage_path).read_bytes() == payload for doc in docs)
            chunks = db.scalars(
                select(Chunk).where(Chunk.document_id.in_(ids))
            ).all()
        accepted = snapshot()
        assert accepted[0] - baseline[0] == set(ids)
        assert accepted[1] - baseline[1] == {chunk.id for chunk in chunks}
        assert len(accepted[3] - baseline[3]) == 2
        for chunk in chunks:
            assert accepted[2][str(chunk.id)]["document_id"] == str(chunk.document_id)

        duplicate = post(groups["write-a"], headers, files=file)
        assert duplicate.status_code == 409
        assert snapshot() == accepted

        # Verify real PostgreSQL row locks protect the live write grant.
        runtime = client.app.state.auth_runtime
        actor = runtime.service.authenticate_session(
            client.cookies.get(SESSION_COOKIE)
        )
        with SessionLocal() as writer:
            DocumentAccessService(writer, actor).require_group_write(
                groups["write-a"], lock=True
            )
            with SessionLocal() as revoker:
                revoker.execute(text("SET LOCAL lock_timeout = '250ms'"))
                with pytest.raises(DBAPIError) as failure:
                    revoker.execute(
                        delete(grants).where(
                            grants.c.group_id == groups["write-a"],
                            grants.c.user_id == user_id,
                        )
                    )
                assert failure.value.orig.sqlstate == "55P03"
                revoker.rollback()
            writer.rollback()

        # Commit a revocation after the file is stored, but before the
        # document metadata transaction. Rejected work must be cleaned up.
        store = document_routes.store_upload

        async def store_then_revoke(upload):
            stored = await store(upload)
            with SessionLocal() as db, db.begin():
                db.execute(
                    delete(grants).where(
                        grants.c.group_id == groups["write-a"],
                        grants.c.user_id == user_id,
                    )
                )
            return stored

        monkeypatch.setattr(document_routes, "store_upload", store_then_revoke)
        revoked = post(
            groups["write-a"], headers,
            files={"file": ("revoked.txt", b"new synthetic bytes", "text/plain")},
        )
        assert revoked.status_code == 403
        assert revoked.json() == {"detail": "Access denied."}
        assert snapshot() == accepted
        assert client.get(f"/documents/{ids[0]}").status_code == 404
        assert client.get(f"/documents/{ids[1]}").status_code == 200
        assert post(groups["write-a"], headers, files=file).status_code == 403
        assert snapshot() == accepted
    finally:
        remove_upload_test_groups(list(groups.values()))


@pytest.mark.parametrize("auth_client", ["contributor"], indirect=True)
def test_real_http_reindex_enforces_live_write_and_preserves_other_data(
    auth_client, isolated_qdrant, remove_upload_test_groups, monkeypatch
):
    from app.vector_store import indexing

    client, user_id, username = auth_client
    groups = [uuid4(), uuid4()]
    grant = GroupMembership.__table__
    storage = Path(settings.upload_storage_dir)
    collection = settings.qdrant_collection_name

    def snapshot():
        with SessionLocal() as db:
            docs = db.execute(
                select(
                    Document.id, Document.group_id, Document.indexing_status,
                    Document.updated_at,
                ).order_by(Document.id)
            ).all()
            chunks = db.execute(
                select(Chunk.id, Chunk.document_id, Chunk.content).order_by(Chunk.id)
            ).all()
        points, offset = isolated_qdrant.scroll(
            collection_name=collection, limit=100,
            with_payload=True, with_vectors=True,
        )
        assert offset is None
        return docs, chunks, {
            str(p.id): (p.payload, p.vector) for p in points
        }, {path: path.read_bytes() for path in storage.iterdir()}

    def set_grant(group, level):
        with SessionLocal() as db, db.begin():
            db.execute(
                update(grant)
                .where(grant.c.group_id == group, grant.c.user_id == user_id)
                .values(access_level=level)
            )

    def reindex(document_id, request_headers=None):
        return client.post(
            f"/documents/{document_id}/index",
            headers=headers if request_headers is None else request_headers,
        )

    def hidden(response):
        assert response.status_code == 404, response.text
        assert response.json() == {"detail": "Document not found."}
        assert response.headers["cache-control"] == "no-store"

    try:
        with SessionLocal() as db, db.begin():
            for group in groups:
                db.add(
                    AccessGroup(
                        id=group, slug=f"test-reindex-{group.hex}",
                        display_name="Synthetic reindex group", is_active=True,
                    )
                )
            db.flush()
            for group in groups:
                db.add(
                    GroupMembership(
                        group_id=group, user_id=user_id, access_level="write"
                    )
                )

        login = client.post(
            "/auth/login",
            json={"username": username, "password": PASSWORD},
            headers={"Origin": ORIGIN},
        )
        assert login.status_code == 200
        headers = {"Origin": ORIGIN, CSRF_HEADER: client.cookies.get(CSRF_COOKIE)}
        ids = []
        for group in groups:
            response = client.post(
                "/documents", params={"group_id": str(group)}, headers=headers,
                files={"file": (
                    "reindex.txt",
                    b"1. Synthetic indexing policy\n\nTest document evidence.",
                    "text/plain",
                )},
            )
            assert response.status_code == 201, response.text
            assert response.json()["indexing_status"] == "completed"
            ids.append(UUID(response.json()["id"]))

        # One read-only scope and one writable scope. Force a genuine retry.
        set_grant(groups[0], "read")
        with SessionLocal() as db, db.begin():
            db.get(Document, ids[1]).indexing_status = "failed"
        baseline = snapshot()

        # A denial must never reach embedding or the vector client.
        with monkeypatch.context() as patch:
            def unexpected_embedding():
                pytest.fail("Denied reindex attempted embedding")

            patch.setattr(indexing, "get_embedding_service", unexpected_embedding)
            hidden(reindex(ids[0]))
            hidden(reindex(uuid4()))
            assert reindex(ids[1], {"Origin": ORIGIN}).status_code == 403
            assert reindex(
                ids[1], {**headers, "Origin": "https://other.example.test"}
            ).status_code == 403
            assert snapshot() == baseline

        result = reindex(ids[1])
        assert result.status_code == 200, result.text
        assert result.headers["cache-control"] == "no-store"
        assert result.json()["id"] == str(ids[1])
        assert result.json()["indexing_status"] == "completed"
        assert "storage_path" not in result.json() and "sha256" not in result.json()
        success = snapshot()
        assert success[1] == baseline[1]
        assert success[3] == baseline[3]
        assert set(success[2]) == set(baseline[2])
        assert {
            key: value for key, value in success[2].items()
            if value[0]["document_id"] != str(ids[1])
        } == {
            key: value for key, value in baseline[2].items()
            if value[0]["document_id"] != str(ids[1])
        }
        assert [row for row in success[0] if row[0] == ids[0]] == [
            row for row in baseline[0] if row[0] == ids[0]
        ]

        # The real PostgreSQL row lock prevents a concurrent ownership move
        # before admission. No ownership move actually commits.
        actor = client.app.state.auth_runtime.service.authenticate_session(
            client.cookies.get(SESSION_COOKIE)
        )
        with SessionLocal() as db:
            DocumentAccessService(db, actor).lock_document_for_write(ids[1])
            with SessionLocal() as mover:
                mover.execute(text("SET LOCAL lock_timeout = '250ms'"))
                with pytest.raises(DBAPIError) as failure:
                    mover.execute(
                        update(Document)
                        .where(Document.id == ids[1])
                        .values(group_id=None)
                    )
                assert failure.value.orig.sqlstate == "55P03"
                mover.rollback()
            db.rollback()

        # Revoke the write grant after HTTP authentication, but before
        # indexing admission. Even a stale verified principal cannot proceed.
        real_index = document_routes.index_authorized_document

        def downgrade_then_index(*, db, document_id, principal):
            set_grant(groups[1], "read")
            return real_index(db, document_id, principal)

        with monkeypatch.context() as patch:
            patch.setattr(
                document_routes, "index_authorized_document", downgrade_then_index
            )
            hidden(reindex(ids[1]))
        assert snapshot() == success

        set_grant(groups[1], "write")
        real_embedding = indexing.get_embedding_service

        # Once admitted, indexing may complete, but a membership revoked
        # during external work must suppress the final response metadata.
        def revoke_after_admission():
            with SessionLocal() as db, db.begin():
                assert db.get(Document, ids[1]).indexing_status == "processing"
                db.execute(
                    delete(grant).where(
                        grant.c.group_id == groups[1], grant.c.user_id == user_id
                    )
                )
            return real_embedding()

        with monkeypatch.context() as patch:
            patch.setattr(indexing, "get_embedding_service", revoke_after_admission)
            hidden(reindex(ids[1]))
        with SessionLocal() as db:
            assert db.get(Document, ids[1]).indexing_status == "completed"
        after = snapshot()
        assert after[1] == success[1]
        assert after[3] == success[3]
        assert set(after[2]) == set(success[2])
        hidden(reindex(ids[1]))
        assert snapshot() == after
    finally:
        remove_upload_test_groups(groups)
