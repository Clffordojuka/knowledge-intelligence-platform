
from sqlalchemy import select

from app.database.models import Chunk, Document
from app.database.session import SessionLocal
from app.embeddings.service import get_embedding_service
from app.evaluation.answer_quality_dataset import load_answer_quality_dataset
from app.evaluation.answer_quality_evaluator import (
    resolve_benchmark_documents,
)
from app.retrieval.context_selection import (
    _query_features,
    _score_context,
    select_expanded_contexts,
)
from app.retrieval.pipeline import (
    RetrievalPipelineConfig,
    run_retrieval_pipeline,
)
from app.vector_store.client import get_qdrant_client

TARGET_IDS = {"aq016", "aq017"}
PREFIX = "section_aware__"
MAX_SELECTION_CHARS = 8000


def normalize_text(value: str) -> str:
    return " ".join(value.casefold().split())


def phrase_matches(text: str, phrase: str) -> bool:
    return normalize_text(phrase) in normalize_text(text)


def expected_filename(filename: str) -> str:
    return f"{PREFIX}{filename}"


def contains_evidence(contexts, filename: str, phrase: str) -> bool:
    return any(
        context.retrieval_result.filename == filename
        and phrase_matches(context.content, phrase)
        for context in contexts
    )


def print_evidence_stage_check(
    case,
    retrieved_chunks,
    expanded_contexts,
    selected_contexts,
    assembled,
) -> None:
    print("\nEXPECTED EVIDENCE — STAGE CHECK")

    for evidence in case.evidence:
        filename = expected_filename(evidence.filename)

        in_retrieval = any(
            item.filename == filename
            and phrase_matches(item.content, evidence.phrase)
            for item in retrieved_chunks
        )

        in_expansion = contains_evidence(
            expanded_contexts, filename, evidence.phrase
        )

        in_selection = contains_evidence(
            selected_contexts, filename, evidence.phrase
        )

        in_assembly = any(
            source.filename == filename
            and phrase_matches(source.evidence, evidence.phrase)
            for source in assembled.sources
        )

        print(f"\n  {evidence.filename} | {evidence.phrase}")
        print(
            f"    retrieved={in_retrieval} "
            f"expanded={in_expansion} "
            f"selected={in_selection} "
            f"assembled={in_assembly}"
        )

        if not in_retrieval:
            diagnosis = "Evidence absent from fused retrieval."
        elif not in_expansion:
            diagnosis = "Evidence lost during context expansion."
        elif not in_selection:
            diagnosis = "Evidence retrieved and expanded, but rejected by selector."
        elif not in_assembly:
            diagnosis = "Evidence selected, but lost during context assembly."
        else:
            diagnosis = "Evidence survived every stage."

        print(f"    DIAGNOSIS: {diagnosis}")


def print_expanded_context_scores(query, contexts) -> tuple:
    query_terms, query_phrases = _query_features(query)

    selected = select_expanded_contexts(
        query,
        contexts,
        max_context_chars=MAX_SELECTION_CHARS,
    )
    selected_ids = {id(context) for context in selected}

    scored = [
        (
            _score_context(context, query_terms, query_phrases),
            index,
            context,
        )
        for index, context in enumerate(contexts)
    ]

    ranked = sorted(scored, key=lambda item: (-item[0], item[1]))

    print("\nPRE-SELECTION CONTEXT SCORES")
    print(f"  expanded contexts: {len(contexts)}")
    print(f"  selected contexts: {len(selected)}")
    print(f"  selection character budget: {MAX_SELECTION_CHARS}")

    for rank, (score, original_index, context) in enumerate(ranked, start=1):
        retrieval = context.retrieval_result
        is_selected = id(context) in selected_ids

        print(
            f"\n  score_rank={rank:02d} "
            f"original_rank={original_index + 1:02d} "
            f"score={score:.4f} "
            f"selected={is_selected}"
        )
        print(
            f"    filename={retrieval.filename} "
            f"chunk={retrieval.chunk_index} "
            f"section={context.section_title!r}"
        )
        print(
            f"    chars={len(context.content)} "
            f"chunk_ids={len(context.chunk_ids)}"
        )
        print(
            "    content="
            f"{context.content[:650].replace(chr(10), ' ')}"
        )

    return selected


