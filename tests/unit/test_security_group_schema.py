"""Relational integrity for explicit grants and unassigned legacy documents."""

from uuid import uuid4

import pytest
from sqlalchemy import create_engine, delete, func, select, text, update
from sqlalchemy.exc import IntegrityError

from app.database.base import Base
from app.database.models import (
    AccessGroup,
    Chunk,
    Document,
    GroupMembership,
    UserAccount,
)
from app.security.passwords import hash_password

GROUPS = AccessGroup.__table__
MEMBERSHIPS = GroupMembership.__table__
DOCUMENTS = Document.__table__
USERS = UserAccount.__table__
CHUNKS = Chunk.__table__


@pytest.fixture(scope="module")
def encoded_password():
    return hash_password("synthetic group schema test passphrase")


@pytest.fixture
def connection():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql("PRAGMA foreign_keys=ON")
            Base.metadata.create_all(conn)
            conn.commit()
            yield conn
    finally:
        engine.dispose()


def _add_user(connection, encoded_password, role="reader"):
    user_id = uuid4()
    connection.execute(
        USERS.insert().values(
            id=user_id,
            username=f"user-{user_id.hex}",
            password_hash=encoded_password,
            role=role,
            is_active=True,
        )
    )
    return user_id


def _group_values(**overrides):
    group_id = uuid4()
    return {
        "id": group_id,
        "slug": f"group-{group_id.hex}",
        "display_name": "Synthetic group",
        **overrides,
    }


def _add_group(connection, **overrides):
    values = _group_values(**overrides)
    connection.execute(GROUPS.insert().values(values))
    return values["id"]


def _add_document(connection, **overrides):
    document_id = uuid4()
    connection.execute(
        DOCUMENTS.insert().values(
            {
                "id": document_id,
                "filename": "synthetic.txt",
                "content_type": "text/plain",
                "file_size_bytes": 10,
                "sha256": uuid4().hex + uuid4().hex,
                "storage_path": "synthetic-test-only.txt",
                **overrides,
            }
        )
    )
    return document_id


def _grant(connection, group_id, user_id, access_level):
    connection.execute(
        MEMBERSHIPS.insert().values(
            group_id=group_id, user_id=user_id, access_level=access_level
        )
    )


def _assert_rejected(connection, statement):
    with pytest.raises(IntegrityError), connection.begin_nested():
        connection.execute(statement)


def test_default_group_is_inactive_and_grants_are_empty(connection):
    group_id = uuid4()
    # Text SQL intentionally bypasses the client-side SQLAlchemy default.
    connection.execute(
        text(
            "INSERT INTO access_groups (id, slug, display_name) "
            "VALUES (:id, 'test-group', 'Synthetic group')"
        ),
        {"id": group_id.hex},
    )
    assert (
        connection.scalar(select(GROUPS.c.is_active).where(GROUPS.c.id == group_id))
        is False
    )
    assert connection.scalar(select(func.count()).select_from(MEMBERSHIPS)) == 0


def test_legacy_documents_and_admin_are_not_automatically_assigned(
    connection, encoded_password
):
    _add_user(connection, encoded_password, role="administrator")
    document_id = _add_document(connection)
    _add_group(connection, is_active=True)

    row = connection.execute(
        select(DOCUMENTS.c.id, DOCUMENTS.c.group_id).where(
            DOCUMENTS.c.id == document_id
        )
    ).one()
    assert tuple(row) == (document_id, None)
    assert connection.scalar(select(func.count()).select_from(MEMBERSHIPS)) == 0


@pytest.mark.parametrize(
    "overrides",
    [
        {"slug": ""},
        {"slug": "xy"},
        {"slug": "UPPERCASE"},
        {"slug": " padded"},
        {"slug": "trailing "},
        {"slug": "a" * 65},
        {"display_name": ""},
        {"display_name": "  "},
        {"display_name": " padded"},
        {"display_name": "a" * 121},
    ],
)
def test_group_metadata_constraints(connection, overrides):
    _assert_rejected(connection, GROUPS.insert().values(_group_values(**overrides)))


