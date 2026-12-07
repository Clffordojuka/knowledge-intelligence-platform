
import argparse

from sqlalchemy import select

from app.database.models import Chunk, Document
from app.database.session import SessionLocal
from app.embeddings.service import get_embedding_service
from app.evaluation.answer_quality_dataset import load_answer_quality_dataset
from app.evaluation.answer_quality_evaluator import (
    resolve_benchmark_documents,
)
from app.retrieval.bm25_search import search_bm25
from app.retrieval.pipeline import (
    RetrievalPipelineConfig,
    run_retrieval_pipeline,
)
from app.retrieval.semantic_search import search_similar_chunks
from app.vector_store.client import get_qdrant_client

TARGET_IDS = {"aq016", "aq017"}
PREFIX = "section_aware__"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Diagnose retrieval stages for aq016 and aq017 "
            "using the selected retrieval configuration."
        )
    )
    parser.add_argument(
        "--retrieval-limit",
        type=int,
        default=10,
        help=(
            "Number of fused retrieval results passed to context expansion. "
            "Defaults to 10. Candidate limit remains 20."
        ),
    )
    parser.add_argument(
        "--semantic-weight",
        type=float,
        default=1.0,
        help="Semantic retrieval fusion weight. Defaults to 1.0.",
    )
    parser.add_argument(
        "--bm25-weight",
        type=float,
        default=1.0,
        help="BM25 retrieval fusion weight. Defaults to 1.0.",
    )
    return parser.parse_args()


def normalize_text(value: str) -> str:
    return " ".join(value.casefold().split())


def phrase_matches(text: str, phrase: str) -> bool:
    return normalize_text(phrase) in normalize_text(text)


def expected_filename(filename: str) -> str:
    return f"{PREFIX}{filename}"


def print_expected_evidence(case) -> None:
    print("\nEXPECTED EVIDENCE")
    for item in case.evidence:
        print(f"  [{item.filename}] {item.phrase}")


def print_ranked_results(label: str, results) -> None:
    print(f"\n{label} ({len(results)} results)")

    for rank, item in enumerate(results, start=1):
        print(
            f"  {rank:02d}. score={item.score:.6f} "
            f"doc={str(item.document_id)[:8]} "
            f"chunk={item.chunk_index} "
            f"section={item.section_title!r}"
        )
        print(f"      {item.filename}")
        print(f"      {item.content[:300].replace(chr(10), ' ')}")


def print_fused_results(results, expected_evidence) -> None:
    print(f"\nFUSED RESULTS ({len(results)} results)")

    for rank, item in enumerate(results, start=1):
        print(
            f"  {rank:02d}. RRF={item.rrf_score:.6f} "
            f"semantic={item.semantic_score} "
            f"BM25={item.bm25_score} "
            f"chunk={item.chunk_index} "
            f"section={item.section_title!r}"
        )
        print(f"      {item.filename}")
        print(f"      {item.content[:350].replace(chr(10), ' ')}")

        for evidence in expected_evidence:
            if (
                item.filename == expected_filename(evidence.filename)
                and phrase_matches(item.content, evidence.phrase)
            ):
                print(
                    "      >>> MATCHES EXPECTED EVIDENCE: "
                    f"{evidence.filename} | {evidence.phrase}"
                )


def print_expanded_contexts(expanded_contexts, case, db) -> None:
    print("\nEXPANDED CONTEXTS")

    for rank, expanded in enumerate(expanded_contexts, start=1):
        retrieval = expanded.retrieval_result

        print(
            f"  {rank:02d}. seed_chunk={retrieval.chunk_index} "
            f"section={expanded.section_title!r} "
            f"chunk_ids={len(expanded.chunk_ids)} "
            f"chars={len(expanded.content)}"
        )
        print(f"      filename={retrieval.filename}")

        for chunk_id in expanded.chunk_ids:
            chunk = db.get(Chunk, chunk_id)

            if chunk is not None:
                print(
                    f"      chunk={chunk.chunk_index} "
                    f"section={chunk.section_title!r} "
                    f"chars={len(chunk.content)}"
                )

        for evidence in case.evidence:
            if (
                retrieval.filename == expected_filename(evidence.filename)
                and phrase_matches(expanded.content, evidence.phrase)
            ):
                print(
                    "      >>> EXPANSION MATCH: "
                    f"{evidence.filename} | {evidence.phrase}"
                )