def print_assembled_sources(assembled) -> None:
    print("\nSELECTED PIPELINE — ASSEMBLED CONTEXT")
    print(f"  unique chunks: {assembled.unique_chunk_count}")
    print(f"  included chunks: {assembled.included_chunk_count}")
    print(f"  included content characters: {assembled.included_content_characters}")
    print(f"  total source characters: {assembled.total_source_characters}")
    print(f"  truncated: {assembled.truncated}")

    print("\nASSEMBLED SOURCES")

    for source in assembled.sources:
        print(
            f"\n  filename={source.filename} "
            f"chunk={source.chunk_index} "
            f"section={source.section_title!r}"
        )
        print(
            f"    included_characters={source.included_characters} "
            f"truncated={source.truncated} "
            f"retrieval_ranks={source.retrieval_ranks}"
        )
        print(
            "    evidence="
            f"{source.evidence[:650].replace(chr(10), ' ')}"
        )


def diagnose_case(
    case,
    db,
    embedder,
    qdrant,
    document_ids,
) -> None:
    print("\n" + "=" * 110)
    print(f"CASE {case.id}")
    print("=" * 110)
    print(f"QUESTION: {case.question}")

    print("\nEXPECTED EVIDENCE")
    for evidence in case.evidence:
        print(f"  [{evidence.filename}] {evidence.phrase}")

    base_config = RetrievalPipelineConfig(
        retrieval_limit=15,
        candidate_limit=40,
        rerank=False,
        context_selection_enabled=False,
    )

    selection_config = RetrievalPipelineConfig(
        retrieval_limit=15,
        candidate_limit=40,
        rerank=False,
        context_selection_enabled=True,
        selection_max_context_chars=MAX_SELECTION_CHARS,
    )

    print("\nEXPERIMENT CONFIGURATION")
    print(selection_config)

    # First run: retrieve and expand without selection.
    baseline = run_retrieval_pipeline(
        db=db,
        query=case.question,
        config=base_config,
        document_ids=document_ids,
        client=qdrant,
        embedding_service=embedder,
    )

    print("\nFUSED RETRIEVAL")
    for rank, item in enumerate(baseline.retrieved_chunks, start=1):
        print(
            f"  {rank:02d}. RRF={item.rrf_score:.6f} "
            f"filename={item.filename} "
            f"chunk={item.chunk_index} "
            f"section={item.section_title!r}"
        )

    # Score every expanded context and identify selector decisions.
    selected_contexts = print_expanded_context_scores(
        case.question,
        baseline.expanded_contexts,
    )

    # Second run: reproduce the actual enabled pipeline and assembly.
    selected_result = run_retrieval_pipeline(
        db=db,
        query=case.question,
        config=selection_config,
        document_ids=document_ids,
        client=qdrant,
        embedding_service=embedder,
    )

    print_assembled_sources(selected_result.assembled_context)

    print_evidence_stage_check(
        case=case,
        retrieved_chunks=baseline.retrieved_chunks,
        expanded_contexts=baseline.expanded_contexts,
        selected_contexts=selected_contexts,
        assembled=selected_result.assembled_context,
    )

    print("\nTIMINGS")
    print(
        f"  baseline total={baseline.timings.total_ms:.2f}ms "
        f"selected total={selected_result.timings.total_ms:.2f}ms "
        f"selection={selected_result.timings.selection_ms:.2f}ms"
    )


def main() -> None:
    dataset = load_answer_quality_dataset()
    cases = [case for case in dataset.cases if case.id in TARGET_IDS]

    if len(cases) != len(TARGET_IDS):
        raise RuntimeError(
            f"Could not resolve both requested cases: {sorted(TARGET_IDS)}"
        )

    all_document_ids = resolve_benchmark_documents(
        dataset,
        chunking_strategy="section_aware",
    )

    db = SessionLocal()

    try:
        for filename, document_id in all_document_ids.items():
            document = db.get(Document,document_id)
            if document is None:
                raise RuntimeError(
                    f"Unable to resolve indexed document: {filename}"
                )

            has_chunks = db.scalar(
                select(Chunk.id)
                .where(Chunk.document_id == document.id)
                .limit(1)
            )
            print(
                f"DOCUMENT: {document.filename} "
                f"id={document_id} has_chunks={has_chunks is not None}"
            )

        embedder = get_embedding_service()
        qdrant = get_qdrant_client()
        document_ids = list(all_document_ids.values())

        for case in cases:
            diagnose_case(
                case=case,
                db=db,
                embedder=embedder,
                qdrant=qdrant,
                document_ids=document_ids,
            )
    finally:
        db.close()


if __name__ == "__main__":
    main()