# Architecture and operations

Detailed implementation reference for KIP. Configuration and commands are relative to the repository root unless noted. Historical observations are retained with their original context.

[Platform guide](../README.md) · [Frontend guide](../frontend/README.md) · [Evaluation and benchmarks](evaluation-and-benchmarks.md) · [Engineering history](engineering-history.md)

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
| Frontend | Responsive Next.js workspace, typed API integration, knowledge-source management, grounded question answering, historical evaluation analytics, live system health and persistent browser-local preferences |

## System architecture

### High-level architecture

```mermaid
flowchart TB
    UI["Next.js workspace<br/>Documents, Assistant, Analytics, System Health, Settings"]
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

The frontend communicates with FastAPI through explicit typed same-origin gateway routes. Knowledge Sources and the AI Assistant consume live application data. Evaluation Analytics reads validated historical reports, while System Health independently observes API liveness and storage readiness. Settings stores browser-local preferences and verifies public platform metadata on demand. Live question answering requires indexed evidence and valid generation-provider configuration.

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

Backend dependency ranges are maintained in [requirements.txt](../requirements.txt) and [requirements-dev.txt](../requirements-dev.txt). Frontend packages and resolved versions are maintained in [frontend/package.json](../frontend/package.json) and [frontend/package-lock.json](../frontend/package-lock.json).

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

The table records the defaults declared by `RetrievalPipelineConfig` in [app/retrieval/pipeline.py](../app/retrieval/pipeline.py) at the documentation baseline. Experimental reports can record different configurations.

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

Provider implementation: [app/generation/providers/openai.py](../app/generation/providers/openai.py). Configuration and lifecycle: [app/generation/dependencies.py](../app/generation/dependencies.py).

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

## Reliability and observability

Milestone 3.20 added operational visibility and failure handling to the backend without coupling those responsibilities to a particular frontend.

### Error handling

The application explicitly distinguishes input validation, duplicate content, processing failure, indexing failure, unavailable provider, RAG-stage failure and unexpected internal errors. It returns safe public messages for server failures and logs controlled diagnostic metadata.

Document indexing can fail independently of extraction and chunk persistence. Retrying indexing avoids unnecessary document re-upload when the processed document remains available. The error contract is described in the API reference.

### Structured JSON logging and correlation

[app/core/logging.py](../app/core/logging.py) configures structured events with a controlled allowlist of extra fields. Events cover startup/shutdown, document-processing and indexing failures, RAG completion/failure and dependency readiness.

[app/core/request_context.py](../app/core/request_context.py) validates incoming `X-Correlation-ID` values and generates a replacement when missing or invalid. IDs may contain ASCII letters, digits, periods, underscores, colons and hyphens, up to 128 characters. The response contains the effective ID, enabling request-to-log correlation; per-request context is reset after completion.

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

The frontend is a separate Next.js application in [frontend/](../frontend/). Milestones 3.21.1-3.21.3 establish the application shell, typed API integration and interactive Knowledge Sources workspace. Milestones 3.21.4-3.21.7 add the integrated AI Assistant, Evaluation Analytics, System Health and Settings workspaces.

| Route | Intended capability | Current state |
|---|---|---|
| `/` | Workspace overview | Navigation and overview implemented |
| `/documents` | Knowledge-source library and upload | Live listing, pagination, details, uploads and indexing recovery implemented |
| `/assistant` | AI question answering and evidence inspection | Integrated scoped questions, grounded responses, abstention and citation inspection |
| `/analytics` | Historical evaluation metrics | Nine registered reports; metric comparisons, case inspection and methodology |
| `/admin/health` | Service health and readiness | Live independent health checks, refresh controls and diagnostics |
| `/settings` | Appearance and application preferences | Persistent workspace preferences, synchronized appearance and on-demand platform metadata verification |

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

- Live document listing and configurable server-side pagination (10, 20 or 50 documents), with desktop tables and responsive mobile document cards.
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

### Settings

Settings completes the planned core frontend workspace scope.

- Light, dark and system appearance modes share the existing `next-themes` provider and header control.
- Versioned browser-local workspace preferences support 10, 20 or 50 documents per page and optional 60-second System Health refresh.
- A validated preference store supports deterministic hydration, cross-tab synchronization and an in-memory fallback when browser storage is unavailable.
- Changing document page size resets pagination without remounting the workspace or closing active dialogs. The System Health refresh control and Settings share the same preference.
- On-demand platform verification reuses `GET /api/kip/health` to display validated service name, runtime environment and UTC observation time. Failed checks do not present stale metadata as verified.
- Restore defaults resets document page size to 10 and disables automatic health refresh without changing appearance or stored documents.

Preferences are scoped to the browser origin rather than a user account. Settings does not modify server-side retrieval or model configuration, expose provider credentials or private backend origins, or perform automatic health polling.

The December 19 shell validation remains the historical baseline. The December 22 Knowledge Sources validation passed 67 automated frontend tests, 13 production smoke checks, production browser smoke testing and a production build with 9/9 static pages generated. By December 26, the frontend regression suite had grown to 346 passing tests, with all six application routes and the production health gateway validated. On December 28, the Settings milestone added 34 regression tests, bringing the frontend total to 380 passing tests, and validated all six production routes and five Settings-related API requests. See [frontend/README.md](../frontend/README.md) for detailed frontend architecture, acceptance evidence, commands and Windows build troubleshooting.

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

See [frontend/README.md](../frontend/README.md) for frontend-specific configuration and troubleshooting.

## Configuration

The backend uses Pydantic Settings, the `KIP_` prefix and a local `.env` file. The authoritative configuration is [app/core/config.py](../app/core/config.py) and [.env.example](../.env.example). The following table summarizes the audited configuration template, omitting credentials.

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
| Client integration | Documents, Assistant, Analytics, System Health and Settings are integrated for the MVP scope; broader security and automated browser end-to-end validation remain future work |
| Deployment | Local Docker services; pinned immutable images, TLS, secret management, rate limits, resource controls and recovery procedures remain to be finalized |

Review log retention, redact sensitive data, and use approved credentials and isolated development databases. The frontend should not receive the server-side OpenAI API key. Before deploying to multi-organization environments, enforce document scope server-side; the current optional document filter is not an authorization mechanism.

Use only synthetic or public documents for development and benchmarking. Do not upload confidential customer, financial, employee or regulated data into an environment that has not been appropriately secured and approved.

## Frontend engineering reference

The following sections preserve the detailed frontend implementation reference.

### Architecture

The frontend is a standalone Next.js application within the KIP repository. Its typed API integration layer communicates with FastAPI through explicit same-origin Next.js rewrites.

```mermaid
flowchart TD
    DOC["Knowledge Sources"]
    CHAT["AI Assistant"]
    EVAL["Evaluation Analytics"]
    HEALTH["System Health"]
    SETTINGS["Settings"]
    PREFS["Shared workspace preferences"]
    STORAGE[("Browser local storage")]
    QUERY["Server-state and request management"]
    API["Typed API client and runtime decoders"]
    GATEWAY["Next.js gateway: /api/kip/*"]
    BACKEND["FastAPI backend"]
    PG[("PostgreSQL")]
    QDRANT[("Qdrant")]
    LLM["Generation provider"]
    REPORTS[("Historical evaluation artifacts")]

    DOC --> QUERY
    CHAT --> QUERY
    EVAL --> QUERY
    HEALTH --> QUERY
    SETTINGS --> QUERY
    SETTINGS --> PREFS
    DOC --> PREFS
    HEALTH --> PREFS
    PREFS <--> STORAGE
    QUERY --> API
    API --> GATEWAY
    GATEWAY --> BACKEND
    BACKEND --> PG
    BACKEND --> QDRANT
    BACKEND --> LLM
    BACKEND --> REPORTS