def print_assembled_context(assembled, case) -> None:
    print("\nASSEMBLED CONTEXT SUMMARY")
    print(f"  unique chunks: {assembled.unique_chunk_count}")
    print(f"  included chunks: {assembled.included_chunk_count}")
    print(f"  total source characters: {assembled.total_source_characters}")
    print(
        "  included content characters: "
        f"{assembled.included_content_characters}"
    )
    print(
        "  separator and label characters: "
        f"{assembled.separator_and_label_characters}"
    )
    print(f"  duplicate chunks: {assembled.duplicate_chunk_count}")
    print(f"  removed overlap characters: {assembled.removed_overlap_characters}")
    print(f"  truncated: {assembled.truncated}")
    print(f"  max context characters: {assembled.max_context_chars}")

    print("\nASSEMBLED SOURCES")

    for source in assembled.sources:
        print(
            f"  filename={source.filename} "
            f"chunk_index={source.chunk_index} "
            f"section={source.section_title!r} "
            f"included_characters={source.included_characters} "
            f"removed_overlap_characters={source.removed_overlap_characters} "
            f"truncated={source.truncated} "
            f"retrieval_ranks={source.retrieval_ranks} "
            f"primary_retrieval_ranks={source.primary_retrieval_ranks}"
        )

        for evidence in case.evidence:
            if (
                source.filename == expected_filename(evidence.filename)
                and phrase_matches(source.evidence, evidence.phrase)
            ):
                print(
                    "      >>> FINAL CONTEXT MATCH: "
                    f"{evidence.filename} | {evidence.phrase}"
                )

        print(f"      evidence: {source.evidence[:500].replace(chr(10), ' ')}")


def print_stage_check(
    case,
    semantic,
    bm25,
    retrieved_chunks,
    expanded_contexts,
    assembled,
) -> None:
    print("\nEXPECTED EVIDENCE STAGE CHECK")

    for evidence in case.evidence:
        filename = expected_filename(evidence.filename)

        in_semantic = any(
            item.filename == filename
            and phrase_matches(item.content, evidence.phrase)
            for item in semantic
        )

        in_bm25 = any(
            item.filename == filename
            and phrase_matches(item.content, evidence.phrase)
            for item in bm25
        )

        in_fused = any(
            item.filename == filename
            and phrase_matches(item.content, evidence.phrase)
            for item in retrieved_chunks
        )

        in_expanded = any(
            expanded.retrieval_result.filename == filename
            and phrase_matches(expanded.content, evidence.phrase)
            for expanded in expanded_contexts
        )

        in_final = any(
            source.filename == filename
            and phrase_matches(source.evidence, evidence.phrase)
            for source in assembled.sources
        )

        print(f"\n  {evidence.filename} | {evidence.phrase}")
        print(
            f"      semantic={in_semantic} "
            f"BM25={in_bm25} "
            f"fused={in_fused} "
            f"expanded={in_expanded} "
            f"final={in_final}"
        )

        if in_expanded and not in_final:
            diagnosis = (
                "Evidence survived expansion but not final assembly."
            )
        elif in_fused and not in_expanded:
            diagnosis = (
                "Evidence survived fusion but not matching expansion."
            )
        elif not in_fused:
            diagnosis = "Evidence was absent from fused retrieval."
        elif in_final:
            diagnosis = "Evidence survived through final context assembly."
        else:
            diagnosis = "Evidence was lost before final assembly."

        print(f"      DIAGNOSIS: {diagnosis}")


