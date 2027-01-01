"""Classification storage invariants; labels never grant access."""

from hashlib import sha256
from uuid import uuid4

import pytest
from sqlalchemy import MetaData, Table, create_engine, event, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.schemas.documents import DocumentResponse
from app.database.base import Base
from app.database.models import AccessGroup, Document
from app.ingestion.services.document_service import (
    persist_authorized_document,
    persist_document,
)
from app.ingestion.services.storage import StoredFile
from app.security.document_access import DocumentAccessMode, DocumentAccessService
from app.security.document_classification import DocumentClassification

LABELS = ("unclassified", "internal", "confidential", "restricted")
INVALID_LABELS = (None, "", "public", "unknown", "Internal", "internal ", " internal")


@pytest.fixture
def db():
    engine = create_engine("sqlite+pysqlite:///:memory:")

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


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


def _file(tmp_path):
    content = b"synthetic classification fixture"
    path = tmp_path / f"{uuid4()}.txt"
    path.write_bytes(content)
    return StoredFile(
        path=path,
        sha256=sha256(content).hexdigest(),
        size_bytes=len(content),
        content_type="text/plain",
    )


def test_canonical_labels():
    assert tuple(label.value for label in DocumentClassification) == LABELS


def test_orm_default_and_public_response(db):
    document = Document(**_values())
    db.add(document)
    db.commit()
    db.refresh(document)
    assert document.classification == "unclassified"
    assert document.group_id is None
    assert "classification" not in DocumentResponse.model_validate(
        document
    ).model_dump()


def test_server_default_without_orm(db):
    documents = Table("documents", MetaData(), autoload_with=db.connection())
    assert documents.c.classification.default is None
    values = _values()
    # Reflected SQLite UUID columns use CHAR(32).
    values["id"] = values["id"].hex
    db.execute(documents.insert().values(**values))
    assert db.scalar(
        select(documents.c.classification).where(documents.c.id == values["id"])
    ) == "unclassified"


@pytest.mark.parametrize("label", LABELS)
def test_database_accepts_only_defined_labels(db, label):
    values = _values()
    db.execute(Document.__table__.insert().values(**values, classification=label))
    assert db.get(Document, values["id"]).classification == label


@pytest.mark.parametrize("label", INVALID_LABELS)
def test_database_rejects_invalid_label_insert_and_update(db, label):
    documents = Document.__table__
    with pytest.raises(IntegrityError), db.begin_nested():
        db.execute(documents.insert().values(**_values(), classification=label))

    document = Document(**_values())
    db.add(document)
    db.flush()
    with pytest.raises(IntegrityError), db.begin_nested():
        db.execute(
            documents.update()
            .where(documents.c.id == document.id)
            .values(classification=label)
        )
    db.refresh(document)
    assert document.classification == "unclassified"


@pytest.mark.parametrize("assigned", [False, True])
def test_trusted_ingestion_defaults_to_unclassified(db, tmp_path, assigned):
    group_id = None
    if assigned:
        group = AccessGroup(slug="classification-test", display_name="Synthetic")
        db.add(group)
        db.commit()
        group_id = group.id

    doc = persist_document(
        db, "synthetic.txt", _file(tmp_path), group_id=group_id
    )
    assert doc.classification == "unclassified"
    assert doc.group_id == group_id


def test_authorized_ingestion_defaults_to_unclassified(
    db, tmp_path, upload_identity_factory
):
    group_id, principal = upload_identity_factory(db)
    doc = persist_authorized_document(
        db,
        "synthetic.txt",
        _file(tmp_path),
        group_id=group_id,
        principal=principal,
    )
    assert doc.classification == "unclassified"
    assert doc.group_id == group_id


def test_classification_never_creates_group_access(db, upload_identity_factory):
    group_id, principal = upload_identity_factory(db)
    other = AccessGroup(
        slug="other-classification-group", display_name="Other", is_active=True
    )
    db.add(other)
    db.flush()
    allowed = Document(**_values(group_id))
    denied = Document(**_values(other.id))
    unassigned = Document(**_values())
    db.add_all([allowed, denied, unassigned])
    db.commit()
    service = DocumentAccessService(db, principal)

    for label in LABELS:
        for document in (allowed, denied, unassigned):
            document.classification = label
        db.commit()
        assert service.can_access_document(allowed.id, DocumentAccessMode.READ)
        assert not service.can_access_document(denied.id, DocumentAccessMode.READ)
        assert not service.can_access_document(
            unassigned.id, DocumentAccessMode.READ
        )