```

Business logic, document processing, retrieval, generation, citation validation, report validation and persistence remain backend responsibilities. The frontend handles interaction, runtime response decoding, server-state management and presentation.

### Technology Stack

| Technology | Responsibility |
|---|---|
| Next.js 16.5.3 | Application framework and routing |
| React 19.3.1 | User interface |
| TypeScript | Static type safety |
| Tailwind CSS v4 | Styling and design tokens |
| shadcn/ui | Reusable UI components |
| Base UI | Accessible component primitives |
| TanStack Query | Server-state management, caching and mutations |
| next-themes | Appearance and theme management |
| Lucide React | Application icons |
| ESLint | Static code analysis |
| Turbopack | Application bundling |

### Current Capabilities

- Responsive desktop, tablet, and mobile application shell.
- Collapsible desktop sidebar.
- Mobile navigation drawer.
- Route-aware navigation and workspace headers.
- Light, dark, and system appearance modes.
- Theme preference persistence.
- Versioned browser-local workspace preferences with cross-tab synchronization.
- Shared application providers.
- Reusable page headers and content layouts.
- Accessible navigation and keyboard interactions.
- Production compilation and static prerendering.

The typed frontend integration foundation includes:

- Same-origin API gateway through explicit Next.js rewrites.
- Typed document list, detail, upload and indexing-retry operations.
- Typed question-answering requests and grounded response contracts.
- Validated evaluation report catalogs and distinct metric-family detail contracts.
- Independent liveness and readiness observations with HTTP metadata.
- Runtime response validation and public-field selection.
- Structured API errors and correlation ID propagation.
- HTTP validation-error extraction without exposing raw inputs.
- Request cancellation and multipart upload support.
- Pagination-aware query keys and cached document responses.
- Selective retries for transient query errors.
- Mutation-driven cache invalidation without automatic mutation retries.

The Knowledge Sources workspace is connected to the validated document API and query hooks.

Implemented document features:

- Live document library with configurable server-side pagination (10, 20 or 50 documents) and manual refresh.
- Responsive document tables and mobile cards with bounded filename wrapping.
- Independent processing and indexing badges.
- Document detail sheet with extraction metadata, file information, document ID and UTC timestamps.
- Upload sheet for PDF and TXT documents, with client-side validation and backend-authoritative content checks.
- Upload submission protection, duplicate conflict feedback and partial-success reporting when indexing fails.
- Contextual Index document and Retry indexing actions for eligible processed documents.
- Indexing progress, success and failure feedback, including request IDs when available.
- Automatic query invalidation following uploads and indexing operations.
- Loading skeletons, empty-library feedback and recoverable API error states.

#### AI Assistant

- Live integration with the public question-answering API.
- Corpus-wide and document-scoped questions.
- Grounded answer presentation and evidence citation inspection.
- Explicit insufficient-evidence responses.
- Validated response contracts, request feedback and safe API errors.

Persistent conversation history, generation streaming and a public clarification response status are not implemented.

#### Evaluation Analytics

- Nine registered historical reports: five answer-quality, three chunk-ranking and one evidence-retrieval report.
- Report selection, refresh, dataset metadata and source provenance.
- Answer-quality indicators, category results and operational measurements.
- Ranking performance comparisons, chunking-invariant evidence comparisons and retrieval latency tables.
- Evaluation case searching, filtering, pagination and diagnostic inspection.
- Expandable methodology, metric definitions and recorded configuration.
- Explicit full-dataset and focused-subset coverage labels.
- Distinction between measured zero values and unavailable measurements.

The dashboard displays historical evaluation artifacts, not live usage telemetry. Deterministic quality metrics do not establish semantic correctness or faithfulness.

#### System Health and Observability

- Independent API liveness and dependency readiness checks.
- Separately reported PostgreSQL and Qdrant status.
- Manual refresh and optional 60-second polling while the tab is active.
- A bounded 30-second request deadline and cancellation-aware observation handling.
- Validated degraded readiness responses, including HTTP 503.
- Unknown statuses for unverified or malformed observations.
- HTTP status, gateway request latency, UTC timestamps, and correlation IDs.
- Safe failure notifications and recovery without reloading the application.

The workspace does not measure OpenAI availability, infrastructure resource utilization, distributed traces or historical uptime.

#### Settings

- Light, dark and system appearance controls synchronized with the existing header theme selector.
- Document page-size preference (10, 20 or 50), with pagination reset when the selected size changes and no unnecessary default-size request during hydration.
- Optional 60-second System Health refresh preference shared bidirectionally with the health workspace.
- On-demand backend connection verification, with validated service name, runtime environment and UTC verification time.
- Safe unchecked, checking, verified and unverified states. A failed check does not display stale service metadata as verified.
- Restore defaults (10 documents per page and automatic health refresh disabled) without changing theme or stored documents.

Workspace preferences are stored under the browser-local key `kip-workspace-preferences` with schema version 1. The theme remains separately managed by `next-themes` under `kip-theme`. Preferences are validated, use a deterministic server-rendering snapshot, synchronize across same-origin tabs through storage events, and fall back to in-memory behavior in the current tab when local storage is unavailable.

These preferences are per browser origin, not user-account settings. The Settings workspace uses the existing liveness endpoint through `/api/kip/health` only when requested; it does not poll or expose any protected backend configuration. Detailed dependency diagnostics remain in System Health.

### Application Routes

| Route | Purpose |
|---|---|
| `/` | Workspace overview |
| `/documents` | Live knowledge-source library, details, uploads and indexing recovery |
| `/assistant` | Evidence-first AI assistant |
| `/analytics` | Historical answer-quality, chunk-ranking and evidence evaluation |
| `/admin/health` | System health and readiness |
| `/settings` | Appearance, persistent workspace preferences and read-only platform verification |

### Project Structure

```text
frontend/
├── src/
│   ├── app/
│   │   ├── (workspace)/
│   │   │   ├── admin/health/
│   │   │   ├── analytics/
│   │   │   ├── assistant/
│   │   │   ├── documents/
│   │   │   ├── settings/
│   │   │   ├── layout.tsx
│   │   │   └── page.tsx
│   │   ├── globals.css
│   │   └── layout.tsx
│   ├── components/
│   │   ├── analytics/
│   │   ├── assistant/
│   │   ├── health/
│   │   │   └── system-health-workspace.tsx
│   │   ├── documents/
│   │   │   ├── document-detail-sheet.tsx
│   │   │   ├── document-list.tsx
│   │   │   ├── document-pagination.tsx
│   │   │   ├── document-status-badge.tsx
│   │   │   ├── document-upload-sheet.tsx
│   │   │   └── documents-workspace.tsx
│   │   ├── settings/
│   │   ├── ui/
│   │   ├── app-header.tsx
│   │   ├── app-sidebar.tsx
│   │   ├── page-content.tsx
│   │   ├── page-header.tsx
│   │   ├── providers.tsx
│   │   └── theme-switcher.tsx
│   ├── hooks/
│   │   ├── use-documents.ts
│   │   ├── use-platform-information.ts
│   │   ├── use-workspace-preferences.ts
│   │   ├── use-system-health.ts
│   │   └── use-mobile.ts
│   └── lib/
│       ├── api/
│       │   ├── contracts/     # Document, question, analytics and health contracts
│       │   ├── decoders/      # Runtime public response validation
│       │   ├── client.ts
│       │   ├── documents.ts
│       │   ├── analytics.ts
│       │   ├── health.ts
│       │   └── ...            # Question-answering integration
│       ├── analytics/
│       ├── assistant/
│       ├── health/
│       │   ├── health-observation.ts
│       │   └── health-presentation.ts
│       ├── documents/
│       │   ├── formatting.ts
│       │   ├── indexing-action.ts
│       │   └── upload-validation.ts
│       ├── preferences/
│       ├── settings/
│       ├── queries/
│       │   └── documents.ts
│       └── utils.ts
├── tests/
│   ├── api-client.test.mjs
│   ├── document-decoders.test.mjs
│   ├── document-formatting.test.mjs
│   ├── document-indexing-action.test.mjs
│   ├── document-queries.test.mjs
│   ├── document-upload-validation.test.mjs
│   ├── documents-api.test.mjs
│   ├── browser-preference-storage.test.mjs
│   ├── platform-information.test.mjs
│   ├── workspace-preferences.test.mjs
│   ├── health-api.test.mjs
│   ├── health-observation.test.mjs
│   ├── health-presentation.test.mjs
│   └── ...                   # Assistant and analytics regression tests
├── AGENTS.md
├── components.json
├── eslint.config.mjs
├── next.config.ts
├── package.json
├── package-lock.json
└── tsconfig.json
```

### Prerequisites

- Node.js 24 recommended for the complete workflow, including native TypeScript execution in automated tests.
- npm.
- Git.

The frontend baseline was validated using Node.js 24.24.0 and npm 10.1.0.

### Installation

From the repository root:

```powershell
Set-Location .\frontend
npm ci
```

Use `npm ci` to install dependencies from the committed lockfile.

### Backend Connectivity

The frontend communicates with FastAPI using relative API paths handled by Next.js.

The default backend origin is:

```text
http://127.0.0.1:8000
```

To override it, create an optional `frontend/.env.local` file:

```dotenv
KIP_API_BASE_URL=http://127.0.0.1:8000
```

The configuration accepts an HTTP or HTTPS origin without credentials, a non-root path, query parameters or a fragment. Keep this configuration server-side and do not commit local environment files.

Restart the development server after configuration changes. Rebuild the production application when changing the backend rewrite destination.

#### API gateway routes

| Frontend gateway | Backend endpoint | Method |
|---|---|---|
| `/api/kip/documents` | `/documents` | GET, POST |
| `/api/kip/documents/{documentId}` | `/documents/{document_id}` | GET |
| `/api/kip/documents/{documentId}/index` | `/documents/{document_id}/index` | POST |
| `/api/kip/questions/ask` | `/questions/ask` | POST |
| `/api/kip/analytics/reports` | `/analytics/reports` | GET |
| `/api/kip/analytics/reports/{reportId}` | `/analytics/reports/{report_id}` | GET |
| `/api/kip/health` | `/health` | GET |
| `/api/kip/health/ready` | `/health/ready` | GET |

The same-origin gateway avoids requiring direct cross-origin browser requests. It is a connectivity mechanism, not an authentication or authorization boundary.

#### Server-state management

Document list and detail queries use normalized query keys, a 30-second stale time and selective transient-error retries. Pagination retains previous page data during transitions.

Upload and indexing-retry mutations do not retry automatically. They invalidate affected list and detail queries after settlement so the frontend can recover authoritative backend state.

Evaluation report data is decoded against its metric family before presentation. Health checks use independent TanStack Query observations. Automatic retries are disabled, refresh is guarded against overlapping manual submissions, and polling is opt-in. Valid degraded readiness responses are decoded as observations; ordinary API error handling remains unchanged for other requests.

### Development

Keep PostgreSQL and Qdrant available before starting the backend.

In a dedicated PowerShell terminal, from the repository root with the Python virtual environment activated:

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a separate terminal, from the frontend directory:

```powershell
node .\node_modules\next\dist\bin\next dev --hostname=127.0.0.1 --port=3000
```

Open http://127.0.0.1:3000 in a browser.

Verify backend readiness and gateway connectivity:

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/health/ready"
Invoke-RestMethod -Uri "http://127.0.0.1:3000/api/kip/health/ready"
Invoke-RestMethod -Uri "http://127.0.0.1:3000/api/kip/documents?limit=5&offset=0"
Invoke-RestMethod -Uri "http://127.0.0.1:3000/api/kip/analytics/reports"
```

