# Knowledge Intelligence Platform (KIP)

**Evidence before answers.**

A modular, evaluation-driven Retrieval-Augmented Generation (RAG) platform for searching organizational documents and answering natural-language questions with traceable source citations.

> **Project status - December 26, 2026:** KIP has completed the core Retrieval-Augmented Generation (RAG) backend and four integrated frontend workspaces for its current MVP scope. These include document ingestion and indexing recovery, hybrid retrieval, bounded evidence context assembly, OpenAI-backed grounded generation, citation inspection, historical evaluation analytics and live dependency health monitoring.
>
> The latest backend regression baseline records 1,074 passing tests and one skipped test. The frontend has passed 346 automated tests, ESLint, TypeScript and a local production build. The Settings workspace is the next milestone.
>
> Latest engineering checkpoint: `3e0698a` (Milestone 3.21.6); preserved answer-quality baseline: `4cbfd64` (December 18, 2026). KIP is a development-stage AI engineering portfolio project, not a production-certified or multi-tenant service.

## Table of contents

- [Overview and design goals](#overview-and-design-goals)
- [Engineering highlights](#engineering-highlights)
- [System architecture](#system-architecture)
- [Technology stack](#technology-stack)
- [Document ingestion and storage](#document-ingestion-and-storage)
- [Retrieval and context management](#retrieval-and-context-management)
- [Grounded generation and citations](#grounded-generation-and-citations)
- [Evaluation framework](#evaluation-framework)
- [Benchmark results](#benchmark-results)
- [Reliability and observability](#reliability-and-observability)
- [Performance engineering](#performance-engineering)
- [API reference](#api-reference)
- [Frontend workspace](#frontend-workspace)
- [Repository structure](#repository-structure)
- [Getting started](#getting-started)
- [Configuration](#configuration)
- [Testing and validation](#testing-and-validation)
- [Security and current limitations](#security-and-current-limitations)
- [Engineering roadmap](#engineering-roadmap)
- [Development workflow](#development-workflow)

## Overview and design goals

Organizations often store important knowledge in PDFs, policies, standard operating procedures, compliance documents and internal manuals. Conventional keyword search can miss relevant passages when users phrase questions differently from the documents; unsupported LLM answers introduce a different risk.

KIP addresses these problems by ingesting documents, indexing searchable passages, combining semantic and lexical retrieval, constructing a bounded evidence context, and returning generated answers with application-validated source references. An insufficient-evidence response is preferred when the available material cannot support an answer.

The initial product hypothesis is an internal knowledge assistant for document-heavy organizations, including financial institutions. Example workflows include finding credit-policy requirements, locating loan-operations procedures, and inspecting compliance or risk-management guidance. KIP supports human decision-making; it is not an autonomous compliance authority or a substitute for professional judgment.

The design is guided by the following principles:

1. **Evidence first:** preserve traceability from an answer to documents, sections, pages and chunks.
2. **Separate retrieval from generation:** measure retrieval independently of model writing quality.
3. **Complementary search:** combine semantic similarity with lexical matching rather than relying on one retrieval signal.
4. **Bounded context:** remove redundant overlap and enforce a context budget.
5. **Replaceable providers:** keep retrieval, prompting, citation validation and provider integration behind distinct contracts.
6. **Evaluation-driven decisions:** preserve benchmark artifacts, test failure modes and compare configurations before changing defaults.
7. **Operational visibility:** instrument latency, failure stages, dependency health, token usage and estimated cost without exposing sensitive request content in routine logs.
8. **Incremental delivery:** keep the MVP modular while explicitly tracking deferred security, persistence, concurrency and deployment requirements.

## Engineering highlights

| Area | Implemented capability |
|---|---|
| Document processing | PDF/TXT ingestion, size and type validation, SHA-256 deduplication, source storage, extraction and provenance |
| Chunking | Character-based and section-aware strategies; section-aware ingestion through the upload API |
| Search | Local Sentence Transformer embeddings, Qdrant semantic retrieval, PostgreSQL-backed BM25 and weighted Reciprocal Rank Fusion |
| Context | Optional reranking, neighboring-chunk expansion, experimental context selection and deduplicated context assembly |
| Generation | OpenAI Responses API integration behind a provider-independent service, structured outputs, configurable timeouts and retries |
| Grounding | Evidence construction, citation registry, citation-ID validation and explicit abstention |
| Evaluation | Retrieval benchmarks, chunking-invariant analysis, 30-case deterministic answer-quality evaluation, opt-in semantic judging and a validated historical-report API |
| Observability | Stage latency, model token usage, optional cost estimates, structured JSON events and request correlation |
| Reliability | Independent processing/indexing states, indexing retry, safe API errors, application lifecycle and dependency readiness |
| Frontend | Responsive Next.js workspace, typed API integration, knowledge-source management, grounded question answering, historical evaluation analytics and live system health |

### Validation snapshot

| Evidence | Result |
|---|---|
| Latest backend regression baseline (Dec 24) | 1,074 passed, 1 skipped |
| Backend Ruff validation | Passed |
| Frontend regression suite (Dec 26) | 346/346 |
| Frontend ESLint and TypeScript | Passed |
| Frontend production build | Passed; 9/9 static pages generated |
| Production application routes | 6/6 HTTP 200 |
| Knowledge Sources upload acceptance | 9/9 manual checks |
| Indexing failure, recovery and idempotency | Passed |
| AI Assistant checkpoint (Dec 23) | 166 frontend tests passed |
| Evaluation Analytics regression tests | 136/136 |
| Registered evaluation reports | 9 |
| Production analytics gateway acceptance | 11 requests validated |
| System Health regression tests | 44/44 |
| Health degradation, timeout and recovery | Passed |
| Production health gateway acceptance | Both endpoints validated |
| Desktop, tablet and mobile presentation | Verified |
| December 18 answer-quality benchmark | 30 cases; 25 behavior-assessable |

Earlier checkpoints remain distinct: 900 backend tests passed on December 20, and 67 frontend tests passed after the Knowledge Sources milestone on December 22.

These results describe local development and production-build acceptance. They do not constitute production certification, security auditing, load testing or measured code coverage.

## System architecture

### High-level architecture

```mermaid
flowchart TB
    UI["Next.js workspace<br/>Documents, Assistant, Analytics, System Health"]
    API["FastAPI application<br/>Request correlation and error handling"]
    UI -->|"Same-origin typed API gateway"| API
    API --> DOC["Document ingestion API"]
    API --> QA["Question answering API"]
    API --> HEALTH["Liveness and dependency readiness"]
    API --> REPORTS["Read-only evaluation report API"]
    REPORTS --> ARTIFACTS[("Historical evaluation artifacts")]
    DOC --> EX["Validation, storage, extraction,<br/>cleaning and chunking"]
    EX --> PG[("PostgreSQL")]
    EX --> EMB["Sentence Transformer embeddings"]
    EMB --> QD[("Qdrant")]
    EX --> FS[("Local source files")]
    QA --> RET["Hybrid retrieval"]
    RET <--> PG
    RET <--> QD
    RET --> CTX["Expansion, optional selection,<br/>deduplicated context assembly"]
    CTX --> GEN["Generation service and<br/>evidence/citation registry"]
    GEN <--> LLM["OpenAI provider"]
    GEN --> CV["Output and citation validation"]
    CV --> RESP["Structured answer or abstention"]
    RESP --> API
    HEALTH --> PG
    HEALTH --> QD
    API -. "Operational events" .-> OBS["JSON logs, latency,<br/>token usage and estimated cost"]
    QA -. "Benchmark requests" .-> EVAL["Retrieval and answer-quality evaluation"]
```

The frontend communicates with FastAPI through explicit typed same-origin gateway routes. Knowledge Sources and the AI Assistant consume live application data. Evaluation Analytics reads validated historical reports, while System Health independently observes API liveness and storage readiness. Live question answering requires indexed evidence and valid generation-provider configuration.

Observability spans the application and request lifecycle. Evaluation is a separate engineering workflow, not an additional LLM judge call on every user question.

### Storage responsibilities

- **PostgreSQL:** canonical document metadata, processing/indexing status, chunk text and provenance.
- **Qdrant:** embedding vectors and searchable payload metadata for semantic retrieval.
- **Local filesystem:** uploaded source files in the development environment.
- **BM25:** lexical corpus assembled at query time from eligible PostgreSQL chunks.
- **Evaluation artifacts:** version-controlled benchmark datasets, synthetic source documents and selected JSON reports under `data/evaluation/`.

PostgreSQL records and Qdrant points share stable document and chunk identifiers. This supports provenance resolution and repeatable indexing, but the stores do not participate in a single distributed transaction. Consistency and recovery across stores remain operational concerns.

## Technology stack

| Layer | Technology |
|---|---|
| Backend language | Python 3.11 |
| API | FastAPI, Uvicorn, Pydantic / Pydantic Settings |
| Relational data | PostgreSQL 16, SQLAlchemy 2, psycopg 3, Alembic |
| Vector data | Qdrant and qdrant-client |
| Embeddings | Sentence Transformers; `BAAI/bge-small-en-v1.5` (384 dimensions) |
| Lexical retrieval | `rank-bm25` |
| Fusion | Weighted Reciprocal Rank Fusion (RRF) |
| Optional reranker | `cross-encoder/ms-marco-MiniLM-L-6-v2` |
| Generation and semantic judge | OpenAI SDK and Responses API |
| File extraction | pypdf, Python UTF-8 text handling |
| Backend testing and linting | pytest, HTTPX, Ruff |
| Local infrastructure | Docker Compose |
| Frontend framework | Next.js 16.5.3 (App Router), React 19.3.1 |
| Frontend language and styling | TypeScript, Tailwind CSS v4, Geist typography |
| UI components | shadcn/ui, Base UI, Lucide React |
| State and appearance foundations | TanStack Query, next-themes |
| Frontend tooling | Turbopack, ESLint, npm lockfile |

Backend dependency ranges are maintained in [requirements.txt](requirements.txt) and [requirements-dev.txt](requirements-dev.txt). Frontend packages and resolved versions are maintained in [frontend/package.json](frontend/package.json) and [frontend/package-lock.json](frontend/package-lock.json).

## Document ingestion and storage

### Processing workflow

```mermaid
flowchart TD
    A["Upload PDF or TXT"] --> B{"Valid file and size?"}
    B -- No --> X["Reject upload"]
    B -- Yes --> C["Compute SHA-256"]
    C --> D{"Duplicate content?"}
    D -- Yes --> Y["409 Conflict"]
    D -- No --> E["Persist source file and document"]
    E --> F["Extract text and page information"]
    F --> G["Clean and split into chunks"]
    G --> H["Persist chunks and provenance"]
    H --> I["Processing completed"]
    I --> J["Enrich embedding text and embed chunks"]
    J --> K["Upsert Qdrant points"]
    K --> L["Indexing completed"]
    F -. "Processing failure" .-> M["Processing failed; 422"]
    G -. "Processing failure" .-> M
    J -. "Indexing failure" .-> N["Indexing failed"]
    K -. "Indexing failure" .-> N
    N --> O["201 with failed indexing status"]
    O --> P["Retry indexing via API"]
    P --> J
```

The ingestion implementation validates supported file types and content, enforces the configured upload-size limit (10 MiB by default), detects duplicate file content by SHA-256 and uses temporary-file/atomic-replacement storage. PDF extraction preserves page information; text files are decoded using strict UTF-8 handling, including BOM support. Image-only PDFs without extractable text are not supported by OCR in this implementation.

### Chunking strategies

- **Character-based:** the reusable chunking configuration defaults to this strategy. The development baseline uses 800 characters with 120 characters of overlap.
- **Section-aware:** recognizes numbered headings, retains section boundaries where possible and propagates section titles to continuation chunks. Oversized sections are split using overlapping chunks; documents without recognized headings fall back to character-based chunking.

**Current upload behavior:** `POST /documents` explicitly selects `ChunkingConfig(strategy="section_aware")`, even though the general-purpose chunker default remains character-based. Earlier retrieval experiments evaluated both strategies; new uploads and historical experimental corpora must not be treated as identical collections.

Section titles and document context enrich embedding text; BM25 also searches section-title metadata while preserving original chunk content in results.

### Relational data model

| Entity | Responsibilities |
|---|---|
| Document | UUID, filename, content type, size, SHA-256, source storage path, processing/indexing status, page and extracted-character counts, error metadata and timestamps |
| Chunk | UUID, parent document, unique per-document chunk index, text, optional section title, page range, character offsets and timestamp |

The document-to-chunk relationship uses cascading relational deletion. A relational cascade alone does not guarantee deletion of corresponding source files or vector points.

Alembic migrations:

| Revision | Change |
|---|---|
| `e84100357196` | Create documents and chunks |
| `4b8f2c1d6a90` | Add document indexing status |
| `fd843bed43fe` | Add indexing-status constraint |
| `3e8ce9228674` | Add section title to chunks |

### Independent lifecycle states

Both `status` (document processing) and `indexing_status` (vector indexing) use pending, processing, completed and failed states.

Processing success is not the same as indexing success. An upload can return HTTP 201 with `status: completed` and `indexing_status: failed`. The caller must inspect both states; the indexing retry endpoint supports recovery for a processed document.

Vector indexing uses stable chunk UUIDs for point identifiers and repeatable upserts. Development consistency audits identified and removed orphan vector points; this manual audit does not mean continuous reconciliation is implemented. Durable workers, automated cross-store recovery and safe end-to-end deletion remain future work.

## Retrieval and context management

### Hybrid retrieval workflow

```mermaid
flowchart TD
    Q["Question with optional document scope"] --> S["Semantic search in Qdrant"]
    Q --> B["BM25 over PostgreSQL chunks"]
    S --> F["Weighted RRF"]
    B --> F
    F --> R{"Reranking enabled?"}
    R -- Yes --> CE["Cross-encoder reranker"]
    R -- No --> EX["Optional context expansion"]
    CE --> EX
    EX --> SEL["Optional relevance-based context selection"]
    SEL --> ASM["Ordered, deduplicated context assembly"]
    ASM --> E{"Usable evidence?"}
    E -- No --> AB["Insufficient evidence"]
    E -- Yes --> CIT["Citation bundle and grounded generation"]
```

### Semantic search and BM25

The semantic path embeds the query using the configured local Sentence Transformer and searches the Qdrant collection using cosine similarity. The lexical path tokenizes the query and builds a BM25 corpus from eligible, processed documents in PostgreSQL. Both paths support single-document and multiple-document scope filters.

Query instruction prefixes have been evaluated but are not enabled by default. The cross-encoder can rerank fused candidates when enabled. It adds inference cost and its scores are ranking signals, not calibrated probabilities.

### Weighted Reciprocal Rank Fusion

Semantic similarity and BM25 scores are not directly comparable. RRF combines ranked lists instead of comparing raw scores:

```math
\operatorname{RRF}(d) = \sum_{r \in R: d \in r} \frac{w_r}{k + \operatorname{rank}_r(d)}
```

Here, `r` is a ranked retriever result list, `w_r` its positive weight, and `k = 60` the default fusion constant. A document absent from a list makes no contribution from that list. The implementation fuses chunk candidates; the notation above uses `d` for a ranked candidate.

### Current retrieval configuration

The table records the defaults declared by `RetrievalPipelineConfig` in [app/retrieval/pipeline.py](app/retrieval/pipeline.py) at the documentation baseline. Experimental reports can record different configurations.

| Parameter | Default |
|---|---:|
| `retrieval_limit` | 10 |
| `candidate_limit` | 20 |
| `semantic_weight` | 1.0 |
| `bm25_weight` | 1.0 |
| `rerank` | false |
| `expand_context` | true |
| `expansion_before` | 1 |
| `expansion_after` | 1 |
| `max_expanded_context_chars` | 4,000 |
| `context_selection_enabled` | false |
| `selection_max_context_chars` | 8,000 |
| `max_context_chars` | 12,000 |
| `max_overlap_chars` | 1,000 |

### Context expansion, selection and assembly

Context expansion restores neighboring passages from the same document and section without jumping across a section boundary or noncontiguous repeated section heading. Expansion can improve evidence completeness but can also introduce irrelevant text or consume context budget.

Optional context selection ranks expanded contexts using query relevance and a separate character budget, preserves retrieval order after selection, and remains an experimental, opt-in stage. It is disabled by default.

Context assembly:

- Consolidates chunk lookups and preserves retrieval priority.
- Deduplicates chunk IDs across expanded results.
- Removes exact overlapping suffix/prefix text from neighboring chunks of the same document and section.
- Adds source headers and section provenance.
- Enforces a global character budget, including separators and headers.
- Truncates final included evidence when needed without leaving an orphan header.
- Preserves the precise included evidence text for citation construction.

The current context limits are measured in characters, not model tokens. Provider output-token limits are configured separately. Tokenizer-aware context packing is future work.

## Grounded generation and citations

### Provider architecture

Milestone 3.18 integrated a concrete OpenAI provider into the existing provider-independent generation layer.

The FastAPI application lifespan creates and retains the generation service and provider, initializes logging, and closes the provider's asynchronous client on shutdown. The request-level RAG service coordinates retrieval and generation while reusing this application-scoped generation service.

The generation contract separates:

- `GenerationRequest`: normalized question and nonempty evidence passages identified by unique citation IDs.
- `GenerationOutput`: answer text, citation IDs and insufficient-evidence indicator, plus optional internal usage and cost-estimate metadata.
- `QuestionAnswerResponse`: public question, answer, response status and resolved citations.

Provider implementation: [app/generation/providers/openai.py](app/generation/providers/openai.py). Configuration and lifecycle: [app/generation/dependencies.py](app/generation/dependencies.py).

The OpenAI integration requests structured outputs, handles timeouts, configurable SDK retries, connection and provider HTTP errors, invalid or empty responses, refusals and incomplete outputs. Missing credentials select an unconfigured provider rather than silently generating unsupported answers. Requests that require generation with that provider can return HTTP 503.

### Evidence and citation flow

```mermaid
flowchart LR
    A["Assembled source text"] --> B["Citation registry: C1, C2, ..."]
    B --> C["Grounded provider request"]
    C --> D["Structured generation output"]
    D --> E["Validate referenced IDs"]
    B --> E
    E --> F["Resolve canonical citation metadata"]
    F --> G["Public answer and citations"]
```

The LLM references citation IDs rather than inventing document metadata. The application resolves known IDs to the file, section, page range, chunk IDs and exact evidence passage supplied to generation.

When retrieval yields no usable evidence, the RAG service can abstain without calling the provider. Provider-declared insufficient evidence is also represented in the response contract. An answered response must contain citations.

Citation validation establishes that referenced IDs correspond to available evidence; it does **not** independently prove that every answer claim is entailed by that evidence. Model-assisted semantic evaluation is a separate, opt-in evaluation capability.

## Evaluation framework

Evaluation was introduced before live generation to distinguish retrieval quality from answer quality. The repository keeps separate datasets and reports rather than overwriting earlier experiments.

### Retrieval evaluation

The initial synthetic benchmark uses five documents:

- `credit_policy.txt`
- `loan_operations_sop.txt`
- `risk_management_policy.txt`
- `compliance_policy.txt`
- `general_office_procedures.txt` (distractor)

Ten initial queries (`q001`–`q010`) cover verification, repayment capacity, credit history, approval escalation, auditability, missing documents, suspicious activity, disbursement, cross-document controls and a meeting-room question.

Comparisons include semantic search, BM25, hybrid search, query instruction prefixes and optional cross-encoder reranking. Metrics include precision@k, recall@k, reciprocal rank, nDCG@k, evidence recall/MRR/hit rate and context coverage under character budgets. Repeated latency trials and warm-ups are evaluated separately.

Chunking-invariant evaluation maps evidence phrases to source spans rather than relying solely on chunk identifiers. This allows comparisons across different chunking strategies. Context expansion and context assembly are assessed independently, including the effect of overlap removal and truncation on actual evidence included.

### Deterministic answer-quality evaluation

[Dataset v1.0](data/evaluation/answer_quality_dataset_v1.json) contains 30 cases over five synthetic documents:

| Category | Cases | Expected behavior |
|---|---:|---|
| Direct factual | 8 | Answer |
| Multi-part | 6 | Answer |
| Cross-document | 5 | Answer |
| Unanswerable | 6 | Insufficient evidence |
| Ambiguous | 5 | Clarification required |
| **Total** | **30** | **19 answerable, 6 unanswerable, 5 ambiguous** |

The evaluator validates IDs, expected facts, corpus references and evidence phrases. It can run selected cases, record deterministic metrics, preserve diagnostics and refuse to overwrite existing report paths. Experimental filename aliases are mapped to logical benchmark filenames for scoring only; actual API citation filenames remain unchanged.

| Metric | Interpretation |
|---|---|
| Behavior accuracy | Fraction of assessable cases matching expected answer-versus-abstention behavior |
| Lexical fact coverage | Fraction of required facts whose normalized wording occurs as a contiguous phrase in the answer |
| Expected-source precision | Fraction of unique cited logical filenames belonging to the expected-source set |
| Expected-source recall | Fraction of expected logical filenames present among cited sources |
| Evidence coverage | Fraction of expected evidence phrases found in citations from the corresponding logical file |

The legacy `required_fact_coverage` field is an alias for lexical fact coverage. These are structural and lexical proxies, not semantic correctness, factual faithfulness or claim-level citation-relevance scores. Additional cited sources are not automatically irrelevant.

The current public API supports only `answered` and `insufficient_evidence`. The five clarification-required cases are therefore excluded from deterministic behavior accuracy rather than counted as either correct or incorrect.

### Opt-in semantic evaluation

Milestone 3.19 added a provider-independent semantic judging contract, OpenAI judge adapter, structured assessment schemas and separate semantic-report orchestration.

Semantic judging assesses required facts, generated claims, evidence support, citation relationships, document scope and abstention/clarification behavior. It validates returned fact/claim indices and citation references against the assessment input. Provider failures, refusals and incomplete output have explicit error handling.

The judge is **not** part of ordinary question-answering requests. It is enabled explicitly for evaluation, requires live mode, and writes a distinct report from deterministic evaluation. Model-assisted judgments are not equivalent to independent human adjudication.

### Running evaluation

The CLI defaults to a safe dry run. Inspect its available options from the repository root:

```powershell
python -m scripts.evaluate_answer_quality --help
python -m scripts.evaluate_answer_quality --chunking-strategy section_aware
```

For a small live run, prepare the expected indexed benchmark corpus, configure an appropriate provider and use a new output path:

```powershell
python -m scripts.evaluate_answer_quality --run-live --chunking-strategy section_aware --limit 3 --output data/evaluation/answer_quality_live_trial.json
```

For optional semantic assessment, supply a separate new report path:

```powershell
python -m scripts.evaluate_answer_quality --run-live --chunking-strategy section_aware --limit 3 --run-semantic-eval --output data/evaluation/answer_quality_live_semantic_trial.json --semantic-output data/evaluation/answer_quality_semantic_trial.json
```

Run evaluation only with synthetic or public data. Live generation and semantic assessment send requests to the configured provider and can incur charges. Existing report paths must not be reused.

The CLI also supports `--case-ids`, `--retrieval-limit`, `--semantic-weight` and `--bm25-weight`. Verify server-side settings and the selected corpus before interpreting configuration comparisons. Recording CLI weights alone does not establish that the public API used those settings.

Additional retrieval and context evaluation entry points are in [scripts/](scripts/), including `evaluate_retrieval.py`, `evaluate_context_expansion.py`, `evaluate_context_assembly.py`, `evaluate_answer_quality_retrieval_depth.py` and diagnostic scripts for `aq016` and `aq017`.

## Benchmark results

### Historical retrieval findings

On the original five-document, ten-query synthetic benchmark:

- Hybrid retrieval improved aggregate MRR from 0.90 (semantic only) to 0.95 and nDCG@5 from approximately 0.9101 to 0.9551.
- Query instruction prefixes did not improve measured results and remained disabled.
- Optional cross-encoder reranking provided a small nDCG improvement in one experiment, with added latency.
- Character-based chunking was more consistent on first-stage ranking in initial comparisons; section-aware chunking sometimes improved evidence coverage under tighter context budgets.
- Context expansion helped some evidence-ranking measures but could reduce evidence coverage under a strict 1,000-character budget.
- Deduplicated assembly reduced repeated overlap and enforced the context budget.

These are historical observations from a small synthetic benchmark. They are not guarantees for arbitrary corpora or a justification for treating every historical experiment as a current default.

### Preserved full answer-quality baseline — December 18, 2026

Report: [answer_quality_results_section_aware_full30_baseline_v1.json](data/evaluation/answer_quality_results_section_aware_full30_baseline_v1.json), committed in `4cbfd64`.

The report records 30 live API requests over the five-document section-aware corpus, dataset v1.0. Its experiment metadata records retrieval limit 10, candidate limit 20, semantic/BM25 weights 2.0/0.5, no reranking, adjacent-chunk expansion enabled, context selection disabled and a 12,000-character final context budget.

**Configuration caveat:** those recorded fusion weights differ from the 1.0/1.0 defaults declared by the current retrieval pipeline. The audit verified report metadata and code defaults but did not independently establish how the experimental weights were applied to every live API request. These results are a preserved benchmark, not a claim of exact reproducibility or proof that weighted fusion caused the measured outcomes.

| Metric | Result | Denominator |
|---|---:|---|
| Behavior accuracy | 100% | 25 assessable cases |
| Lexical fact coverage | 25.79% | 19 answerable cases |
| Expected-source precision | 92.98% | 19 answerable cases |
| Expected-source recall | 97.37% | 19 answerable cases |
| Evidence coverage | 94.74% | 19 answerable cases |

#### Category-level results

| Category | Cases | Behavior accuracy | Lexical fact coverage | Source precision | Source recall | Evidence coverage |
|---|---:|---:|---:|---:|---:|---:|
| Direct factual | 8 | 100% | 40.63% | 93.75% | 100% | 100% |
| Multi-part | 6 | 100% | 13.89% | 100% | 100% | 100% |
| Cross-document | 5 | 100% | 16.33% | 83.33% | 90% | 80% |
| Unanswerable | 6 | 100% | — | — | — | — |
| Ambiguous | 5 | N/A | — | — | — | — |
| **Overall** | **30** | **100%** | **25.79%** | **92.98%** | **97.37%** | **94.74%** |

Overall quality metrics are means across the 19 answerable cases. Dashes identify metrics not assessed for that category.

#### End-to-end latency

| Measurement | Result |
|---|---:|
| Requests | 30 |
| Minimum | 2,331.427 ms |
| Median | 3,223.531 ms |
| Mean | 3,691.503 ms |
| Maximum | 13,895.699 ms |

Latency is client-side wall-clock time for `POST /questions/ask`, not retrieval latency alone. Token usage and API cost are null in this report because they are not exposed by the public response schema.

#### Interpretation and remaining quality gaps

- Perfect behavior accuracy refers to 25/25 assessable answer-versus-abstention cases. It does not establish 100% answer correctness.
- Low lexical fact coverage reflects exact normalized phrase matching, which can miss valid paraphrases. It is still reported rather than discarded.
- Cross-document evidence coverage (80%) and source recall (90%) identify a useful target for future retrieval improvements.
- Ambiguous questions expose the absence of a public clarification response status.
- This deterministic report does not independently measure semantic fact coverage, faithfulness or citation relevance. The optional semantic-judge subsystem is implemented separately.
- Results are specific to the synthetic corpus, configured environment and observed provider responses; no statistical generalization or production service-level guarantee is implied.

### Evaluation artifacts

Key reports are preserved in [data/evaluation/](data/evaluation/):

| Artifact | Purpose |
|---|---|
| `retrieval_dataset.json`, `retrieval_dataset_v2.json` | Retrieval questions and evidence targets |
| `retrieval_results.json`, `retrieval_results_v2.json` | Retrieval strategy results |
| `retrieval_results_reliability_experiment.json` | Repeated retrieval latency and reliability experiment |
| `retrieval_results_section_aware.json` | Section-aware chunking experiment |
| `retrieval_results_chunking_invariant.json` | Source-span-based comparison |
| `retrieval_results_context_expansion.json` | Expansion effects |
| `retrieval_results_context_assembly.json` | Assembly and context-budget effects |
| `answer_quality_dataset_v1.json` | 30-case answer-quality dataset |
| `answer_quality_results_section_aware_full30_baseline_v1.json` | Preserved full deterministic live baseline |
| `answer_quality_results_section_aware_post_cleanup_v1.json` | Earlier post-cleanup evaluation |
| `answer_quality_*aq016_aq017*.json` | Targeted retrieval, prompting and context-selection diagnostic experiments |

Do not overwrite baseline reports when running new experiments. Document the corpus, configuration, model, evaluation method and execution context for new results.

### Read-only evaluation report access

Milestone 3.21.5 introduced a registered-report API ([app/analytics/](app/analytics/)) that loads, validates and normalizes selected historical evaluation artifacts into public response contracts.

| Metric family | Registered reports |
|---|---:|
| Deterministic answer quality | 5 |
| Chunk ranking | 3 |
| Evidence retrieval | 1 |

The catalog identifies dataset versions, source artifacts, sample counts, coverage and default report selection. Full-dataset and focused-subset reports are labeled separately. The dashboard does not rerun evaluations, expose arbitrary file paths or return raw generated answers and citations from answer-quality artifacts. Missing historical measurements are not represented as zero.

## Reliability and observability

Milestone 3.20 added operational visibility and failure handling to the backend without coupling those responsibilities to a particular frontend.

### Error handling

The application explicitly distinguishes input validation, duplicate content, processing failure, indexing failure, unavailable provider, RAG-stage failure and unexpected internal errors. It returns safe public messages for server failures and logs controlled diagnostic metadata.

Document indexing can fail independently of extraction and chunk persistence. Retrying indexing avoids unnecessary document re-upload when the processed document remains available. The error contract is described in the API reference.

### Structured JSON logging and correlation

[app/core/logging.py](app/core/logging.py) configures structured events with a controlled allowlist of extra fields. Events cover startup/shutdown, document-processing and indexing failures, RAG completion/failure and dependency readiness.

[app/core/request_context.py](app/core/request_context.py) validates incoming `X-Correlation-ID` values and generates a replacement when missing or invalid. IDs may contain ASCII letters, digits, periods, underscores, colons and hyphens, up to 128 characters. The response contains the effective ID, enabling request-to-log correlation; per-request context is reset after completion.

The global exception handler returns a generic HTTP 500 response and includes the correlation ID when available. Exception-chain types, provider status/error codes and provider request IDs support investigation without exposing raw exception messages to clients.

This is request-level correlation and structured diagnostic logging, not a distributed tracing platform or a complete compliance audit trail.

### RAG request diagnostics

Per-request diagnostics cover the retrieval pipeline, expansion, selection, context assembly, citation construction, generation/provider call, citation validation, response construction and total elapsed time. Successful, abstaining and failed outcomes are distinguishable. Failure-stage data and insufficient-evidence reasons support diagnosis.

These timings can be nested (for example, provider-call time belongs within generation time); they should not be summed indiscriminately. Logs are not yet persisted in a dedicated telemetry database or exposed through a live telemetry-query endpoint. The evaluation analytics API serves historical benchmark reports, not operational log streams.

### Token usage and cost estimation

The generation layer normalizes available provider usage metadata, including input, output and total tokens, cached input, cache-write details and reasoning tokens when supplied. Model and service-tier metadata are retained where available.

Optional cost estimation uses explicit pricing-model and pricing-profile identifiers and verified rates in USD per million tokens. Normal, cached and cache-write pricing fields are configurable. Rates are unset by default, and missing pricing or usage must not be treated as zero cost. Estimates are diagnostic values, not invoices or guarantees of actual charges.

Internal diagnostics include usage and cost fields when available. The public answer-response schema deliberately remains focused on questions, answers and citations and currently does not expose them.

### Health and lifecycle

- `GET /health` reports application liveness, service name and environment.
- `GET /health/ready` checks PostgreSQL and Qdrant individually, logs readiness outcomes and check duration, and returns HTTP 503 if either is unavailable.
- PostgreSQL readiness uses a bounded read-only `SELECT 1` check; Qdrant connectivity uses a bounded client request.
- The application-scoped generation provider is initialized and cleaned up through the FastAPI lifespan.

Readiness covers the two required storage dependencies. It does not validate OpenAI credentials, model access, corpus integrity or end-to-end answer generation.

### System Health workspace

Milestone 3.21.6 adds independent API liveness and dependency readiness observations, with individually reported PostgreSQL and Qdrant status. It includes manual refresh, opt-in 60-second polling paused while the tab is inactive, a 30-second request deadline and cancellation-aware observation handling.

The frontend displays observed HTTP status, gateway request latency, UTC timestamps and correlation IDs. Valid HTTP 503 readiness responses are distinguished from malformed responses and transport failures; unverified dependency states remain unknown.

Controlled tests used an isolated mock backend without interrupting the development databases. Delayed readiness, PostgreSQL degradation, malformed responses, timeout enforcement, manual request counts, automatic refresh cadence and recovery were validated. Local production gateway acceptance subsequently passed against the actual FastAPI backend.

Health request latency is measured through the application gateway. It is not end-to-end RAG latency, dependency-specific timing, uptime history or infrastructure resource utilization.

## Performance engineering

The backend was profiled in a constrained local development environment (Windows 10, Intel Core i5-7300U, approximately 8 GB visible RAM, Docker-hosted PostgreSQL and Qdrant). Results should be interpreted with that environment, the small corpus and provider variability in mind.

### Local bottleneck investigation

The December 2026 profiling work examined model initialization, query embeddings, Qdrant connectivity, lexical retrieval, pipeline execution, generation and CPU/memory behavior.

| Local observation | Engineering interpretation |
|---|---|
| Embedding model initialization approximately 4.2 s in one measurement | Cold model initialization can dominate the first retrieval request |
| Warm semantic embedding measurements approximately 33–36 ms | Separate embedding time from vector-store request time |
| Qdrant via `localhost` (IPv6 resolution observed): approximately 2,039 ms median in connectivity trials | Hostname resolution/connectivity overhead masked retrieval performance |
| Qdrant via `127.0.0.1`: approximately 2.85 ms median in corresponding trials | Explicit local IPv4 address removed the observed connectivity delay |
| Six repeated live API requests ranged from approximately 4.1 s to 13.3 s in an earlier profiling run | Cold-start effects and generation variability matter |
| Full 30-case preserved baseline: median 3.224 s, mean 3.692 s | End-to-end performance baseline for the observed experiment |

The Qdrant environment template was updated to `http://127.0.0.1:6333` in commit `d435a3f`. The Python settings fallback remains `http://localhost:6333`; the recommended local override is therefore explicit.

Model caching and warm-path behavior were inspected. In later repeated measurements, warm retrieval was substantially faster than generation. Generation was the dominant observed latency component in those requests; further optimization should be selected using stage timings rather than assuming embeddings or the vector store are always the bottleneck.

These are local observations, not controlled cross-host performance guarantees. BM25 rebuilds its corpus at query time; scalability with corpus size has not been established. Concurrent diagnostic isolation is unit-tested, but sustained concurrency, load, stress and failure-recovery benchmarks remain outstanding.

## API reference

The public API currently exposes nine application operations across eight route paths.

| Method | Endpoint | Successful response | Purpose |
|---|---|---:|---|
| GET | `/health` | 200 | Application liveness |
| GET | `/health/ready` | 200 | PostgreSQL and Qdrant readiness |
| GET | `/documents` | 200 | List uploaded documents with pagination |
| GET | `/documents/{document_id}` | 200 | Retrieve detailed document metadata |
| POST | `/documents` | 201 | Upload, process and index a document |
| POST | `/documents/{document_id}/index` | 200 | Retry vector indexing |
| POST | `/questions/ask` | 200 | Answer a question using indexed evidence |
| GET | `/analytics/reports` | 200 | List registered evaluation reports |
| GET | `/analytics/reports/{report_id}` | 200 | Retrieve a validated historical evaluation report |

Interactive OpenAPI documentation: `http://127.0.0.1:8000/docs`; schema: `http://127.0.0.1:8000/openapi.json`; ReDoc: `http://127.0.0.1:8000/redoc`.

### Document upload

Send a multipart form with field `file`. For example, from PowerShell with the API running:

```powershell
curl.exe -X POST "http://127.0.0.1:8000/documents" -F "file=@data/evaluation/corpus/credit_policy.txt"
```

This is a real upload and indexing operation in the configured local environment. Re-uploading identical content can return HTTP 409.

The public `DocumentResponse` contract contains:

| Field | Type |
|---|---|
| `id` | UUID |
| `filename` | string |
| `content_type` | string |
| `file_size_bytes` | integer |
| `status` | string |
| `indexing_status` | string |
| `created_at` | datetime |
| `chunk_count` | integer |

HTTP 201 is not sufficient to establish search readiness: inspect both processing and indexing status. Retry indexing through `POST /documents/{document_id}/index` using the actual document ID.

### Document listing and detail

The document query APIs expose public source metadata without requiring vector search, embedding generation or an LLM request.

#### List documents

`GET /documents` returns a paginated collection in newest-first order. Document ID provides a deterministic secondary ordering when creation timestamps are identical.

| Query parameter | Default | Validation |
|---|---:|---|
| `limit` | 25 | Integer between 1 and 100 |
| `offset` | 0 | Non-negative integer |

The `DocumentListResponse` contract contains:

| Field | Type | Description |
|---|---|---|
| `items` | Array of `DocumentResponse` | Documents in the requested page |
| `total` | Integer | Total number of matching documents across all pages |
| `limit` | Integer | Requested page size |
| `offset` | Integer | Requested starting offset |

Documents in all processing and indexing lifecycle states are included. Chunk counts represent persisted PostgreSQL chunks, not Qdrant point counts. An empty collection or an offset beyond the final page returns HTTP 200 with an empty `items` array.

```powershell
Invoke-RestMethod `
    -Uri "http://127.0.0.1:8000/documents?limit=5&offset=0"
```

#### Retrieve document details

`GET /documents/{document_id}` returns a `DocumentDetailResponse`, which extends the existing `DocumentResponse` contract with:

| Field | Type |
|---|---|
| `updated_at` | Datetime |
| `page_count` | Integer or null |
| `extracted_char_count` | Integer or null |

The endpoint retrieves the selected document and its persisted chunk count from PostgreSQL.

```powershell
$page = Invoke-RestMethod `
    -Uri "http://127.0.0.1:8000/documents?limit=1&offset=0"

if ($page.items.Count -gt 0) {
    Invoke-RestMethod `
        -Uri "http://127.0.0.1:8000/documents/$($page.items[0].id)"
}
```

A valid but nonexistent document UUID returns HTTP 404. Invalid UUIDs and invalid pagination parameters return HTTP 422.

Internal storage paths, SHA-256 hashes and raw processing errors are excluded from the public response contracts. Both query endpoints are read-only and require no database schema migration.

Document deletion is deferred until coordinated relational, vector and file-storage cleanup can be implemented and validated.

### Question answering

The JSON request supports:

- `question`: nonblank string of 1–4,000 characters.
- `document_id`: optional UUID for one document.
- `document_ids`: optional nonempty array of unique UUIDs.

Omit both scope fields to query the available corpus. Send at most one of the scope fields.

```http
POST /questions/ask
Content-Type: application/json
```

```json
{
  "question": "What checks are required before a loan is approved?"
}
```

PowerShell example:

```powershell
$body = @{
    question = "What checks are required before a loan is approved?"
} | ConvertTo-Json

Invoke-RestMethod -Method Post `
    -Uri "http://127.0.0.1:8000/questions/ask" `
    -ContentType "application/json" `
    -Body $body
```

A live answer requires relevant indexed evidence and a configured provider.

The public response contract is represented below in TypeScript notation for readability (not a generated frontend client):

```typescript
type QuestionAnswerResponse = {
  question: string;
  answer: string;
  status: "answered" | "insufficient_evidence";
  citations: Citation[];
};

type Citation = {
  citation_id: string;
  document_id: string;
  filename: string;
  section_title: string | null;
  page_start: number | null;
  page_end: number | null;
  chunk_ids: string[];
  evidence: string;
};
```

Citation section/page properties are nullable. The answer payload must be nonblank, and an answered response must contain citations. A no-evidence result is a valid response, not an HTTP error. Clarification, streaming and conversational history are not part of this contract.

### Evaluation analytics

```powershell
Invoke-RestMethod "http://127.0.0.1:8000/analytics/reports"
Invoke-RestMethod "http://127.0.0.1:8000/analytics/reports/answer-quality-baseline"
```

The catalog exposes report summaries and a default report identifier. Report details use distinct public contracts for deterministic answer quality, chunk ranking and evidence retrieval. Unknown report IDs return HTTP 404. Reports are read-only historical evaluation snapshots.

### Health and readiness

```powershell
Invoke-RestMethod "http://127.0.0.1:8000/health"
Invoke-RestMethod "http://127.0.0.1:8000/health/ready"
```

Example readiness response when both stores are reachable:

```json
{
  "status": "ready",
  "service": "Knowledge Intelligence Platform",
  "environment": "development",
  "dependencies": {
    "postgres": "healthy",
    "qdrant": "healthy"
  }
}
```

When either check fails, status becomes `not_ready`, the affected dependency is `unavailable`, and the endpoint returns HTTP 503. Application configuration can change service and environment values.

### Error contract

| HTTP status | Example cause |
|---|---|
| 400 | Invalid document upload |
| 404 | Unknown document or report identifier |
| 409 | Duplicate document content |
| 413 | Upload exceeds the configured limit |
| 422 | Request validation, document processing or indexing retry failure |
| 500 | Unexpected exception with a generic public error |
| 502 | RAG service failure after stage/error mapping |
| 503 | Unconfigured generation provider or unavailable required readiness dependency |

FastAPI validation errors and application errors use different detail shapes. In particular, document processing failure includes a structured detail with the persisted document ID. Clients should handle both structured and string error details and preserve correlation IDs for diagnosis.

**Current API gaps:** coordinated document deletion/download, access-control enforcement, asynchronous processing progress, persisted conversation history and live telemetry-query endpoints remain outside the implemented public API scope.

## Frontend workspace

The frontend is a separate Next.js application in [frontend/](frontend/). Milestones 3.21.1-3.21.3 establish the application shell, typed API integration and interactive Knowledge Sources workspace. Milestones 3.21.4-3.21.6 add the integrated AI Assistant, Evaluation Analytics and System Health workspaces.

| Route | Intended capability | Current state |
|---|---|---|
| `/` | Workspace overview | Navigation and overview implemented |
| `/documents` | Knowledge-source library and upload | Live listing, pagination, details, uploads and indexing recovery implemented |
| `/assistant` | AI question answering and evidence inspection | Integrated scoped questions, grounded responses, abstention and citation inspection |
| `/analytics` | Historical evaluation metrics | Nine registered reports; metric comparisons, case inspection and methodology |
| `/admin/health` | Service health and readiness | Live independent health checks, refresh controls and diagnostics |
| `/settings` | Appearance and application preferences | Presentational foundation; theme controlled through the shared header |

The shell includes a responsive desktop/tablet/mobile layout, collapsible sidebar, mobile drawer with automatic navigation closure, route-aware header, sticky navigation controls, adaptive appearance and theme persistence. Reusable `PageHeader` and `PageContent` components maintain alignment. TanStack Query provides the server-state management foundation. The typed API integration layer communicates with FastAPI through explicit same-origin Next.js rewrites under `/api/kip/`.

The integration foundation includes:

- Typed document listing, detail, upload and indexing-retry operations.
- Runtime validation of document, question-answering, evaluation-report and health response contracts.
- Structured HTTP, network and invalid-response errors.
- Correlation ID propagation and validation-error extraction.
- Request cancellation and multipart upload support.
- Pagination-aware query keys and cache management.
- Selective retries for transient query failures.
- Cache invalidation following document mutations, without automatically retrying mutations.

The integration layer passed 50 automated tests and seven live integration checks against the backend. Milestone 3.21.3.3 builds on this foundation with the interactive Knowledge Sources workspace.

Implemented document workflows include:

- Live document listing and server-side pagination, with desktop tables and responsive mobile document cards.
- Independent processing and indexing status indicators.
- Document detail inspection, including extraction metadata, file information and UTC timestamps.
- PDF and TXT uploads with client-side extension, empty-file and 10 MiB size-limit validation; backend validation remains authoritative.
- Duplicate-document and invalid-upload feedback, including structured API errors and correlation IDs when available.
- Indexing actions for successfully processed documents with pending or failed indexing and extracted chunks.
- Indexing submission protection, progress and outcome feedback, with mutation-driven library and detail refresh.
- Loading, empty, success and error states, including recovery from a blocked document API request.

Live acceptance testing used an isolated PostgreSQL database, Qdrant collection and upload directory with separate application ports. A deliberately unavailable vector-store connection produced a genuine indexing failure; restoring connectivity allowed the original document to be indexed without another upload. Repeated indexing preserved all six acceptance vector identifiers. Acceptance resources were removed after validation, while the development baseline of 14 documents, 69 chunks and 68 vector points was preserved.

### AI Assistant

The Assistant connects the question-answering API to an evidence-first interface supporting corpus-wide and document-scoped questions, grounded answer presentation, insufficient-evidence feedback and source citation inspection. Request feedback and validated response handling distinguish successful answers, abstention and failures. The public API does not expose persistent conversations, streaming generation or a clarification response status.

### Evaluation Analytics

The Analytics workspace displays selectable historical reports, source provenance, sample sizes, dataset versions, answer-quality indicators, category results, retrieval comparison charts and tables, and recorded operational measurements. Evaluation cases can be searched, filtered, paginated and inspected. Methodology, metric definitions and recorded configuration are available.

Chunk-ranking and source-span evidence metrics are presented separately. Focused reports are distinguished from full-dataset benchmarks. Unavailable measurements, including token usage and API cost, are not fabricated.

### System Health

Live liveness and readiness observations expose validated service metadata, independent dependency statuses, gateway latency and correlation identifiers. Manual refresh, optional polling, deadlines and safe failure states support operational inspection.

The December 19 shell validation remains the historical baseline. The December 22 Knowledge Sources validation passed 67 automated frontend tests, 13 production smoke checks, production browser smoke testing and a production build with 9/9 static pages generated. By December 26, the frontend regression suite had grown to 346 passing tests, with all six application routes and the production health gateway validated. See [frontend/README.md](frontend/README.md) for detailed frontend architecture, acceptance evidence, commands and Windows build troubleshooting.

## Repository structure

```text
knowledge-intelligence-platform/
├── app/
│   ├── api/
│   │   ├── routes/          # documents, questions, analytics, health
│   │   ├── schemas/         # public request/response contracts
│   │   └── dependencies.py
│   ├── analytics/           # report registry, loader and normalization
│   ├── core/                # configuration, logging, request context
│   ├── database/            # models, sessions, dependencies
│   ├── embeddings/          # embedding service
│   ├── evaluation/          # retrieval and answer-quality evaluators
│   │   └── semantic_judges/ # judge contracts and OpenAI adapter
│   ├── generation/
│   │   ├── providers/       # concrete OpenAI generation adapter
│   │   ├── rag_service.py   # retrieval-to-answer orchestration
│   │   ├── schemas.py       # evidence, output and citation contracts
│   │   ├── prompts.py
│   │   ├── citations.py
│   │   ├── service.py
│   │   ├── dependencies.py
│   │   ├── usage.py
│   │   └── pricing.py
│   ├── health/              # PostgreSQL readiness check
│   ├── ingestion/           # extractors, chunking, processing, storage
│   ├── retrieval/           # BM25, semantic, fusion, reranking, context
│   ├── vector_store/        # Qdrant client, service and indexing
│   └── main.py
├── migrations/              # Alembic migrations and configuration hooks
│   └── versions/
├── data/
│   ├── raw/                 # local upload storage (runtime)
│   └── evaluation/          # datasets, synthetic corpus, benchmark reports
├── scripts/                 # verification, evaluation and diagnostics
├── tests/
│   ├── unit/
│   └── integration/
├── frontend/
│   ├── src/
│   │   ├── app/             # App Router, workspace group, root layout
│   │   ├── components/      # application shell, integrated workspaces and UI components
│   │   ├── hooks/
│   │   └── lib/
│   ├── AGENTS.md
│   ├── README.md
│   ├── next.config.ts
│   ├── package.json
│   └── package-lock.json
├── .env.example
├── .gitignore
├── alembic.ini
├── docker-compose.yml
├── pyproject.toml
├── requirements.txt
├── requirements-dev.txt
└── README.md
```

## Getting started

### Prerequisites

- Python 3.11 and Git.
- Docker Desktop or a compatible Docker Engine with Compose.
- Node.js and npm for frontend development. The frontend baseline was validated with Node.js 24.24.0 and npm 10.1.0.
- An OpenAI API key and authorized model access for live generation or semantic evaluation.

The backend has been developed and profiled primarily on Windows PowerShell. The Python virtual environment and backend services are independent of the frontend npm installation.

### 1. Clone the repository

```bash
git clone https://github.com/Clffordojuka/knowledge-intelligence-platform.git
cd knowledge-intelligence-platform
```

On Windows, open the repository using the exact canonical filesystem casing, including parent directory names. This matters for the frontend production build.

### 2. Create and activate a virtual environment

Windows PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

macOS/Linux:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
```

### 3. Install backend dependencies

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
```

Embedding and optional reranker models may require a download on first use. Subsequent local use can rely on available cached model files.

### 4. Configure the environment

Copy the example environment file without overwriting an existing local configuration.

Windows PowerShell:

```powershell
if (-not (Test-Path -LiteralPath .env)) {
    Copy-Item .env.example .env
}
```

macOS/Linux:

```bash
test -f .env || cp .env.example .env
```

Set your local database credentials and `KIP_OPENAI_API_KEY` in `.env` if live generation is required. Use a model available to your account. Never commit actual keys or credentials.

### 5. Start storage dependencies

```bash
docker compose up -d
docker compose ps
```

The development Compose services expose PostgreSQL on `127.0.0.1:5432` and Qdrant HTTP on `127.0.0.1:6333`. Named volumes retain data. Avoid deleting volumes unless you intend to discard their contents.

### 6. Apply migrations

```bash
alembic upgrade head
alembic current
```

Migrations are maintained under `migrations/versions/`. Do not rewrite previously applied revisions; introduce a new forward migration for schema changes.

### 7. Start and verify the backend

```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Open the API documentation at `http://127.0.0.1:8000/docs`. Check `/health` and `/health/ready` before ingestion or live question answering.

### 8. Start the frontend

From a separate PowerShell terminal at the repository root:

```powershell
Set-Location .\frontend
npm ci

node .\node_modules\next\dist\bin\next dev --hostname=127.0.0.1 --port=3000
```

Open `http://127.0.0.1:3000`.

Keep FastAPI, PostgreSQL and Qdrant running for integrated workspace functionality. Live answer generation additionally requires configured provider credentials and indexed evidence.

The frontend gateway defaults to `http://127.0.0.1:8000`. Set `KIP_API_BASE_URL` through a local environment override if a different backend origin is required.

For a production build, stop the development server and run:

```powershell
npm run build

node .\node_modules\next\dist\bin\next start --hostname=127.0.0.1 --port=3001
```

Open `http://127.0.0.1:3001`. The direct Next.js CLI commands avoid npm argument-forwarding problems observed in Windows PowerShell. Rebuild if the backend rewrite origin changes.

See [frontend/README.md](frontend/README.md) for frontend-specific configuration and troubleshooting.

## Configuration

The backend uses Pydantic Settings, the `KIP_` prefix and a local `.env` file. The authoritative configuration is [app/core/config.py](app/core/config.py) and [.env.example](.env.example). The following table summarizes the audited configuration template, omitting credentials.

| Variable | Template value / purpose |
|---|---|
| `KIP_APP_NAME` | Knowledge Intelligence Platform |
| `KIP_ENVIRONMENT` | development |
| `KIP_DEBUG` | false |
| `KIP_POSTGRES_HOST` | localhost |
| `KIP_POSTGRES_PORT` | 5432 |
| `KIP_POSTGRES_DB` | knowledge_db |
| `KIP_POSTGRES_USER` | kip_user |
| `KIP_POSTGRES_PASSWORD` | Local secret; configure your own |
| `KIP_POSTGRES_CONNECT_TIMEOUT_SECONDS` | 5 |
| `KIP_POSTGRES_HEALTH_CHECK_TIMEOUT_MS` | 2000 |
| `KIP_QDRANT_URL` | http://127.0.0.1:6333 |
| `KIP_QDRANT_COLLECTION_NAME` | kip_document_chunks |
| `KIP_QDRANT_TIMEOUT_SECONDS` | 5 |
| `KIP_MAX_UPLOAD_SIZE_BYTES` | 10485760 |
| `KIP_UPLOAD_STORAGE_DIR` | data/raw |
| `KIP_EMBEDDING_MODEL_NAME` | BAAI/bge-small-en-v1.5 |
| `KIP_EMBEDDING_BATCH_SIZE` | 32 |
| `KIP_EMBEDDING_DIMENSION` | 384 |
| `KIP_RERANKER_MODEL_NAME` | cross-encoder/ms-marco-MiniLM-L-6-v2 |
| `KIP_RERANKER_BATCH_SIZE` | 16 |
| `KIP_RERANKER_MAX_LENGTH` | 512 |
| `KIP_OPENAI_API_KEY` | Empty by default; configure privately |
| `KIP_OPENAI_MODEL` | gpt-6-luna (audited project setting) |
| `KIP_OPENAI_TIMEOUT_SECONDS` | 30.0 |
| `KIP_OPENAI_MAX_RETRIES` | 2 |
| `KIP_OPENAI_MAX_OUTPUT_TOKENS` | 1200 |
| `KIP_EVALUATION_MODEL` | Blank; fall back to generation model |
| `KIP_EVALUATION_TIMEOUT_SECONDS` | 45.0 |
| `KIP_EVALUATION_MAX_RETRIES` | 2 |

The model identifier is the value in the audited repository template, not a claim about universal model availability. Verify access in your account before making live requests.

Optional pricing settings:

- `KIP_OPENAI_PRICING_MODEL`
- `KIP_OPENAI_PRICING_PROFILE`
- `KIP_OPENAI_INPUT_PRICE_PER_MILLION`
- `KIP_OPENAI_CACHED_INPUT_PRICE_PER_MILLION`
- `KIP_OPENAI_OUTPUT_PRICE_PER_MILLION`
- `KIP_OPENAI_CACHE_WRITE_30M_PRICE_PER_MILLION`
- `KIP_OPENAI_CACHE_WRITE_12H_PRICE_PER_MILLION`

All rates are USD per million tokens. The model and pricing profile must be configured together when rates are supplied. Leave pricing fields blank unless you have verified the rates for the actual model and service tier.

### Local troubleshooting

- **Slow Qdrant requests on Windows:** use the explicit IPv4 URL from `.env.example`; ensure the configured container is running and the port is reachable.
- **Unavailable generation:** verify private provider configuration and model access. The liveness/readiness endpoints do not establish generation availability.
- **Failed indexing after successful processing:** inspect the independent indexing status and retry indexing for the existing document.
- **Frontend prerender errors mentioning null `useContext` or `useState`:** check canonical filesystem casing. During development, casing inconsistencies reproduced the error in minimal Turbopack and Webpack applications. Canonical path normalization followed by removal of generated `.next` artifacts and a clean build resolved it. See the frontend guide for the specific commands.
- **Browser extension hydration warnings:** a Grammarly-injected attribute caused a development warning; it disappeared in an extension-free Incognito test. Investigate real app hydration errors independently rather than globally suppressing them.

## Testing and validation

### Backend

From the repository root with the virtual environment active:

```bash
python -m pytest
python -m ruff check .
```

Run focused test modules when changing a subsystem:

```bash
python -m pytest tests/unit/test_retrieval_pipeline.py -v
python -m pytest tests/unit/test_rag_service.py -v
```

Inspect collection without executing the suite:

```bash
python -m pytest --collect-only -q
```

The latest confirmed backend full-suite baseline is 1,074 passing tests and one skipped test following the evaluation analytics API implementation on December 24, 2026, with Ruff passing. The earlier December 20 baseline recorded 900 passing tests in 99.74 seconds. This includes 34 document query tests covering pagination, deterministic ordering, persisted chunk counts, lifecycle states, response contracts, missing records, input validation and internal metadata protection.

Regression testing used a uniquely named temporary Qdrant collection. The development collection retained its 68-point count before and after testing, and the temporary collection was removed afterward. An unchanged point count is an additional integrity check, not proof of complete vector-content equivalence.

Live API validation passed 19 acceptance checks against healthy PostgreSQL and Qdrant dependencies. The knowledge base contained 14 documents, of which 13 had completed indexing, with 69 persisted relational chunks. These counts describe the local development environment at validation time, not fixed application requirements.

Coverage areas include ingestion/storage, PDF/TXT extraction, chunking and provenance, persistence/indexing, semantic/BM25/hybrid retrieval, fusion weights, reranking, context expansion/selection/assembly, evaluation schema validation and metrics, grounded prompts, generation contracts, mocked and SDK-level provider behavior, semantic judge behavior, citation validation, API errors, request correlation, safe logging, usage/pricing and dependency readiness.

Test counts are not code coverage percentages. Test automation and targeted API validation do not replace independent security review or production load testing.

### Frontend

From `frontend/`:

```powershell
npm run lint
npx tsc --noEmit
npm test
npm run build
```

The validated baseline includes:

| Check | Result |
|---|---|
| ESLint and TypeScript | Passed |
| Production compilation and static page generation | Passed (9/9 pages generated) |
| Development browser acceptance | 12/12 |
| HTTP smoke test (six application routes) | 6/6 (all HTTP 200) |
| Production browser smoke test | 7/7 |

Browser validation covered active navigation, desktop collapse/expand, mobile drawer behavior, viewport adaptation, light/dark/system switching, refresh persistence and runtime/hydration behavior in a clean browser session. The final post-cleanup production build passed; subsequent formatting-only line-ending normalization passed Git diff validation.

The 25 original acceptance checks establish the historical frontend shell baseline. Subsequent milestones added live document management, grounded question answering, historical evaluation analytics and independent health observations.

| Current validation | Result |
|---|---|
| Frontend automated regression tests (Dec 26) | 346/346 |
| Evaluation Analytics regression tests | 136/136 |
| System Health regression tests | 44/44 |
| Production analytics gateway | Catalog, 9 reports and unknown-report HTTP 404 |
| Production health gateway | Both health endpoints, HTTP 200 |
| Live typed API integration checks | 7/7 (milestone 3.21.3.2) |
| Manual upload acceptance | 9/9 |
| Indexing failure, recovery and idempotency | Passed |
| Responsive document layouts and API error recovery | Verified |
| Knowledge Sources production HTTP and API smoke checks (Dec 22) | 13/13 |
| Production browser smoke check | Passed |
| Production compilation and static page generation | Passed (9/9) |

Pending indexing eligibility is covered by automated tests; the live failure-recovery scenario exercised failed indexing. These results do not establish full accessibility auditing, independent security assessment, automated browser end-to-end coverage or production load-testing readiness.

## Security and current limitations

KIP is an MVP for controlled development. Before using confidential or regulated organizational data, the following work is required.

| Area | Current state / next requirement |
|---|---|
| Identity and authorization | Authentication, role enforcement, document-level authorization and tenant isolation are not implemented |
| Document API | Listing, detail, uploads and indexing retries implemented; coordinated deletion and additional cross-store lifecycle controls remain future work |
| Upload security | Type/size validation and deduplication exist; stronger untrusted-file scanning and upload policies remain necessary |
| Prompt and evidence security | Grounding and citation IDs do not prevent every prompt-injection or unsupported-claim risk |
| Processing reliability | Processing/indexing run within the request path; durable background workers and restart-safe recovery remain future work |
| Cross-store consistency | Stable IDs and idempotent upserts exist; automatic reconciliation, coordinated deletion and backup/restore need design |
| Retrieval scalability | BM25 corpus is built at query time; large-corpus indexing and load testing are outstanding |
| Context and conversation | Character-budget packing; no public clarification status, streaming or persisted chat history |
| Model quality | Small synthetic corpus, lexical proxies and optional model-assisted judgments; broader independently adjudicated evaluation is needed |
| Observability | Structured logs, diagnostics and live health monitoring exist; durable telemetry storage, historical operational dashboards, alerting and distributed tracing remain outstanding |
| Provider and costs | Usage/cost estimates depend on provider metadata and verified pricing; public question-answering and current evaluation reports do not expose measured usage or costs |
| Client integration | Documents, Assistant, Analytics and System Health are integrated; Settings and broader security and end-to-end validation remain future work |
| Deployment | Local Docker services; pinned immutable images, TLS, secret management, rate limits, resource controls and recovery procedures remain to be finalized |

Review log retention, redact sensitive data, and use approved credentials and isolated development databases. The frontend should not receive the server-side OpenAI API key. Before deploying to multi-organization environments, enforce document scope server-side; the current optional document filter is not an authorization mechanism.

Use only synthetic or public documents for development and benchmarking. Do not upload confidential customer, financial, employee or regulated data into an environment that has not been appropriately secured and approved.

## Engineering roadmap

The initial backend foundation, ingestion, embeddings, retrieval, evaluation, context management and RAG API integration phases preceded Milestone 3.18. The previous root README documented work through Milestone 3.17.7 (commit `38d395e`, December 1, 2026). The following table reconciles the later completed phases and current roadmap.

| Milestone | Scope | Status |
|---|---|---|
| 1 | Application, database, vector-store and development foundation | Complete |
| 2 | Document ingestion, extraction, chunking and persistence | Complete |
| 3.1–3.17 | Embeddings, indexing, hybrid retrieval, retrieval evaluation, context management and provider-independent RAG/API orchestration | Complete for MVP |
| 3.18 | Concrete OpenAI provider and structured grounded generation | Complete — `9c5043a` |
| 3.19 | Deterministic answer-quality evaluation and opt-in semantic judging | Complete — `7ae00c1` |
| 3.20 | Operational error handling, latency diagnostics, usage/cost, logs, tracing, readiness and local performance analysis | Complete for current scope |
| 3.21.1 | Frontend foundation and project setup | Complete — `de89f73` |
| 3.21.2 | Design system and responsive application shell | Complete — `de89f73` |
| 3.21.3 | Knowledge-source management and typed API integration | Complete for current scope |
| 3.21.3.1 | Document listing, detail APIs and backend validation | Complete - `dbbe409` |
| 3.21.3.2 | Typed frontend API integration foundation | Complete - `b677e9b` |
| 3.21.3.3 | Interactive Knowledge Sources interface | Complete - `ca550bc` |
| 3.21.4 | AI assistant and citation inspection | Complete - `35d3d41` |
| 3.21.5 | Analytics API and evaluation dashboard | Complete - `d25fb8a`, `9f22759` |
| 3.21.6 | System health and observability | Complete - `3e0698a` |
| 3.21.7 | Settings workspace | Next |
| Subsequent work | Security, deployment hardening and broader end-to-end validation | Planned |

The original Streamlit proposal was superseded by the selected Next.js/React architecture. Closing the backend engineering phase means the agreed core RAG and reliability scope is complete; it does not mean no backend changes will be needed for the frontend or production security.

### Recent engineering checkpoints

| Commit | Date | Contribution |
|---|---|---|
| `38d395e` | Dec 1 | Previous comprehensive root README |
| `9c5043a` | Dec 1 | OpenAI provider integration |
| `81611b0` | Dec 2 | Answer-quality dataset loader and validation |
| `99be63b` | Dec 2 | Evaluation contracts and deterministic metrics |
| `a5361ba` | Dec 2 | Evaluation runner and aggregate reports |
| `6aeec47` | Dec 3 | Document-scope retrieval correction |
| `0eb505d` | Dec 3 | Evaluation metric clarity |
| `84015c7` | Dec 3 | Section-aware pilot |
| `5a9272b` | Dec 4 | Retrieval-depth experiments |
| `66b79b6` | Dec 7 | Retrieval and evaluation consistency improvements |
| `7ae00c1` | Dec 9 | Opt-in semantic answer-quality judging |
| `b581636` | Dec 11 | Operational API error handling |
| `f0795dc` | Dec 11 | RAG latency diagnostics |
| `5da8876` | Dec 11 | Token usage and cost estimation |
| `2040b15` | Dec 12 | Structured logging and request correlation |
| `cc951d7` | Dec 13 | Dependency readiness checks |
| `d435a3f` | Dec 17 | Qdrant host and performance-log hygiene |
| `4cbfd64` | Dec 18 | Preserve full 30-case answer-quality baseline |
| `de89f73` | Dec 19 | Frontend foundation and application shell |
| `dbbe409` | Dec 20 | Document listing, detail APIs and backend validation |
| `b677e9b` | Dec 21 | Typed frontend API integration |
| `ca550bc` | Dec 22 | Interactive Knowledge Sources workspace |
| `8c942d3` | Dec 22 | Typed question-answering API integration |
| `35d3d41` | Dec 23 | Evidence-first AI Assistant |
| `d25fb8a` | Dec 24 | Read-only evaluation analytics API |
| `9f22759` | Dec 25 | Evaluation Analytics workspace |
| `3e0698a` | Dec 26 | System Health and Observability workspace |

All dates in this table are in 2026.

### Next implementation: Settings workspace

Milestone 3.21.7 will complete the planned core frontend workspaces through application preferences, non-sensitive configuration visibility and appropriate environment information. Protected backend configuration and provider credentials will remain server-side.

Broader integration validation, security, deployment, scalability and operational readiness remain subsequent engineering work. Completion of the current MVP milestones does not imply that these requirements have been satisfied.

## Development workflow

1. Agree on design and contracts before implementation.
2. Implement one focused engineering stage at a time.
3. Add unit and integration tests for success and failure modes.
4. Run focused tests, the related regression suite and Ruff for backend changes.
5. For frontend changes, run lint, TypeScript, browser tests and production build checks as appropriate.
6. Evaluate retrieval and answer quality before changing defaults; preserve prior reports.
7. Keep files containing credentials, dependencies, generated build artifacts and local performance logs out of Git.
8. Review the staged diff before committing; update this root README and the frontend engineering guide when behavior, architecture, configuration or validation materially changes.

The project is developed and maintained by Clifford Ojuka as an AI engineering portfolio project. The emphasis is reproducible engineering, measurable quality, transparent limitations and incremental delivery.
