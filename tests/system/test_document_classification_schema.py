"""Verify classification constraints and guarded migration on PostgreSQL."""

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
from app.database.session import engine

REVISION = "e7c19d2f4a8b"
LABELS = ("unclassified", "internal", "confidential", "restricted")
INVALID_LABELS = (None, "", "public", "unknown", "Internal", "internal ", " internal")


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
        / f"{REVISION}_add_document_classification.py"
    )
    spec = spec_from_file_location("document_classification_migration", path)
    assert spec is not None and spec.loader is not None
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)
    with Operations.context(MigrationContext.configure(connection)):
        getattr(migration, direction)()


def _assert_rejected(connection, statement):
    with pytest.raises(IntegrityError), connection.begin_nested():
        connection.execute(statement)


def _assert_classification_schema(connection, schema):
    inspector = sa.inspect(connection)
    columns = {
        item["name"]: item
        for item in inspector.get_columns("documents", schema=schema)
    }
    column = columns["classification"]
    assert not column["nullable"]
    assert column["type"].length == 20
    assert "'unclassified'" in column["default"]
    checks = inspector.get_check_constraints("documents", schema=schema)
    assert "ck_documents_classification" in {item["name"] for item in checks}


def _values(group_id=None):
    return {
        "id": uuid4(),
        "group_id": group_id,
        "filename": "synthetic.txt",
        "content_type": "text/plain",
        "file_size_bytes": 1,
        "sha256": uuid4().hex + uuid4().hex,
        "storage_path": f"synthetic/{uuid4()}.txt",
    }


def test_real_migrated_schema_enforces_classification(connection):
    schema = connection.scalar(sa.text("SELECT current_schema()"))
    _assert_classification_schema(connection, schema)

    # Reflect the actual database, so ORM defaults cannot mask a missing
    # PostgreSQL server default.
    documents = sa.Table(
        "documents", sa.MetaData(), schema=schema, autoload_with=connection
    )
    assert documents.c.classification.default is None
    values = _values()
    connection.execute(documents.insert().values(**values))
    target = documents.c.id == values["id"]
    read_label = sa.select(documents.c.classification).where(target)
    assert connection.scalar(read_label) == "unclassified"

    for label in LABELS:
        connection.execute(
            documents.update().where(target).values(classification=label)
        )
        assert connection.scalar(read_label) == label

    for label in INVALID_LABELS:
        _assert_rejected(
            connection, documents.insert().values(**_values(), classification=label)
        )
        _assert_rejected(
            connection,
            documents.update().where(target).values(classification=label),
        )
        assert connection.scalar(read_label) == "restricted"


def _prior_schema(connection):
    """Freeze a representative schema before the classification revision."""
    schema = f"kip_classification_{uuid4().hex}"
    connection.execute(sa.text(f'CREATE SCHEMA "{schema}"'))
    connection.execute(sa.text(f'SET LOCAL search_path TO "{schema}"'))
    assert connection.scalar(sa.text("SELECT current_schema()")) == schema

    metadata = sa.MetaData(schema=schema)
    groups = sa.Table(
        "access_groups", metadata, sa.Column("id", sa.Uuid, primary_key=True)
    )
    documents = sa.Table(
        "documents",
        metadata,
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("group_id", sa.Uuid, sa.ForeignKey(groups.c.id)),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("content_type", sa.String(100), nullable=False),
        sa.Column("file_size_bytes", sa.BigInteger, nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("storage_path", sa.String(1024), nullable=False),
        sa.UniqueConstraint("group_id", "sha256", name="uq_documents_group_sha256"),
        sa.Index(
            "uq_documents_legacy_sha256",
            "sha256",
            unique=True,
            postgresql_where=sa.text("group_id IS NULL"),
        ),
    )
    chunks = sa.Table(
        "chunks",
        metadata,
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column(
            "document_id",
            sa.Uuid,
            sa.ForeignKey(documents.c.id),
            nullable=False,
        ),
        sa.Column("content", sa.Text, nullable=False),
    )
    metadata.create_all(connection)
    group_id = uuid4()
    connection.execute(groups.insert().values(id=group_id))
    for value in (_values(), _values(group_id)):
        connection.execute(documents.insert().values(**value))
        connection.execute(
            chunks.insert().values(
                id=uuid4(), document_id=value["id"], content="synthetic evidence"
            )
        )
    return schema, documents, chunks


def test_upgrade_and_guarded_downgrade_preserve_existing_rows(connection):
    schema, documents, chunks = _prior_schema(connection)

    def snapshot():
        return (
            connection.execute(sa.select(documents).order_by(documents.c.id)).all(),
            connection.execute(sa.select(chunks).order_by(chunks.c.id)).all(),
        )

    before = snapshot()
    _migrate(connection, "upgrade")
    _assert_classification_schema(connection, schema)
    assert snapshot() == before

    # Every existing row has the unknown label, regardless of ownership.
    current = sa.Table(
        "documents", sa.MetaData(), schema=schema, autoload_with=connection
    )
    assert connection.scalars(sa.select(current.c.classification)).all() == [
        "unclassified",
        "unclassified",
    ]
    new_values = _values()
    connection.execute(current.insert().values(**new_values))
    target = current.c.id == new_values["id"]
    label_query = sa.select(current.c.classification).where(target)
    assert connection.scalar(label_query) == "unclassified"

    for label in LABELS[1:]:
        connection.execute(
            current.update().where(target).values(classification=label)
        )
        with pytest.raises(RuntimeError, match="Refusing to remove"):
            _migrate(connection, "downgrade")
        assert connection.scalar(label_query) == label
        _assert_classification_schema(connection, schema)

    # Remove the synthetic post-upgrade row, not a migrated document.
    connection.execute(current.delete().where(target))
    assert snapshot() == before
    _migrate(connection, "downgrade")
    assert snapshot() == before
    inspector = sa.inspect(connection)
    assert "classification" not in {
        column["name"]
        for column in inspector.get_columns("documents", schema=schema)
    }
    assert "uq_documents_group_sha256" in {
        constraint["name"]
        for constraint in inspector.get_unique_constraints("documents", schema=schema)
    }
    assert "uq_documents_legacy_sha256" in {
        index["name"]
        for index in inspector.get_indexes("documents", schema=schema)
    }
