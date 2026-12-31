"""Verify scoped uniqueness against disposable PostgreSQL and real DDL."""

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
from app.database.models import AccessGroup, Document
from app.database.session import engine

REVISION = "d42f6a18c903"
GROUP_UNIQUE = "uq_documents_group_sha256"
LEGACY_UNIQUE = "uq_documents_legacy_sha256"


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
        / f"{REVISION}_scope_document_deduplication.py"
    )
    spec = spec_from_file_location("scoped_deduplication_migration", path)
    assert spec is not None and spec.loader is not None
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)
    with Operations.context(MigrationContext.configure(connection)):
        getattr(migration, direction)()


def _assert_rejected(connection, statement):
    with pytest.raises(IntegrityError), connection.begin_nested():
        connection.execute(statement)


def _assert_scoped_schema(connection, schema):
    inspector = sa.inspect(connection)
    constraints = inspector.get_unique_constraints("documents", schema=schema)
    assert {tuple(item["column_names"]) for item in constraints} == {
        ("group_id", "sha256"),
    }
    assert any(item["name"] == GROUP_UNIQUE for item in constraints)
    index = next(
        item
        for item in inspector.get_indexes("documents", schema=schema)
        if item["name"] == LEGACY_UNIQUE
    )
    assert index["unique"]
    assert index["column_names"] == ["sha256"]
    assert "group_id IS NULL" in str(index["dialect_options"]["postgresql_where"])


def test_migrated_schema_enforces_independent_boundaries(connection):
    schema = connection.scalar(sa.text("SELECT current_schema()"))
    _assert_scoped_schema(connection, schema)

    groups = AccessGroup.__table__
    documents = Document.__table__
    group_a, group_b = uuid4(), uuid4()
    for group_id in (group_a, group_b):
        connection.execute(
            groups.insert().values(
                id=group_id,
                slug=f"dedup-{group_id.hex}",
                display_name="Synthetic group",
                is_active=True,
            )
        )

    digest = uuid4().hex + uuid4().hex

    def insert_document(group_id):
        return documents.insert().values(
            id=uuid4(),
            group_id=group_id,
            filename="synthetic.txt",
            content_type="text/plain",
            file_size_bytes=1,
            sha256=digest,
            storage_path=f"synthetic/{uuid4()}.txt",
        )

    for group in (group_a, group_b, None):
        connection.execute(insert_document(group))
        _assert_rejected(connection, insert_document(group))

    rows = connection.execute(
        sa.select(documents.c.id, documents.c.group_id).where(
            documents.c.sha256 == digest
        )
    ).all()
    assert len({row.id for row in rows}) == 3
    assert {row.group_id for row in rows} == {None, group_a, group_b}


def _legacy_table(connection):
    schema = f"kip_dedup_{uuid4().hex}"
    connection.execute(sa.text(f'CREATE SCHEMA "{schema}"'))
    connection.execute(sa.text(f'SET LOCAL search_path TO "{schema}"'))
    assert connection.scalar(sa.text("SELECT current_schema()")) == schema

    documents = sa.Table(
        "documents",
        sa.MetaData(),
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("group_id", sa.Uuid, nullable=True),
        sa.Column("sha256", sa.String(64), unique=True, nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("storage_path", sa.String(1024), nullable=False),
        schema=schema,
    )
    documents.create(connection)
    return schema, documents


def _values(group_id, digest):
    return {
        "id": uuid4(),
        "group_id": group_id,
        "sha256": digest,
        "filename": "synthetic.txt",
        "storage_path": f"synthetic/{uuid4()}.txt",
    }


def test_migration_preserves_rows_and_refuses_lossy_downgrade(connection):
    schema, documents = _legacy_table(connection)
    group_a, group_b = uuid4(), uuid4()
    legacy = _values(None, "a" * 64)
    assigned = _values(group_a, "b" * 64)
    connection.execute(documents.insert().values(**legacy))
    connection.execute(documents.insert().values(**assigned))

    def snapshot():
        return {
            row.id: dict(row._mapping)
            for row in connection.execute(sa.select(documents))
        }

    before = snapshot()
    _migrate(connection, "upgrade")
    assert snapshot() == before
    _assert_scoped_schema(connection, schema)

    cross_group = _values(group_b, assigned["sha256"])
    cross_legacy = _values(group_b, legacy["sha256"])
    connection.execute(documents.insert().values(**cross_group))
    connection.execute(documents.insert().values(**cross_legacy))
    _assert_rejected(
        connection, documents.insert().values(**_values(None, legacy["sha256"]))
    )
    _assert_rejected(
        connection,
        documents.insert().values(**_values(group_a, assigned["sha256"])),
    )

    with_duplicates = snapshot()
    with pytest.raises(RuntimeError, match="cross-boundary duplicates exist"):
        _migrate(connection, "downgrade")
    assert snapshot() == with_duplicates
    _assert_scoped_schema(connection, schema)

    # Remove only synthetic rows created after the upgrade.
    connection.execute(
        documents.delete().where(
            documents.c.id.in_([cross_group["id"], cross_legacy["id"]])
        )
    )
    assert snapshot() == before
    _migrate(connection, "downgrade")
    assert snapshot() == before
    uniques = sa.inspect(connection).get_unique_constraints(
        "documents", schema=schema
    )
    assert {tuple(item["column_names"]) for item in uniques} == {("sha256",)}
    _assert_rejected(
        connection,
        documents.insert().values(**_values(group_b, assigned["sha256"])),
    )


def test_upgrade_refuses_an_unexpected_global_unique_index(connection):
    schema, documents = _legacy_table(connection)
    extra = sa.Index("unexpected_hash_unique", documents.c.sha256, unique=True)
    extra.create(connection)

    with pytest.raises(RuntimeError, match="Unexpected additional unique"):
        _migrate(connection, "upgrade")

    constraints = sa.inspect(connection).get_unique_constraints(
        "documents", schema=schema
    )
    assert {tuple(item["column_names"]) for item in constraints} == {("sha256",)}
