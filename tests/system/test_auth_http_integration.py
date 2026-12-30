"""Exercise the mounted FastAPI authentication router on disposable PostgreSQL."""

import json
import logging
import os
import re
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, text

from app.core.config import settings
from app.core.logging import JSONFormatter
from app.database.models import (
    AuthSession,
    Chunk,
    Document,
    LoginAttemptBucket,
    UserAccount,
)
from app.database.session import SessionLocal, engine
from app.main import app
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
    operations = [
        ("GET", "/documents"),
        ("GET", f"/documents/{uuid4()}"),
        ("POST", "/documents"),
        ("POST", f"/documents/{uuid4()}/index"),
        ("POST", "/questions/ask"),
        ("GET", "/analytics/reports"),
        ("GET", "/analytics/reports/synthetic"),
    ]

    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/health/ready").status_code == 401
    assert client.get("/openapi.json").status_code == 404
    for method, path in operations:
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
    for method, path in operations:
        response = client.request(method, path, headers=headers)
        assert response.status_code == 403
        assert response.json() == {"detail": "Access denied."}
        assert response.headers["cache-control"] == "no-store"

    # Even a syntactically valid upload must not write files or rows.
    response = client.post(
        "/documents",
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
