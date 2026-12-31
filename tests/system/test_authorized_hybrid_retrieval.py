"""Real PostgreSQL and Qdrant authorization using only synthetic evidence."""

from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from qdrant_client.models import PointStruct
from sqlalchemy import delete

from app.core.config import settings
from app.database.models import Chunk, Document, GroupMembership, UserAccount
from app.database.session import SessionLocal
from app.retrieval.authorized_search import search_authorized_hybrid_chunks
from app.security.document_access import DocumentAccessDeniedError
from app.security.retrieval_access import resolve_retrieval_scope

PRIVATE_MARKER = "SECRET-PRIVATE-SYNTHETIC-999"


def test_real_hybrid_filtering_and_canonical_hydration(
    isolated_qdrant, remove_upload_test_groups, upload_identity_factory
):
    groups = []
    users = []
    doc_ids = {}
    chunk_ids = {}
    query_vector = [0.0] * settings.embedding_dimension
    query_vector[0] = 1.0
    lower_vector = [0.0] * settings.embedding_dimension
    lower_vector[0] = 0.2
    lower_vector[1] = 0.98
    embedding = SimpleNamespace(embed_query=lambda _: query_vector)
    collection = settings.qdrant_collection_name
    try:
        with SessionLocal() as db:
            for _ in range(2):
                group, actor = upload_identity_factory(db)
                groups.append(group)
                users.append(actor)
            allowed, private = groups
            texts = {
                "alpha": "Alpha public-to-group synthetic policy.",
                "beta": "Beta unrelated synthetic finance policy.",
                "gamma": "Gamma unrelated synthetic travel policy.",
                "private": PRIVATE_MARKER,
                "pending": PRIVATE_MARKER + " pending",
            }
            points = []
            for name, text in texts.items():
                group = private if name == "private" else allowed
                doc_id, chunk_id = uuid4(), uuid4()
                doc_ids[name], chunk_ids[name] = doc_id, chunk_id
                path = Path(settings.upload_storage_dir) / f"{doc_id}.txt"
                path.write_text(text, encoding="utf-8")
                db.add(
                    Document(
                        id=doc_id,
                        group_id=group,
                        filename=f"{name}.txt",
                        content_type="text/plain",
                        file_size_bytes=path.stat().st_size,
                        sha256=uuid4().hex + uuid4().hex,
                        storage_path=str(path),
                        status="completed",
                        indexing_status="pending" if name == "pending" else "completed",
                    )
                )
                db.flush()
                db.add(
                    Chunk(
                        id=chunk_id,
                        document_id=doc_id,
                        chunk_index=0,
                        content=text,
                        section_title="Synthetic policy",
                    )
                )
                points.append(
                    PointStruct(
                        id=str(chunk_id),
                        vector=(
                            query_vector if name in ("private", "pending")
                            else lower_vector
                        ),
                        payload={
                            "chunk_id": str(chunk_id),
                            # Deliberately mislabel the foreign point as belonging
                            # to alpha. The authoritative point-ID filter must
                            # exclude it before top-k ranking.
                            "document_id": str(
                                doc_ids["alpha"] if name == "private" else doc_id
                            ),
                            # A legal point with a corrupt payload must still use
                            # PostgreSQL text, not this private marker.
                            "content": PRIVATE_MARKER,
                            "filename": "forged-private.txt",
                        },
                    )
                )
            db.commit()

        isolated_qdrant.upsert(
            collection_name=collection, points=points, wait=True
        )
        assert isolated_qdrant.count(collection_name=collection, exact=True).count == 5

        with SessionLocal() as db:
            actor = users[0]
            # Restrict candidates to one: a high-scoring inaccessible vector
            # must not crowd an authorized point out of the top-k.
            explicit = search_authorized_hybrid_chunks(
                db, actor, "alpha",
                document_id=doc_ids["alpha"], limit=1, candidate_limit=1,
                client=isolated_qdrant, embedding_service=embedding,
            )
            assert len(explicit.chunks) == 1
            chunk = explicit.chunks[0]
            assert chunk.chunk_id == chunk_ids["alpha"]
            assert chunk.document_id == doc_ids["alpha"]
            assert chunk.content == texts["alpha"]
            assert chunk.filename == "alpha.txt"

            # Keyword and vector candidate selection must both exclude
            # foreign and not-yet-published documents.
            result = search_authorized_hybrid_chunks(
                db, actor, PRIVATE_MARKER, limit=3, candidate_limit=5,
                client=isolated_qdrant, embedding_service=embedding,
            )
            assert set(result.scope.document_ids) == {
                doc_ids[name] for name in ("alpha", "beta", "gamma")
            }
            assert result.chunks
            assert all(
                item.document_id in result.scope.document_ids
                and PRIVATE_MARKER not in item.content
                and item.filename != "forged-private.txt"
                for item in result.chunks
            )
            with pytest.raises(DocumentAccessDeniedError):
                search_authorized_hybrid_chunks(
                    db, actor, "alpha",
                    document_ids=[doc_ids["alpha"], doc_ids["private"]],
                    client=isolated_qdrant, embedding_service=embedding,
                )

            # A committed grant revocation in another PostgreSQL session
            # invalidates the previously materialized capability.
            with SessionLocal() as revoker, revoker.begin():
                revoker.execute(
                    delete(GroupMembership).where(
                        GroupMembership.group_id == allowed,
                        GroupMembership.user_id == actor.user_id,
                    )
                )
            with pytest.raises(DocumentAccessDeniedError):
                result.scope.require_current(db)

            empty = resolve_retrieval_scope(db, actor)
            assert empty.document_ids == ()
            denied = search_authorized_hybrid_chunks(
                db, actor, "alpha",
                client=isolated_qdrant, embedding_service=embedding,
            )
            assert denied.chunks == ()
        assert isolated_qdrant.count(collection_name=collection, exact=True).count == 5
    finally:
        remove_upload_test_groups(groups)
        with SessionLocal() as db, db.begin():
            for actor in users:
                db.execute(delete(UserAccount).where(UserAccount.id == actor.user_id))
