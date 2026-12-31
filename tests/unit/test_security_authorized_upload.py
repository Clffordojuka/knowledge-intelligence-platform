"""Authorization must hold before persistence and through the metadata commit."""

from datetime import UTC, datetime
from hashlib import sha256
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, event, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.base import Base
from app.database.models import AccessGroup, AuthSession, Document, GroupMembership
from app.ingestion.services.document_service import persist_authorized_document
from app.ingestion.services.storage import StoredFile
from app.security.document_access import (
    DocumentAccessDeniedError,
    DocumentAccessUnavailableError,
)


@pytest.fixture
def setup(upload_identity_factory):
    engine = create_engine("sqlite+pysqlite:///:memory:")

    @event.listens_for(engine, "connect")
    def foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            group, actor = upload_identity_factory(db)
            yield db, group, actor
    finally:
        engine.dispose()


def _file(tmp_path):
    data = b"synthetic confidential upload"
    path = tmp_path / f"{uuid4()}.txt"
    path.write_bytes(data)
    return StoredFile(
        path=path, sha256=sha256(data).hexdigest(),
        size_bytes=len(data), content_type="text/plain",
    )


def _persist(db, group, actor, stored):
    return persist_authorized_document(
        db, "synthetic.txt", stored, group_id=group, principal=actor
    )


def test_authorized_persistence_binds_the_explicit_group(setup, tmp_path):
    db, group, actor = setup
    stored = _file(tmp_path)
    document = _persist(db, group, actor, stored)
    assert document.group_id == group
    assert document.storage_path == str(stored.path)
    assert stored.path.exists()


@pytest.mark.parametrize("change", ["revoked", "inactive", "read_only", "ungranted"])
def test_stale_access_never_creates_a_document(setup, tmp_path, change):
    db, group, actor = setup
    if change == "revoked":
        db.execute(
            update(AuthSession).where(AuthSession.id == actor.session_id)
            .values(revoked_at=datetime.now(UTC))
        )
    elif change == "inactive":
        db.execute(
            update(AccessGroup).where(AccessGroup.id == group).values(is_active=False)
        )
    elif change == "read_only":
        db.execute(
            update(GroupMembership).where(GroupMembership.group_id == group)
            .values(access_level="read")
        )
    else:
        group = uuid4()
    db.commit()

    stored = _file(tmp_path)
    with pytest.raises(DocumentAccessDeniedError):
        _persist(db, group, actor, stored)
    assert not stored.path.exists()
    assert db.scalars(select(Document)).all() == []


def test_authorization_store_failure_removes_uncommitted_file(
    setup, tmp_path, monkeypatch
):
    db, group, actor = setup
    stored = _file(tmp_path)
    scalars = db.scalars

    def unavailable(*args, **kwargs):
        raise SQLAlchemyError("synthetic permission-store failure")

    monkeypatch.setattr(db, "scalars", unavailable)
    with pytest.raises(DocumentAccessUnavailableError):
        _persist(db, group, actor, stored)
    monkeypatch.setattr(db, "scalars", scalars)
    assert not stored.path.exists()
    assert db.scalars(select(Document)).all() == []


def test_authorization_is_rechecked_after_document_flush(setup, tmp_path):
    db, group, actor = setup
    stored = _file(tmp_path)

    def simulate_grant_change(session, _):
        session.execute(
            update(GroupMembership.__table__)
            .where(GroupMembership.__table__.c.group_id == group)
            .values(access_level="read")
        )

    # Deliberately mutate the grant within the same transaction during flush.
    # A real concurrent PostgreSQL mutation would be blocked by row locks.
    event.listen(db, "after_flush", simulate_grant_change, once=True)
    with pytest.raises(DocumentAccessDeniedError):
        _persist(db, group, actor, stored)
    assert not stored.path.exists()
    assert db.scalars(select(Document)).all() == []
    assert db.scalar(
        select(GroupMembership.access_level).where(GroupMembership.group_id == group)
    ) == "write"
