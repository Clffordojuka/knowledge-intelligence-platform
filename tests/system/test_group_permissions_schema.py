"""Check the actual PostgreSQL migration and preservation of legacy records."""

import os
import re
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.database.models import AccessGroup, GroupMembership
from app.database.session import engine

REVISION = "c61e7b294fa3"
GROUPS = AccessGroup.__table__
MEMBERSHIPS = GroupMembership.__table__


@pytest.fixture
def connection():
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
        transaction = conn.begin()
        try:
            identity = conn.execute(
                sa.text("SELECT current_database(), current_user")
            ).one()
            assert tuple(identity) == (target, "kip_test_runner")
            assert conn.dialect.name == "postgresql"
            yield conn
        finally:
            transaction.rollback()


def _migrate(connection, direction):
    path = (
        Path(__file__).resolve().parents[2]
        / "migrations"
        / "versions"
        / f"{REVISION}_add_group_permissions.py"
    )
    spec = spec_from_file_location("group_permissions_migration", path)
    assert spec is not None and spec.loader is not None
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    with Operations.context(MigrationContext.configure(connection)):
        getattr(module, direction)()


def test_group_permissions_schema_is_present_in_disposable_postgres(connection):
    inspector = sa.inspect(connection)
    assert {"documents", "users", "access_groups", "group_memberships"}.issubset(
        inspector.get_table_names()
    )
    owner = next(
        column
        for column in inspector.get_columns("documents")
        if column["name"] == "group_id"
    )
    assert owner["nullable"] is True
    assert owner["default"] is None
    assert inspector.get_pk_constraint("group_memberships")["constrained_columns"] == [
        "group_id",
        "user_id",
    ]

    expected = [
        ("documents", ["group_id"], "access_groups", "RESTRICT"),
        ("group_memberships", ["group_id"], "access_groups", "CASCADE"),
        ("group_memberships", ["user_id"], "users", "CASCADE"),
    ]
    for table, columns, target, ondelete in expected:
        assert any(
            item["constrained_columns"] == columns
            and item["referred_table"] == target
            and item["referred_columns"] == ["id"]
            and item["options"].get("ondelete") == ondelete
            for item in inspector.get_foreign_keys(table)
        )
    for table, columns in [
        ("documents", ["group_id"]),
        ("group_memberships", ["user_id"]),
    ]:
        assert any(
            item["column_names"] == columns for item in inspector.get_indexes(table)
        )
    assert any(
        item["column_names"] == ["slug"]
        for item in inspector.get_unique_constraints("access_groups")
    )
    for table, names in [
        ("access_groups", {"ck_access_groups_slug", "ck_access_groups_display_name"}),
        ("group_memberships", {"ck_group_memberships_access_level"}),
    ]:
        assert names.issubset(
            {item["name"] for item in inspector.get_check_constraints(table)}
        )
    assert connection.scalar(sa.text("SELECT count(*) FROM access_groups")) == 0
    assert connection.scalar(sa.text("SELECT count(*) FROM group_memberships")) == 0
    assert (
        connection.scalar(
            sa.text("SELECT count(*) FROM documents WHERE group_id IS NOT NULL")
        )
        == 0
    )


def test_group_migration_preserves_legacy_rows_and_guards_downgrade(connection):
    # All writes and DDL occur in a new schema, rolled back by the fixture.
    # No public-schema rows or tables are changed by this test.
    schema = f"kip_group_test_{uuid4().hex}"
    connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
    connection.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
    assert connection.scalar(sa.text("SELECT current_schema()")) == schema

    metadata = sa.MetaData()
    users = sa.Table(
        "users",
        metadata,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("username", sa.String(64), nullable=False),
    )
    documents = sa.Table(
        "documents",
        metadata,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("sha256", sa.String(64), unique=True, nullable=False),
        sa.Column("storage_path", sa.String(1024), nullable=False),
    )
    chunks = sa.Table(
        "chunks",
        metadata,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "document_id",
            sa.Uuid(),
            sa.ForeignKey("documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("content", sa.Text(), nullable=False),
    )
    metadata.create_all(connection)
    user = {"id": uuid4(), "username": "synthetic-admin"}
    document = {
        "id": uuid4(),
        "filename": "synthetic-legacy.txt",
        "sha256": "a" * 64,
        "storage_path": "synthetic-test-only.txt",
    }
    chunk = {"id": uuid4(), "document_id": document["id"], "content": "synthetic"}
    for table, values in [(users, user), (documents, document), (chunks, chunk)]:
        connection.execute(table.insert().values(values))

    _migrate(connection, "upgrade")
    for table, values in [(users, user), (documents, document), (chunks, chunk)]:
        assert dict(connection.execute(sa.select(table)).mappings().one()) == values
    assert connection.scalar(sa.text("SELECT group_id FROM documents")) is None
    assert connection.scalar(sa.text("SELECT count(*) FROM access_groups")) == 0
    assert connection.scalar(sa.text("SELECT count(*) FROM group_memberships")) == 0

    # The migration-created tables have the same defaults and foreign-key
    # behavior as the ORM tables, including the non-destructive document FK.
    group_id = uuid4()
    connection.execute(
        sa.text(
            "INSERT INTO access_groups (id, slug, display_name) "
            "VALUES (:id, 'synthetic-group', 'Synthetic group')"
        ),
        {"id": group_id},
    )
    assert connection.scalar(sa.select(GROUPS.c.is_active)) is False

    # Even an inactive existing group makes a downgrade destructive.
    with pytest.raises(
        RuntimeError, match="Refusing to remove existing group permissions"
    ):
        _migrate(connection, "downgrade")

    connection.execute(
        MEMBERSHIPS.insert().values(
            group_id=group_id, user_id=user["id"], access_level="read"
        )
    )
    connection.execute(
        sa.text("UPDATE documents SET group_id = :group_id WHERE id = :id"),
        {"group_id": group_id, "id": document["id"]},
    )
    with pytest.raises(IntegrityError), connection.begin_nested():
        connection.execute(sa.delete(GROUPS).where(GROUPS.c.id == group_id))
    with pytest.raises(IntegrityError), connection.begin_nested():
        connection.execute(
            MEMBERSHIPS.insert().values(
                group_id=group_id, user_id=user["id"], access_level="write"
            )
        )
    with pytest.raises(
        RuntimeError, match="Refusing to remove existing group permissions"
    ):
        _migrate(connection, "downgrade")
    assert connection.scalar(sa.text("SELECT group_id FROM documents")) == group_id
    assert connection.scalar(sa.select(MEMBERSHIPS.c.access_level)) == "read"

    # Explicitly undo the synthetic ownership and grants, never a real grant.
    connection.execute(sa.text("UPDATE documents SET group_id = NULL"))
    connection.execute(sa.delete(MEMBERSHIPS))
    connection.execute(sa.delete(GROUPS))
    _migrate(connection, "downgrade")

    inspector = sa.inspect(connection)
    assert set(inspector.get_table_names(schema=schema)) == {
        "users",
        "documents",
        "chunks",
    }
    assert "group_id" not in {
        column["name"] for column in inspector.get_columns("documents", schema=schema)
    }
    for table, values in [(users, user), (documents, document), (chunks, chunk)]:
        assert dict(connection.execute(sa.select(table)).mappings().one()) == values
