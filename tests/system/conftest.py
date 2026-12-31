"""Fail-closed access to runner-provisioned backend system-test resources."""

import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from sqlalchemy import delete, func, select, text

from app.core.config import settings
from app.database.models import AccessGroup, Chunk, Document
from app.database.session import SessionLocal, engine
from app.vector_store.client import get_qdrant_client


@pytest.fixture(scope="module")
def isolated_qdrant():
    """Verify ownership and emptiness before allowing real storage operations."""
    run_id = os.environ.get("KIP_SYSTEM_TEST_RUN_ID")
    if run_id is None:
        pytest.skip("Use scripts/run_isolated_backend_tests.py --system.")

    if re.fullmatch(r"[0-9a-f]{16}", run_id) is None:
        pytest.fail("Invalid isolated system-test run identifier.")

    target = f"kip_test_{run_id}"
    storage = Path(settings.upload_storage_dir).resolve()
    origin = urlsplit(str(settings.qdrant_url))
    checks = {
        "test environment": settings.environment == "test",
        "test database": settings.postgres_db == target,
        "test database owner": settings.postgres_user == "kip_test_runner",
        "test database address": (
            settings.postgres_host == "127.0.0.1"
            and settings.postgres_port != 5432
        ),
        "test collection": settings.qdrant_collection_name == target,
        "test Qdrant address": (
            origin.scheme == "http"
            and origin.hostname == "127.0.0.1"
            and origin.port not in (None, 6333)
            and origin.username is None
            and origin.password is None
            and origin.path in ("", "/")
            and not origin.query
            and not origin.fragment
        ),
        "temporary upload directory": (
            storage.is_dir()
            and storage.parent == Path(tempfile.gettempdir()).resolve()
            and storage.name.startswith("kip-test-")
            and not any(storage.iterdir())
        ),
        "provider disabled": settings.openai_api_key is None,
    }
    for name, passed in checks.items():
        if not passed:
            pytest.fail(f"System-test isolation guard failed: {name}")

    # Compare the actual connection target before trusting the empty DB.
    qdrant = None
    try:
        with SessionLocal() as session:
            actual_database = session.execute(
                text("SELECT current_database()")
            ).scalar_one()
            assert actual_database == target
            for model in (Document, Chunk):
                count = session.scalar(select(func.count()).select_from(model))
                assert count == 0, "Test relational database must start empty."

        qdrant = get_qdrant_client()
        names = {item.name for item in qdrant.get_collections().collections}
        assert names == {target}, "Test Qdrant instance must be dedicated."
        assert qdrant.count(collection_name=target, exact=True).count == 0

        yield qdrant
    finally:
        try:
            if qdrant is not None:
                qdrant.close()
        finally:
            get_qdrant_client.cache_clear()
            engine.dispose()


@pytest.fixture(scope="module")
def remove_upload_test_groups(isolated_qdrant):
    """Remove this test's documents, points and files in verified isolation."""

    def remove(group_ids):
        with SessionLocal() as db:
            documents = db.scalars(
                select(Document).where(Document.group_id.in_(group_ids))
            ).all()
            doc_ids = [document.id for document in documents]
            paths = [Path(document.storage_path).resolve() for document in documents]
            point_ids = db.scalars(
                select(Chunk.id).where(Chunk.document_id.in_(doc_ids))
            ).all()
        storage = Path(settings.upload_storage_dir).resolve()
        assert all(path.is_relative_to(storage) for path in paths)
        if point_ids:
            isolated_qdrant.delete(
                collection_name=settings.qdrant_collection_name,
                points_selector=[str(point_id) for point_id in point_ids],
                wait=True,
            )
        with SessionLocal() as db, db.begin():
            db.execute(delete(Document).where(Document.group_id.in_(group_ids)))
            db.execute(delete(AccessGroup).where(AccessGroup.id.in_(group_ids)))
        for path in paths:
            path.unlink(missing_ok=True)

    return remove
