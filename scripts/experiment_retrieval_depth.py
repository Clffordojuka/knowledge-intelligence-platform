
from app.database.session import SessionLocal
from app.embeddings.service import get_embedding_service
from app.evaluation.answer_quality_dataset import load_answer_quality_dataset
from app.evaluation.answer_quality_evaluator import resolve_benchmark_documents
from app.retrieval.pipeline import (
    RetrievalPipelineConfig,
    run_retrieval_pipeline,
)
from app.vector_store.client import get_qdrant_client

TARGET_IDS = {"aq016", "aq017"}
PREFIX = "section_aware__"

EXPERIMENTS = (
    ("A_baseline", 20, 10),
    ("B_deeper_fusion", 20, 15),
    ("C_wider_candidates", 40, 15),
)


def normalize_text(value: str) -> str:
    return " ".join(value.casefold().split())


def contains_phrase(text: str, phrase: str) -> bool:
    return normalize_text(phrase) in normalize_text(text)


def main() -> None:
    dataset = load_answer_quality_dataset()
    cases = [case for case in dataset.cases if case.id in TARGET_IDS]

    if len(cases) != len(TARGET_IDS):
        raise RuntimeError("Could not resolve both target evaluation cases.")

    document_ids = list(
        resolve_benchmark_documents(
            dataset,
            chunking_strategy="section_aware",
        ).values()
    )

    db = SessionLocal()

    try:
        embedder = get_embedding_service()
        qdrant = get_qdrant_client()

        print("=" * 100)
        print("RETRIEVAL DEPTH EXPERIMENT")
        print("=" * 100)
        print("Document scope: all five section-aware benchmark documents")
        print("Reranking: disabled")
        print("Context expansion: enabled")
        print("Production configuration: unchanged")

        for case in cases:
            print("\n" + "=" * 100)
            print(f"CASE {case.id}: {case.question}")
            print("=" * 100)

            for name, candidate_limit, retrieval_limit in EXPERIMENTS:
                config = RetrievalPipelineConfig(
                    candidate_limit=candidate_limit,
                    retrieval_limit=retrieval_limit,
                    rerank=False,
                )

                result = run_retrieval_pipeline(
                    db=db,
                    query=case.question,
                    config=config,
                    document_ids=document_ids,
                    client=qdrant,
                    embedding_service=embedder,
                )

                assembled = result.assembled_context

                print("\n" + "-" * 90)
                print(
                    f"{name}: candidate_limit={candidate_limit}, "
                    f"retrieval_limit={retrieval_limit}"
                )
                print(
                    f"Retrieved={len(result.retrieved_chunks)} "
                    f"Included={assembled.included_chunk_count} "
                    f"Characters={assembled.included_content_characters} "
                    f"Truncated={assembled.truncated}"
                )
                print(
                    f"Retrieval={result.timings.retrieval_ms:.2f}ms "
                    f"Expansion={result.timings.expansion_ms:.2f}ms "
                    f"Assembly={result.timings.assembly_ms:.2f}ms "
                    f"Total={result.timings.total_ms:.2f}ms"
                )

                print("\nExpected evidence:")

                for evidence in case.evidence:
                    expected_filename = f"{PREFIX}{evidence.filename}"

                    fused_ranks = [
                        rank
                        for rank, item in enumerate(
                            result.retrieved_chunks,
                            start=1,
                        )
                        if (
                            item.filename == expected_filename
                            and contains_phrase(item.content, evidence.phrase)
                        )
                    ]

                    final_matches = [
                        source
                        for source in assembled.sources
                        if (
                            source.filename == expected_filename
                            and contains_phrase(source.evidence, evidence.phrase)
                        )
                    ]

                    fused_status = (
                        f"rank {fused_ranks[0]}"
                        if fused_ranks
                        else "MISSING"
                    )

                    final_status = "PRESENT" if final_matches else "MISSING"

                    print(f"  {evidence.filename}: {evidence.phrase}")
                    print(
                        f"    fused={fused_status} | "
                        f"final_context={final_status}"
                    )

                print("\nFused ranking:")

                for rank, item in enumerate(
                    result.retrieved_chunks,
                    start=1,
                ):
                    print(
                        f"  {rank:02d}. "
                        f"RRF={item.rrf_score:.6f} "
                        f"{item.filename} "
                        f"section={item.section_title!r}"
                    )

    finally:
        db.close()


if __name__ == "__main__":
    main()