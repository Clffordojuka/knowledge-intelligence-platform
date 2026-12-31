"""Exercise ORM and migration-created identity schemas in disposable SQLite."""

from datetime import UTC, datetime, timedelta
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import (
    BigInteger,
    Column,
    MetaData,
    String,
    Table,
    Uuid,
    create_engine,
    delete,
    func,
    inspect,
    select,
    text,
)
from sqlalchemy.exc import IntegrityError

from app.database.models import AuthSession, Chunk, UserAccount
from app.security.passwords import hash_password
from app.security.session_tokens import digest_session_token, generate_session_token

USERS = UserAccount.__table__
SESSIONS = AuthSession.__table__
NOW = datetime(2026, 1, 1, tzinfo=UTC)
REVISION = "7fb84c2910e2"


def _load_migration():
    path = (
        Path(__file__).resolve().parents[2]
        / "migrations"
        / "versions"
        / f"{REVISION}_add_identity_and_sessions.py"
    )
    spec = spec_from_file_location("identity_migration", path)
    assert spec is not None and spec.loader is not None
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _migrate(connection, direction):
    module = _load_migration()
    with Operations.context(MigrationContext.configure(connection)):
        getattr(module, direction)()


@pytest.fixture(scope="module")
def encoded_password():
    return hash_password("synthetic test passphrase")


@pytest.fixture(params=["orm", "migration"])
def connection(request):
    engine = create_engine("sqlite+pysqlite:///:memory:")
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql("PRAGMA foreign_keys=ON")
            if request.param == "orm":
                USERS.create(conn)
                SESSIONS.create(conn)
            else:
                _migrate(conn, "upgrade")
            conn.commit()
            yield conn
    finally:
        engine.dispose()


def _create_user(connection, encoded_password, **overrides):
    user_id = uuid4()
    # Core insert with table defaults; tests separately inspect server defaults.
    connection.execute(
        USERS.insert().values(
            {
                "id": user_id,
                "username": f"user-{user_id.hex}",
                "password_hash": encoded_password,
                **overrides,
            }
        )
    )
    return user_id


def _session_values(user_id, **overrides):
    return {
        "id": uuid4(),
        "user_id": user_id,
        "token_digest": digest_session_token(generate_session_token()),
        "csrf_token_digest": digest_session_token(generate_session_token()),
        "auth_version": 1,
        "created_at": NOW,
        "last_seen_at": NOW,
        "idle_expires_at": NOW + timedelta(minutes=15),
        "absolute_expires_at": NOW + timedelta(hours=8),
        **overrides,
    }


def _assert_rejected(connection, statement):
    with pytest.raises(IntegrityError), connection.begin_nested():
        connection.execute(statement)


def test_schema_contains_only_digests_and_initially_no_identities(connection):
    assert {"token_digest", "csrf_token_digest"}.issubset(SESSIONS.c.keys())
    assert not {"token", "csrf_token", "password"}.intersection(SESSIONS.c.keys())
    assert "password" not in USERS.c
    assert connection.scalar(select(func.count()).select_from(USERS)) == 0
    assert connection.scalar(select(func.count()).select_from(SESSIONS)) == 0


def test_database_defaults_do_not_activate_or_elevate_accounts(
    connection, encoded_password
):
    user_id = uuid4()
    connection.execute(
        text(
            "INSERT INTO users (id, username, password_hash) "
            "VALUES (:id, :username, :password_hash)"
        ),
        {
            "id": user_id.hex,
            "username": "local-user",
            "password_hash": encoded_password,
        },
    )
    user = connection.execute(select(USERS).where(USERS.c.id == user_id)).one()
    assert user.role == "reader"
    assert user.is_active is False
    assert user.auth_version == 1
    assert user.created_at is not None
    assert user.updated_at is not None


@pytest.mark.parametrize(
    "field,value",
    [
        ("username", "ab"),
        ("username", "Uppercase"),
        ("username", " padded "),
        ("role", "superuser"),
        ("auth_version", 0),
        ("password_hash", "plaintext-not-a-hash"),
    ],
)
def test_invalid_account_state_is_rejected(
    connection, encoded_password, field, value
):
    with pytest.raises(IntegrityError), connection.begin_nested():
        _create_user(connection, encoded_password, **{field: value})


def test_duplicate_username_is_rejected(connection, encoded_password):
    _create_user(connection, encoded_password, username="same-user")
    with pytest.raises(IntegrityError), connection.begin_nested():
        _create_user(connection, encoded_password, username="same-user")


