"""Live authorization decisions in runner-provisioned PostgreSQL only."""

import os
import re
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select, text, update

from app.core.config import settings
from app.database.models import AccessGroup, Document, GroupMembership, UserAccount
from app.database.session import SessionLocal, engine
from app.security.authentication import AuthenticationService
from app.security.config import AuthSettings
from app.security.document_access import (
    DocumentAccessDeniedError,
    DocumentAccessMode,
    DocumentAccessService,
)
from app.security.passwords import hash_password

READ = DocumentAccessMode.READ
WRITE = DocumentAccessMode.WRITE
GROUPS = AccessGroup.__table__
GRANTS = GroupMembership.__table__
DOCUMENTS = Document.__table__
USERS = UserAccount.__table__


def _require_isolated_postgres():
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
    with engine.connect() as conn:
        assert conn.dialect.name == "postgresql"
        identity = conn.execute(
            text("SELECT current_database(), current_user")
        ).one()
        assert tuple(identity) == (target, "kip_test_runner")


def test_live_group_permissions_follow_committed_grants_and_session_revocation():
    _require_isolated_postgres()
    groups = {name: uuid4() for name in ("alpha", "beta", "dormant")}
    docs = {name: uuid4() for name in ("alpha", "beta", "dormant", "legacy")}
    users = {name: uuid4() for name in ("contributor", "administrator")}
    usernames = {role: f"test-access-{uid.hex}" for role, uid in users.items()}
    password = "synthetic isolated permission resolution passphrase"
    encoded_password = hash_password(password)

    try:
        with SessionLocal() as db, db.begin():
            for name, group_id in groups.items():
                db.execute(
                    GROUPS.insert().values(
                        id=group_id,
                        slug=f"test-{group_id.hex}",
                        display_name=f"Synthetic {name}",
                        is_active=name != "dormant",
                    )
                )
            for name, user_id in users.items():
                db.execute(
                    USERS.insert().values(
                        id=user_id,
                        username=usernames[name],
                        role=name,
                        password_hash=encoded_password,
                        is_active=True,
                    )
                )
            for name, document_id in docs.items():
                db.execute(
                    DOCUMENTS.insert().values(
                        id=document_id,
                        filename=f"synthetic-{name}.txt",
                        content_type="text/plain",
                        file_size_bytes=10,
                        sha256=uuid4().hex + uuid4().hex,
                        storage_path="synthetic-permission-test-only.txt",
                        group_id=groups.get(name),
                    )
                )
            for name, level in [
                ("alpha", "write"),
                ("beta", "read"),
                ("dormant", "write"),
            ]:
                db.execute(
                    GRANTS.insert().values(
                        group_id=groups[name],
                        user_id=users["contributor"],
                        access_level=level,
                    )
                )

        auth = AuthenticationService(SessionLocal, AuthSettings(_env_file=None))
        contributor = auth.login(usernames["contributor"], password)
        admin = auth.login(usernames["administrator"], password)
        principal = auth.authenticate_session(contributor.session_token)
        admin_principal = auth.authenticate_session(admin.session_token)

        with SessionLocal() as db:
            access = DocumentAccessService(db, principal)
            admin_access = DocumentAccessService(db, admin_principal)

            assert set(access.resolve_document_ids(READ)) == {
                docs["alpha"], docs["beta"]
            }
            assert access.resolve_document_ids(WRITE) == (docs["alpha"],)
            assert not access.can_access_document(docs["dormant"], READ)
            assert not access.can_access_document(docs["legacy"], READ)
            assert admin_access.resolve_document_ids(READ) == ()
            assert admin_access.resolve_document_ids(WRITE) == ()

            read_scope = access.document_ids_query(READ)
            count = (
                select(func.count())
                .select_from(Document)
                .where(Document.id.in_(read_scope))
            )
            assert db.scalar(count) == 2

            # A separate committed transaction grants the administrator
            # membership and revokes the contributor's alpha membership.
            with SessionLocal() as change, change.begin():
                change.execute(
                    GRANTS.insert().values(
                        group_id=groups["beta"],
                        user_id=users["administrator"],
                        access_level="write",
                    )
                )
                change.execute(
                    delete(GRANTS).where(
                        GRANTS.c.group_id == groups["alpha"],
                        GRANTS.c.user_id == users["contributor"],
                    )
                )

            # PostgreSQL's normal READ COMMITTED statements see the new grants
            # without rebuilding the resolver or trusting old materialized IDs.
            assert db.scalar(count) == 1
            assert access.resolve_document_ids(READ) == (docs["beta"],)
            assert access.resolve_document_ids(WRITE) == ()
            assert admin_access.resolve_document_ids(READ) == (docs["beta"],)
            assert admin_access.resolve_document_ids(WRITE) == ()
            with pytest.raises(DocumentAccessDeniedError):
                access.resolve_document_ids(READ, [docs["alpha"], docs["beta"]])

            with SessionLocal() as change, change.begin():
                change.execute(
                    update(GROUPS)
                    .where(GROUPS.c.id == groups["beta"])
                    .values(is_active=False)
                )
            assert db.scalar(count) == 0
            assert access.resolve_document_ids(READ) == ()
            assert admin_access.resolve_document_ids(READ) == ()

            with SessionLocal() as change, change.begin():
                change.execute(
                    update(GROUPS)
                    .where(GROUPS.c.id == groups["beta"])
                    .values(is_active=True)
                )
            assert access.resolve_document_ids(READ) == (docs["beta"],)

            auth.logout(contributor.session_token, contributor.csrf_token)
            assert db.scalar(count) == 0
            assert access.resolve_document_ids(READ) == ()
            assert admin_access.resolve_document_ids(READ) == (docs["beta"],)
            auth.logout(admin.session_token, admin.csrf_token)
            assert admin_access.resolve_document_ids(READ) == ()
    finally:
        # Delete only this test's synthetic rows, not the shared disposable
        # corpus or any other test's accounts. There are no filesystem writes
        # or vector-store calls in this test.
        with SessionLocal() as db, db.begin():
            db.execute(
                delete(DOCUMENTS).where(DOCUMENTS.c.id.in_(tuple(docs.values())))
            )
            db.execute(delete(GROUPS).where(GROUPS.c.id.in_(tuple(groups.values()))))
            db.execute(delete(USERS).where(USERS.c.id.in_(tuple(users.values()))))
