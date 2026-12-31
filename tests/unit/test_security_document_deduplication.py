"""Scoped duplicate checks, constraint races and file ownership."""

from hashlib import sha256
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.base import Base
from app.database.models import AccessGroup, Document
from app.ingestion.services.document_service import (
    DuplicateDocumentError,
    persist_document,
)
from app.ingestion.services.storage import StoredFile


@pytest.fixture
def database():
    engine = create_engine("sqlite+pysqlite:///:memory:")

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            groups = [
                AccessGroup(slug=f"group-{n}", display_name=f"Group {n}")
                for n in (1, 2)
            ]
            db.add_all(groups)
            db.commit()
            yield db, groups[0].id, groups[1].id
    finally:
        engine.dispose()


def _file(tmp_path, content=b"synthetic scoped document"):
    path = tmp_path / f"{uuid4()}.txt"
    path.write_bytes(content)
    return StoredFile(
        path=path,
        sha256=sha256(content).hexdigest(),
        size_bytes=len(content),
        content_type="text/plain",
    )


def _persist(db, stored, group):
    return persist_document(db, "synthetic.txt", stored, group_id=group)


def test_identical_content_is_independent_across_groups_and_legacy(
    database, tmp_path
):
    db, group_a, group_b = database
    records = []
    for group in (None, group_a, group_b):
        stored = _file(tmp_path)
        doc = _persist(db, stored, group)
        assert doc.group_id == group
        records.append((doc.id, stored))

    assert len({doc_id for doc_id, _ in records}) == 3
    assert len({stored.path for _, stored in records}) == 3
    assert len({stored.sha256 for _, stored in records}) == 1
    assert len(db.scalars(select(Document)).all()) == 3

    for doc_id, stored in records:
        assert stored.path.exists()
        assert db.get(Document, doc_id).storage_path == str(stored.path)


@pytest.mark.parametrize("scope", ["legacy", "group"])
def test_same_boundary_duplicate_removes_only_new_file(database, tmp_path, scope):
    db, group_a, group_b = database
    group = None if scope == "legacy" else group_a
    original = _file(tmp_path)
    winner_id = _persist(db, original, group).id
    unrelated = _file(tmp_path)
    unrelated_id = _persist(db, unrelated, group_b).id

    duplicate = _file(tmp_path)
    with pytest.raises(DuplicateDocumentError, match="identical content"):
        _persist(db, duplicate, group)

    assert not duplicate.path.exists()
    assert original.path.exists() and unrelated.path.exists()
    assert {doc.id for doc in db.scalars(select(Document))} == {
        winner_id,
        unrelated_id,
    }


@pytest.mark.parametrize("scope", ["legacy", "group"])
def test_database_constraint_handles_a_stale_duplicate_check(
    database, tmp_path, monkeypatch, scope
):
    db, group_a, group_b = database
    group = None if scope == "legacy" else group_a
    original = _file(tmp_path)
    _persist(db, original, group)
    unrelated = _file(tmp_path)
    _persist(db, unrelated, group_b)

    scalar = db.scalar
    calls = []

    def stale_first_lookup(statement):
        calls.append(statement)
        if len(calls) == 1:
            return None
        return scalar(statement)

    monkeypatch.setattr(db, "scalar", stale_first_lookup)
    duplicate = _file(tmp_path)
    with pytest.raises(DuplicateDocumentError, match="identical content"):
        _persist(db, duplicate, group)

    assert len(calls) == 2
    assert not duplicate.path.exists()
    assert original.path.exists() and unrelated.path.exists()
    assert len(db.scalars(select(Document)).all()) == 2


def test_foreign_key_failure_is_not_a_cross_group_duplicate(database, tmp_path):
    db, group_a, _ = database
    original = _file(tmp_path)
    _persist(db, original, group_a)
    rejected = _file(tmp_path)

    with pytest.raises(IntegrityError):
        _persist(db, rejected, uuid4())

    assert not rejected.path.exists()
    assert original.path.exists()
    assert len(db.scalars(select(Document)).all()) == 1


def test_race_recovery_lookup_failure_still_cleans_new_file(
    database, tmp_path, monkeypatch
):
    db, group_a, _ = database
    original = _file(tmp_path)
    _persist(db, original, group_a)
    calls = []

    def fail_recovery(_statement):
        calls.append(1)
        if len(calls) == 1:
            return None
        raise SQLAlchemyError("synthetic lookup failure")

    monkeypatch.setattr(db, "scalar", fail_recovery)
    duplicate = _file(tmp_path)
    with pytest.raises(SQLAlchemyError, match="synthetic lookup failure"):
        _persist(db, duplicate, group_a)

    assert not duplicate.path.exists()
    assert original.path.exists()
    assert len(db.scalars(select(Document)).all()) == 1


def test_legacy_call_without_group_remains_quarantined(database, tmp_path):
    db, _, _ = database
    doc = persist_document(db, "synthetic.txt", _file(tmp_path))
    assert doc.group_id is None