def test_session_has_independent_digests_and_expiration(
    connection, encoded_password
):
    user_id = _create_user(connection, encoded_password, is_active=True)
    values = _session_values(user_id)
    connection.execute(SESSIONS.insert().values(values))
    session = connection.execute(
        select(SESSIONS).where(SESSIONS.c.id == values["id"])
    ).one()
    assert session.user_id == user_id
    assert session.token_digest == values["token_digest"]
    assert session.csrf_token_digest == values["csrf_token_digest"]
    assert session.token_digest != session.csrf_token_digest
    assert session.revoked_at is None
    assert session.idle_expires_at < session.absolute_expires_at


@pytest.mark.parametrize(
    "field,value",
    [
        ("token_digest", "a" * 63),
        ("csrf_token_digest", "A" * 64),
        ("auth_version", 0),
        ("last_seen_at", NOW - timedelta(seconds=1)),
        ("idle_expires_at", NOW),
        ("idle_expires_at", NOW + timedelta(hours=9)),
        ("revoked_at", NOW - timedelta(seconds=1)),
    ],
)
def test_invalid_session_state_is_rejected(
    connection, encoded_password, field, value
):
    user_id = _create_user(connection, encoded_password)
    values = _session_values(user_id, **{field: value})
    _assert_rejected(connection, SESSIONS.insert().values(values))


def test_csrf_and_session_credentials_must_differ(connection, encoded_password):
    user_id = _create_user(connection, encoded_password)
    values = _session_values(user_id)
    values["csrf_token_digest"] = values["token_digest"]
    _assert_rejected(connection, SESSIONS.insert().values(values))


def test_duplicate_session_digest_is_rejected(connection, encoded_password):
    user_id = _create_user(connection, encoded_password)
    values = _session_values(user_id)
    connection.execute(SESSIONS.insert().values(values))
    duplicate = _session_values(user_id, token_digest=values["token_digest"])
    _assert_rejected(connection, SESSIONS.insert().values(duplicate))


def test_session_requires_an_existing_user(connection):
    _assert_rejected(connection, SESSIONS.insert().values(_session_values(uuid4())))


def test_hard_delete_cascades_to_sessions(connection, encoded_password):
    user_id = _create_user(connection, encoded_password)
    connection.execute(SESSIONS.insert().values(_session_values(user_id)))
    connection.execute(delete(USERS).where(USERS.c.id == user_id))
    assert connection.scalar(select(func.count()).select_from(SESSIONS)) == 0


def test_migration_is_additive_and_reversible_for_legacy_documents():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql("PRAGMA foreign_keys=ON")
            # Freeze a representative pre-identity document schema rather than
            # letting later ORM ownership columns change this historical test.
            legacy_documents = Table(
                "documents",
                MetaData(),
                Column("id", Uuid(), primary_key=True),
                Column("filename", String(255), nullable=False),
                Column("content_type", String(100), nullable=False),
                Column("file_size_bytes", BigInteger(), nullable=False),
                Column("sha256", String(64), nullable=False, unique=True),
                Column("storage_path", String(1024), nullable=False),
            )
            legacy_documents.create(conn)
            Chunk.__table__.create(conn)
            document_id = uuid4()
            conn.execute(
                legacy_documents.insert().values(
                    id=document_id,
                    filename="synthetic.txt",
                    content_type="text/plain",
                    file_size_bytes=10,
                    sha256="a" * 64,
                    storage_path="synthetic-test-only.txt",
                )
            )
            conn.execute(
                Chunk.__table__.insert().values(
                    document_id=document_id,
                    chunk_index=0,
                    content="synthetic",
                )
            )
            for direction in ("upgrade", "downgrade", "upgrade"):
                _migrate(conn, direction)
                tables = set(inspect(conn).get_table_names())
                assert {"documents", "chunks"}.issubset(tables)
                identity_tables = {"users", "auth_sessions"}
                if direction == "upgrade":
                    assert identity_tables.issubset(tables)
                    assert conn.scalar(select(func.count()).select_from(USERS)) == 0
                else:
                    assert not tables.intersection(identity_tables)
                assert conn.scalar(
                    select(legacy_documents.c.id)
                ) == document_id
                assert conn.scalar(select(Chunk.__table__.c.content)) == "synthetic"
    finally:
        engine.dispose()