Both application servers must remain running for live integration checks.

### Code Validation

Run ESLint:

```powershell
npm run lint
```

Run TypeScript validation:

```powershell
npx tsc --noEmit
```

Run frontend automated tests:

```powershell
npm test
```

The test suite uses the Node.js test runner and native TypeScript execution. Coverage includes API transport, runtime response decoding, error classification, document handling, question-answering contracts, evaluation analytics, health observation deadlines and cancellation, presentation logic, workspace preference validation, browser storage synchronization and platform metadata projection.

The latest full regression run on December 28 passed 380 tests with zero failures or skipped tests.

### Production Build

Stop the development server before building.

```powershell
npm run build
```

The production configuration uses Turbopack with Cache Components and Partial Prefetching enabled.

Start the compiled application:

```powershell
node .\node_modules\next\dist\bin\next start --hostname=127.0.0.1 --port=3001
```

Open `http://127.0.0.1:3001`.

Direct Next.js CLI invocation avoids npm argument-forwarding problems observed in Windows PowerShell. The backend origin must be correctly configured during the build. Rebuild when changing the rewrite destination, and keep the real backend available for live acceptance checks.

A local production build does not replace hosted deployment, authentication, security review or load testing.

### Windows Path Casing

On Windows, use the canonical filesystem path when opening the repository and running frontend commands.

