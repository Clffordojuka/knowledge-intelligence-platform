"""Live PostgreSQL/Qdrant scope through generation; synthetic provider only."""

import asyncio
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from qdrant_client.models import PointStruct
from sqlalchemy import delete

from app.core.config import settings
from app.database.models import Chunk, Document, GroupMembership, UserAccount
from app.database.session import SessionLocal
from app.generation.authorized_rag_service import AuthorizedRAGService
from app.generation.schemas import GenerationOutput
from app.generation.service import GenerationService
from app.retrieval.authorized_pipeline import run_authorized_retrieval_pipeline
from app.retrieval.pipeline import RetrievalPipelineConfig
from app.security.document_access import DocumentAccessDeniedError

ALPHA = "Synthetic alpha approval code AMBER-741."
BETA = "Synthetic beta approval code BLUE-592."
FOREIGN = "PRIVATE-SYNTHETIC-APPROVAL-999"


class SyntheticProvider:
    def __init__(self):
        self.requests = []
        self.revoke = None

    async def generate(self, request):
        self.requests.append(request.model_copy(deep=True))
        if self.revoke is not None:
            self.revoke()
        for item in request.evidence:
            if ALPHA in item.text:
                return GenerationOutput(answer=ALPHA, citation_ids=(item.citation_id,))
        return GenerationOutput(answer="No evidence", insufficient_evidence=True)


def test_real_authorized_generation_and_revoke_before_release(
    isolated_qdrant, remove_upload_test_groups, upload_identity_factory
):
    groups = []
    actors = []
    docs = {}
    chunks = {}
    points = []
    vector = [0.0] * settings.embedding_dimension
    vector[0] = 1.0
    embedder = SimpleNamespace(embed_query=lambda _: vector)

    try:
        with SessionLocal() as db:
            for _ in range(2):
                group, actor = upload_identity_factory(db)
                groups.append(group)
                actors.append(actor)

            for name, text, group in (
                ("alpha", ALPHA, groups[0]),
                ("beta", BETA, groups[0]),
                ("foreign", FOREIGN, groups[1]),
            ):
                doc_id, chunk_id = uuid4(), uuid4()
                docs[name], chunks[name] = doc_id, chunk_id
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
                        indexing_status="completed",
                    )
                )
                db.flush()
                db.add(
                    Chunk(
                        id=chunk_id, document_id=doc_id, chunk_index=0,
                        content=text, section_title="Synthetic approvals",
                    )
                )
                points.append(
                    PointStruct(
                        id=str(chunk_id),
                        vector=vector,
                        payload={
                            "chunk_id": str(chunk_id),
                            "document_id": str(doc_id),
                            "content": FOREIGN,
                        },
                    )
                )
            db.commit()

        isolated_qdrant.upsert(
            collection_name=settings.qdrant_collection_name,
            points=points,
            wait=True,
        )
        provider = SyntheticProvider()

        def synthetic_gate(_db, principal, request, sources):
            assert principal == actors[0]
            assert all(
                item.document_id in (docs["alpha"], docs["beta"])
                for item in sources
            )
            assert FOREIGN not in repr(request)
            return True

        runner = partial(
            run_authorized_retrieval_pipeline,
            client=isolated_qdrant,
            embedding_service=embedder,
        )
        config = RetrievalPipelineConfig(retrieval_limit=2, candidate_limit=2)
        with SessionLocal() as db:
            service = AuthorizedRAGService(
                db, GenerationService(provider),
                transfer_gate=synthetic_gate,
                retrieval_runner=runner,
                pipeline_config=config,
            )

            def run(**scope):
                return asyncio.run(service.answer(actors[0], "alpha", **scope))

            for scope in (
                {},
                {"document_id": docs["alpha"]},
                {"document_ids": [docs["alpha"], docs["beta"]]},
            ):
                result = run(**scope)
                assert result.status == "answered"
                assert result.answer == ALPHA
                assert result.citations[0].document_id == docs["alpha"]
                assert result.citations[0].chunk_ids == (chunks["alpha"],)
                assert result.citations[0].evidence == ALPHA
                request = provider.requests[-1]
                assert FOREIGN not in repr(request)
                texts = {item.text for item in request.evidence}
                assert texts == (
                    {ALPHA} if "document_id" in scope else {ALPHA, BETA}
                )

            with pytest.raises(DocumentAccessDeniedError):
                run(document_ids=[docs["alpha"], docs["foreign"]])
            assert len(provider.requests) == 3

            def revoke():
                with SessionLocal() as revoker, revoker.begin():
                    revoker.execute(
                        delete(GroupMembership).where(
                            GroupMembership.group_id == groups[0],
                            GroupMembership.user_id == actors[0].user_id,
                        )
                    )

            provider.revoke = revoke
            with pytest.raises(DocumentAccessDeniedError):
                run(document_id=docs["alpha"])
            assert len(provider.requests) == 4

            # A fresh request after revocation has an empty authorized scope.
            result = run()
            assert result.status == "insufficient_evidence"
            assert result.citations == ()
            assert len(provider.requests) == 4
    finally:
        remove_upload_test_groups(groups)
        with SessionLocal() as db, db.begin():
            for actor in actors:
                db.execute(delete(UserAccount).where(UserAccount.id == actor.user_id))
