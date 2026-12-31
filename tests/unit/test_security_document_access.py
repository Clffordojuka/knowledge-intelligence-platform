"""Permission resolution against real in-memory relational data."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, delete, func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.base import Base
from app.database.models import (
    AccessGroup,
    AuthSession,
    Document,
    GroupMembership,
    UserAccount,
)
from app.security.document_access import (
    DocumentAccessDeniedError,
    DocumentAccessMode,
    DocumentAccessService,
    DocumentAccessUnavailableError,
)
from app.security.identity import SessionPrincipal
from app.security.passwords import hash_password

READ = DocumentAccessMode.READ
WRITE = DocumentAccessMode.WRITE
NOW = datetime(2026, 1, 1, 12, tzinfo=UTC)

GROUPS = AccessGroup.__table__
GRANTS = GroupMembership.__table__
USERS = UserAccount.__table__
SESSIONS = AuthSession.__table__
DOCUMENTS = Document.__table__


@pytest.fixture(scope="module")
def encoded_password():
    return hash_password("synthetic permission resolution test passphrase")


@pytest.fixture
def db():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql("PRAGMA foreign_keys=ON")
            assert conn.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1
            Base.metadata.create_all(conn)
            conn.commit()
            with Session(bind=conn) as session:
                yield session
    finally:
        engine.dispose()


def _identity(db, encoded_password, name, role):
    user_id = uuid4()
    session_id = uuid4()
    idle = NOW + timedelta(minutes=20)
    absolute = NOW + timedelta(hours=8)
    db.execute(
        USERS.insert().values(
            id=user_id,
            username=name,
            role=role,
            password_hash=encoded_password,
            auth_version=1,
            is_active=True,
        )
    )
    db.execute(
        SESSIONS.insert().values(
            id=session_id,
            user_id=user_id,
            token_digest=uuid4().hex + uuid4().hex,
            csrf_token_digest=uuid4().hex + uuid4().hex,
            auth_version=1,
            created_at=NOW - timedelta(minutes=1),
            last_seen_at=NOW,
            idle_expires_at=idle,
            absolute_expires_at=absolute,
        )
    )
    return SessionPrincipal(user_id, name, role, 1, session_id, idle, absolute)


@pytest.fixture
def corpus(db, encoded_password):
    groups = {name: uuid4() for name in ("alpha", "beta", "dormant")}
    for name, group_id in groups.items():
        db.execute(
            GROUPS.insert().values(
                id=group_id,
                slug=name,
                display_name=name.title(),
                is_active=name != "dormant",
            )
        )
    docs = {name: uuid4() for name in ("alpha", "beta", "dormant", "legacy")}
    for name, document_id in docs.items():
        db.execute(
            DOCUMENTS.insert().values(
                id=document_id,
                group_id=groups.get(name),
                filename=f"{name}.txt",
                content_type="text/plain",
                file_size_bytes=10,
                sha256=uuid4().hex + uuid4().hex,
                storage_path="synthetic-test-only.txt",
            )
        )

    principals = {
        name: _identity(db, encoded_password, f"test-{name}", role)
        for name, role in [
            ("reader", "reader"),
            ("contributor", "contributor"),
            ("admin", "administrator"),
            ("outsider", "contributor"),
            ("admin-ungrouped", "administrator"),
        ]
    }
    for name, group, level in [
        ("reader", "alpha", "read"),
        ("reader", "beta", "write"),
        ("contributor", "alpha", "write"),
        ("contributor", "beta", "read"),
        ("admin", "alpha", "write"),
        ("contributor", "dormant", "write"),
        ("admin", "dormant", "write"),
    ]:
        db.execute(
            GRANTS.insert().values(
                group_id=groups[group],
                user_id=principals[name].user_id,
                access_level=level,
            )
        )
    db.commit()
    return groups, docs, principals


def _access(db, principal):
    return DocumentAccessService(db, principal, clock=lambda: NOW)


@pytest.mark.parametrize(
    ("actor", "mode", "allowed"),
    [
        ("reader", READ, {"alpha", "beta"}),
        ("reader", WRITE, set()),
        ("contributor", READ, {"alpha", "beta"}),
        ("contributor", WRITE, {"alpha"}),
        ("admin", READ, {"alpha"}),
        ("admin", WRITE, set()),
        ("outsider", READ, set()),
        ("outsider", WRITE, set()),
        ("admin-ungrouped", READ, set()),
        ("admin-ungrouped", WRITE, set()),
    ],
)
def test_effective_permission_matrix(db, corpus, actor, mode, allowed):
    groups, docs, principals = corpus
    access = _access(db, principals[actor])
    assert set(access.group_ids(mode)) == {groups[name] for name in allowed}
    assert set(access.resolve_document_ids(mode)) == {docs[name] for name in allowed}
    for name, group_id in groups.items():
        assert access.can_access_group(group_id, mode) == (name in allowed)
    for name, document_id in docs.items():
        assert access.can_access_document(document_id, mode) == (name in allowed)


def test_permission_subquery_scopes_rows_and_counts_at_database(db, corpus):
    _, docs, principals = corpus
    access = _access(db, principals["admin"])
    scope = access.document_ids_query(READ)
    # Apply the same kind of predicate to rows, total counts and object lookup.
    assert db.scalars(select(Document.id).where(Document.id.in_(scope))).all() == [
        docs["alpha"]
    ]
    assert db.scalar(
        select(func.count()).select_from(Document).where(Document.id.in_(scope))
    ) == 1
    assert db.scalar(
        select(Document.id).where(
            Document.id == docs["beta"], Document.id.in_(scope)
        )
    ) is None
    assert db.scalar(
        select(Document.id).where(Document.id == uuid4(), Document.id.in_(scope))
    ) is None


def test_explicit_scope_preserves_order_and_is_all_or_nothing(db, corpus):
    _, docs, principals = corpus
    access = _access(db, principals["contributor"])
    requested = (docs["beta"], docs["alpha"])
    assert access.resolve_document_ids(READ, requested) == requested
    assert access.resolve_document_ids(WRITE, (docs["alpha"],)) == (docs["alpha"],)
    with pytest.raises(DocumentAccessDeniedError, match="^Document access denied"):
        access.resolve_document_ids(WRITE, requested)


@pytest.mark.parametrize(
    "selection",
    [
        "missing", "mixed", "dormant", "legacy",
        "duplicate", "empty", "string", "null_id",
    ],
)
def test_invalid_or_unauthorized_selection_never_widens_scope(
    db, corpus, selection
):
    _, docs, principals = corpus
    cases = {
        "missing": [uuid4()],
        "mixed": [docs["alpha"], uuid4()],
        "dormant": [docs["dormant"]],
        "legacy": [docs["legacy"]],
        "duplicate": [docs["alpha"], docs["alpha"]],
        "empty": [],
        "string": str(docs["alpha"]),
        "null_id": [None],
    }
    access = _access(db, principals["contributor"])
    with pytest.raises(DocumentAccessDeniedError, match="^Document access denied"):
        access.resolve_document_ids(READ, cases[selection])


def test_existing_inaccessible_and_nonexistent_objects_have_same_result(db, corpus):
    groups, docs, principals = corpus
    access = _access(db, principals["admin"])
    for group_id in (groups["beta"], groups["dormant"], uuid4(), None):
        assert access.can_access_group(group_id, READ) is False
    for document_id in (docs["beta"], docs["legacy"], uuid4(), None):
        assert access.can_access_document(document_id, READ) is False
        with pytest.raises(DocumentAccessDeniedError) as denied:
            access.resolve_document_ids(READ, [document_id])
        assert str(denied.value) == "Document access denied."


def test_empty_implicit_scope_is_not_an_unrestricted_scope(db, corpus):
    _, docs, principals = corpus
    access = _access(db, principals["outsider"])
    assert access.resolve_document_ids(READ) == ()
    with pytest.raises(DocumentAccessDeniedError):
        access.resolve_document_ids(READ, [docs["alpha"]])


def test_invalid_principal_and_access_mode_fail_closed(db, corpus):
    _, _, principals = corpus
    principal = principals["contributor"]
    for invalid in (
        None,
        {"user_id": principal.user_id},
        replace(principal, role="superuser"),
        replace(principal, auth_version=0),
        replace(principal, auth_version=True),
    ):
        with pytest.raises(DocumentAccessDeniedError):
            _access(db, invalid)

    access = _access(db, principal)
    for invalid in (None, "read", "admin", "delete"):
        with pytest.raises(DocumentAccessDeniedError):
            access.document_ids_query(invalid)


@pytest.mark.parametrize("change", ["role", "username", "version", "session", "user"])
def test_mismatched_principal_cannot_borrow_valid_grants(db, corpus, change):
    _, _, principals = corpus
    original = principals["contributor"]
    changed = {
        "role": {"role": "administrator"},
        "username": {"username": "test-admin"},
        "version": {"auth_version": 2},
        "session": {"session_id": principals["admin"].session_id},
        "user": {"user_id": principals["reader"].user_id},
    }
    access = _access(db, replace(original, **changed[change]))
    assert access.resolve_document_ids(READ) == ()
    assert access.resolve_document_ids(WRITE) == ()


@pytest.mark.parametrize(
    "change",
    [
        "inactive-account",
        "version-increment",
        "role-changed",
        "username-changed",
        "deleted-account",
        "revoked-session",
        "deleted-session",
        "session-version",
        "idle-expired",
        "absolute-expired",
        "clock-regressed",
    ],
)
def test_live_account_and_session_changes_invalidate_existing_resolver(
    db, corpus, change
):
    _, docs, principals = corpus
    principal = principals["contributor"]
    access = _access(db, principal)
    assert access.can_access_document(docs["alpha"], WRITE)
    account = USERS.c.id == principal.user_id
    session = SESSIONS.c.id == principal.session_id
    statements = {
        "inactive-account": update(USERS).where(account).values(is_active=False),
        "version-increment": update(USERS).where(account).values(auth_version=2),
        "role-changed": update(USERS).where(account).values(role="reader"),
        "username-changed": (
            update(USERS).where(account).values(username="renamed-user")
        ),
        "deleted-account": delete(USERS).where(account),
        "revoked-session": update(SESSIONS).where(session).values(revoked_at=NOW),
        "deleted-session": delete(SESSIONS).where(session),
        "session-version": update(SESSIONS).where(session).values(auth_version=2),
        "idle-expired": update(SESSIONS).where(session).values(
            last_seen_at=NOW - timedelta(seconds=1), idle_expires_at=NOW
        ),
        "absolute-expired": update(SESSIONS).where(session).values(
            last_seen_at=NOW - timedelta(seconds=1),
            idle_expires_at=NOW,
            absolute_expires_at=NOW,
        ),
        "clock-regressed": update(SESSIONS).where(session).values(
            last_seen_at=NOW + timedelta(seconds=1)
        ),
    }
    db.execute(statements[change])
    db.commit()
    assert access.resolve_document_ids(READ) == ()
    assert access.resolve_document_ids(WRITE) == ()


def test_membership_changes_and_document_reassignment_are_live(db, corpus):
    groups, docs, principals = corpus
    principal = principals["contributor"]
    access = _access(db, principal)
    predicate = GRANTS.c.group_id == groups["alpha"]
    member = GRANTS.c.user_id == principal.user_id

    db.execute(update(GRANTS).where(predicate, member).values(access_level="read"))
    db.commit()
    assert access.can_access_document(docs["alpha"], READ)
    assert not access.can_access_document(docs["alpha"], WRITE)

    db.execute(delete(GRANTS).where(predicate, member))
    db.commit()
    assert not access.can_access_document(docs["alpha"], READ)
    db.execute(
        update(DOCUMENTS)
        .where(DOCUMENTS.c.id == docs["alpha"])
        .values(group_id=groups["beta"])
    )
    db.commit()
    assert access.can_access_document(docs["alpha"], READ)
    db.execute(
        update(GROUPS).where(GROUPS.c.id == groups["beta"]).values(is_active=False)
    )
    db.commit()
    assert access.resolve_document_ids(READ) == ()


def test_reexecuted_query_rechecks_permissions_and_time(db, corpus):
    groups, docs, principals = corpus
    current = NOW
    principal = principals["contributor"]
    access = DocumentAccessService(db, principal, clock=lambda: current)
    query = access.document_ids_query(WRITE)
    assert db.scalars(query).all() == [docs["alpha"]]
    # Previously constructed statements must re-evaluate existing grants.
    db.execute(
        update(GRANTS)
        .where(
            GRANTS.c.group_id == groups["alpha"],
            GRANTS.c.user_id == principal.user_id,
        )
        .values(access_level="read")
    )
    db.commit()
    assert db.scalars(query).all() == []

    read_query = access.document_ids_query(READ)
    assert set(db.scalars(read_query).all()) == {docs["alpha"], docs["beta"]}
    # The clock is also observed again at execution, not query construction.
    current = principal.idle_expires_at
    assert db.scalars(read_query).all() == []


def test_resolution_does_not_autoflush_pending_grant(db, corpus):
    groups, _, principals = corpus
    principal = principals["outsider"]
    pending = GroupMembership(
        group_id=groups["alpha"], user_id=principal.user_id, access_level="write"
    )
    db.add(pending)
    access = _access(db, principal)
    assert access.resolve_document_ids(WRITE) == ()
    assert pending in db.new
    db.rollback()


def test_database_failure_is_generic_and_never_falls_back(db, corpus, monkeypatch):
    _, _, principals = corpus
    access = _access(db, principals["contributor"])

    def unavailable(*args, **kwargs):
        raise SQLAlchemyError("synthetic sensitive database detail")

    monkeypatch.setattr(db, "scalars", unavailable)
    with pytest.raises(DocumentAccessUnavailableError) as error:
        access.resolve_document_ids(READ)
    assert str(error.value) == "Document authorization is temporarily unavailable."
    assert error.value.__suppress_context__ is True


def test_invalid_clock_fails_closed(db, corpus):
    _, _, principals = corpus
    access = DocumentAccessService(
        db, principals["contributor"], clock=lambda: NOW.replace(tzinfo=None)
    )
    with pytest.raises(DocumentAccessUnavailableError):
        access.resolve_document_ids(READ)