def diagnose_case(
    case,
    db,
    embedder,
    qdrant,
    document_by_filename,
    all_document_ids,
    config: RetrievalPipelineConfig,
) -> None:
    print("\n" + "=" * 110)
    print(f"CASE {case.id}")
    print("=" * 110)
    print(f"QUESTION: {case.question}")

    print_expected_evidence(case)

    expected_filenames = {
        expected_filename(name) for name in case.expected_sources
    }

    missing_documents = expected_filenames - set(document_by_filename)

    if missing_documents:
        raise RuntimeError(
            f"Missing expected documents: {sorted(missing_documents)}"
        )

    print("\nDOCUMENT SCOPE — SAME FIVE DOCUMENTS AS LIVE EVALUATOR")

    for name, document_id in all_document_ids.items():
        actual_name = expected_filename(name)
        doc = document_by_filename[actual_name]

        chunk_count = db.scalar(
            select(Chunk.id)
            .where(Chunk.document_id == doc.id)
            .limit(1)
        )

        print(
            f"  {actual_name} | id={document_id} | "
            f"has_chunks={chunk_count is not None}"
        )

    document_ids = list(all_document_ids.values())

    semantic = search_similar_chunks(
        query=case.question,
        limit=20,
        document_ids=document_ids,
        client=qdrant,
        embedding_service=embedder,
    )

    bm25 = search_bm25(
        db=db,
        query=case.question,
        limit=20,
        document_ids=document_ids,
    )

    print_ranked_results("SEMANTIC TOP 20", semantic)
    print_ranked_results("BM25 TOP 20", bm25)

    print("\nPIPELINE CONFIGURATION")
    print(config)

    result = run_retrieval_pipeline(
        db=db,
        query=case.question,
        config=config,
        document_ids=document_ids,
        client=qdrant,
        embedding_service=embedder,
    )

    print_fused_results(result.retrieved_chunks, case.evidence)

    print_expanded_contexts(
        result.expanded_contexts,
        case,
        db,
    )

    assembled = result.assembled_context
    print_assembled_context(assembled, case)

    print_stage_check(
        case=case,
        semantic=semantic,
        bm25=bm25,
        retrieved_chunks=result.retrieved_chunks,
        expanded_contexts=result.expanded_contexts,
        assembled=assembled,
    )

    timings = result.timings

    print("\nTIMINGS")
    print(
        f"  retrieval={timings.retrieval_ms:.2f}ms "
        f"expansion={timings.expansion_ms:.2f}ms "
        f"assembly={timings.assembly_ms:.2f}ms "
        f"total={timings.total_ms:.2f}ms"
    )


def main() -> None:
    args = parse_args()

    try:
        config = RetrievalPipelineConfig(
            retrieval_limit=args.retrieval_limit,
            semantic_weight=args.semantic_weight,
            bm25_weight=args.bm25_weight,
        )
    except ValueError as exc:
        raise SystemExit(f"Invalid retrieval configuration: {exc}") from exc

    dataset = load_answer_quality_dataset()
    cases = [case for case in dataset.cases if case.id in TARGET_IDS]

    if len(cases) != len(TARGET_IDS):
        raise RuntimeError(
            f"Could not resolve both requested cases: {sorted(TARGET_IDS)}"
        )

    # Match the live evaluator: resolve and search all five corpus documents.
    all_document_ids = resolve_benchmark_documents(
        dataset,
        chunking_strategy="section_aware",
    )

    db = SessionLocal()

    try:
        document_by_filename = {}

        for filename, document_id in all_document_ids.items():
            actual_filename = expected_filename(filename)
            document = db.get(Document, document_id)

            if document is None or document.filename != actual_filename:
                raise RuntimeError(
                    f"Unable to resolve expected indexed document: "
                    f"{actual_filename}"
                )

            document_by_filename[actual_filename] = document

        embedder = get_embedding_service()
        qdrant = get_qdrant_client()

        print("\n" + "=" * 110)
        print("RETRIEVAL DIAGNOSTIC")
        print("=" * 110)
        print("Chunking strategy: section_aware")
        print(f"Retrieval limit: {args.retrieval_limit}")
        print(f"Semantic weight: {args.semantic_weight}")
        print(f"BM25 weight: {args.bm25_weight}")
        print(f"Retrieval configuration: {config}")

        for case in cases:
            diagnose_case(
                case=case,
                db=db,
                embedder=embedder,
                qdrant=qdrant,
                document_by_filename=document_by_filename,
                all_document_ids=all_document_ids,
                config=config,
            )

    finally:
        db.close()


if __name__ == "__main__":
    main()