A production prerendering failure involving invalid React hook calls was reproduced in both the application and a minimal diagnostic application. Module resolution diagnostics revealed inconsistent directory casing.

Canonical path normalization followed by a clean production build resolved the failure without changing application dependencies or framework configuration.

Inspect the canonical working directory:

```powershell
node -e "const fs = require('node:fs'); const cwd = process.cwd(); const canonical = fs.realpathSync.native(cwd); console.log({ cwd, canonical, exactMatch: cwd === canonical });"
```

If the paths differ, stop the frontend server, normalize the working directory, and rebuild:

```powershell
$canonicalPath = node -p "require('node:fs').realpathSync.native(process.cwd())"

Set-Location -LiteralPath $env:USERPROFILE
Set-Location -LiteralPath $canonicalPath

if (Test-Path -LiteralPath ".\.next") {
    Remove-Item -LiteralPath ".\.next" -Recurse -Force
}

npm run build
```

Run these commands from the frontend directory.

### Engineering Principles

- Preserve the existing backend architecture.
- Maintain clear server and client component boundaries.
- Use reusable components and centralized design tokens.
- Prefer accessible, responsive interfaces.
- Derive API contracts from the backend OpenAPI specification.
- Avoid fabricated metrics and placeholder backend responses.
- Keep generated files, dependencies, and secrets out of version control.
- Validate changes incrementally before committing.

Consult `AGENTS.md` and the installed Next.js documentation before introducing framework-specific changes.
