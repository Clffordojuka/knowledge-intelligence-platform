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
from app.retrieval.authorized_pipeline import run_authorized_retrieval_pipeline
from app.retrieval.authorized_search import search_authorized_hybrid_chunks
from app.retrieval.pipeline import RetrievalPipelineConfig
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


def test_real_authorized_context_and_revocation_during_selection(
    isolated_qdrant, remove_upload_test_groups, upload_identity_factory, monkeypatch
):
    """Exercise real PostgreSQL reads and Qdrant ranking through final assembly."""
    groups = []
    users = []
    vector = [0.0] * settings.embedding_dimension
    vector[0] = 1.0
    weaker = [0.0] * settings.embedding_dimension
    weaker[0] = -1.0
    embedding = SimpleNamespace(embed_query=lambda _: vector)
    collection = settings.qdrant_collection_name
    try:
        points = []
        with SessionLocal() as db:
            for _ in range(2):
                group, actor = upload_identity_factory(db)
                groups.append(group)
                users.append(actor)

            allowed_id = uuid4()
            foreign_id = uuid4()
            before_id, anchor_id, next_id, foreign_chunk_id = (
                uuid4() for _ in range(4)
            )

            def seed(doc_id, group_id, filename, chunks):
                path = Path(settings.upload_storage_dir) / f"{doc_id}.txt"
                path.write_text("Synthetic acceptance document.", encoding="utf-8")
                db.add(
                    Document(
                        id=doc_id,
                        group_id=group_id,
                        filename=filename,
                        content_type="text/plain",
                        file_size_bytes=path.stat().st_size,
                        sha256=uuid4().hex + uuid4().hex,
                        storage_path=str(path),
                        status="completed",
                        indexing_status="completed",
                    )
                )
                db.flush()
                for index, (chunk_id, content, section, indexed_vector) in enumerate(
                    chunks
                ):
                    db.add(
                        Chunk(
                            id=chunk_id, document_id=doc_id, chunk_index=index,
                            content=content, section_title=section,
                        )
                    )
                    points.append(
                        PointStruct(
                            id=str(chunk_id), vector=indexed_vector,
                            payload={
                                "chunk_id": str(chunk_id),
                                "document_id": str(doc_id),
                                "content": PRIVATE_MARKER,
                            },
                        )
                    )

            seed(
                allowed_id, groups[0], "allowed.txt",
                [
                    (before_id, "Allowed supporting passage.", "A", weaker),
                    (anchor_id, "Unique alpha evidence.", "A", vector),
                    (next_id, "Separate section marker.", "B", weaker),
                ],
            )
            seed(
                foreign_id, groups[1], "foreign.txt",
                [(foreign_chunk_id, PRIVATE_MARKER, "A", vector)],
            )
            db.commit()

        isolated_qdrant.upsert(collection_name=collection, points=points, wait=True)
        config = RetrievalPipelineConfig(
            retrieval_limit=1, candidate_limit=1, context_selection_enabled=True
        )

        with SessionLocal() as db:
            actor = users[0]

            def run():
                return run_authorized_retrieval_pipeline(
                    db, actor, "alpha",
                    document_id=allowed_id, config=config,
                    client=isolated_qdrant, embedding_service=embedding,
                )

            result = run()
            assert result.retrieved_chunks[0].chunk_id == anchor_id
            assert result.expanded_contexts[0].chunk_ids == (before_id, anchor_id)
            assert tuple(
                item.chunk_id for item in result.assembled_context.sources
            ) == (before_id, anchor_id)
            assert "Allowed supporting passage." in result.assembled_context.content
            assert PRIVATE_MARKER not in result.assembled_context.content
            assert "Separate section marker." not in result.assembled_context.content
            result.require_current(db)

            def revoke(_query, contexts, **_kwargs):
                with SessionLocal() as revoker, revoker.begin():
                    revoker.execute(
                        delete(GroupMembership).where(
                            GroupMembership.group_id == groups[0],
                            GroupMembership.user_id == actor.user_id,
                        )
                    )
                return contexts

            monkeypatch.setattr(
                "app.retrieval.authorized_pipeline.select_expanded_contexts", revoke
            )
            with pytest.raises(DocumentAccessDeniedError):
                run()
            with pytest.raises(DocumentAccessDeniedError):
                result.require_current(db)
    finally:
        remove_upload_test_groups(groups)
        with SessionLocal() as db, db.begin():
            for actor in users:
                db.execute(delete(UserAccount).where(UserAccount.id == actor.user_id))