def test_group_slug_is_unique(connection):
    _add_group(connection, slug="synthetic-finance")
    _assert_rejected(
        connection, GROUPS.insert().values(_group_values(slug="synthetic-finance"))
    )


def test_read_and_write_are_independent_explicit_group_grants(
    connection, encoded_password
):
    reader_id = _add_user(connection, encoded_password)
    contributor_id = _add_user(connection, encoded_password, role="contributor")
    group_a = _add_group(connection, is_active=True)
    group_b = _add_group(connection, is_active=True)
    _grant(connection, group_a, reader_id, "read")
    _grant(connection, group_a, contributor_id, "write")
    _grant(connection, group_b, contributor_id, "read")
    grants = connection.execute(
        select(
            MEMBERSHIPS.c.group_id, MEMBERSHIPS.c.user_id, MEMBERSHIPS.c.access_level
        )
    ).all()
    assert {tuple(row) for row in grants} == {
        (group_a, reader_id, "read"),
        (group_a, contributor_id, "write"),
        (group_b, contributor_id, "read"),
    }
    _assert_rejected(
        connection,
        MEMBERSHIPS.insert().values(
            group_id=group_a, user_id=reader_id, access_level="write"
        ),
    )


@pytest.mark.parametrize("level", ["owner", "admin", "READ", "", None])
def test_invalid_access_level_is_rejected(connection, encoded_password, level):
    user_id = _add_user(connection, encoded_password)
    group_id = _add_group(connection)
    _assert_rejected(
        connection,
        MEMBERSHIPS.insert().values(
            group_id=group_id, user_id=user_id, access_level=level
        ),
    )


def test_membership_requires_existing_group_and_user(connection, encoded_password):
    user_id = _add_user(connection, encoded_password)
    group_id = _add_group(connection)
    for grant_group, grant_user in [(uuid4(), user_id), (group_id, uuid4())]:
        _assert_rejected(
            connection,
            MEMBERSHIPS.insert().values(
                group_id=grant_group, user_id=grant_user, access_level="read"
            ),
        )


def test_document_cannot_reference_missing_group(connection):
    document_id = _add_document(connection)
    _assert_rejected(
        connection,
        update(DOCUMENTS).where(DOCUMENTS.c.id == document_id).values(group_id=uuid4()),
    )


def test_assigned_documents_prevent_group_deletion(connection, encoded_password):
    group_id = _add_group(connection, is_active=True)
    user_id = _add_user(connection, encoded_password)
    _grant(connection, group_id, user_id, "read")
    document_id = _add_document(connection, group_id=group_id)
    connection.execute(
        CHUNKS.insert().values(
            document_id=document_id, chunk_index=0, content="synthetic"
        )
    )

    _assert_rejected(connection, delete(GROUPS).where(GROUPS.c.id == group_id))
    assert (
        connection.scalar(
            select(DOCUMENTS.c.group_id).where(DOCUMENTS.c.id == document_id)
        )
        == group_id
    )
    assert connection.scalar(select(func.count()).select_from(MEMBERSHIPS)) == 1
    assert connection.scalar(select(func.count()).select_from(CHUNKS)) == 1


def test_deleting_unassigned_group_removes_only_its_grants(
    connection, encoded_password
):
    group_a = _add_group(connection)
    group_b = _add_group(connection)
    user_id = _add_user(connection, encoded_password)
    _grant(connection, group_a, user_id, "read")
    _grant(connection, group_b, user_id, "write")
    _add_document(connection, group_id=group_b)

    connection.execute(delete(GROUPS).where(GROUPS.c.id == group_a))
    assert connection.scalar(select(MEMBERSHIPS.c.group_id)) == group_b
    assert connection.scalar(select(DOCUMENTS.c.group_id)) == group_b


def test_deleting_account_removes_grants_but_not_documents(
    connection, encoded_password
):
    user_id = _add_user(connection, encoded_password)
    group_id = _add_group(connection)
    _grant(connection, group_id, user_id, "read")
    _add_document(connection, group_id=group_id)

    connection.execute(delete(USERS).where(USERS.c.id == user_id))
    assert connection.scalar(select(func.count()).select_from(MEMBERSHIPS)) == 0
    assert connection.scalar(select(DOCUMENTS.c.group_id)) == group_id
