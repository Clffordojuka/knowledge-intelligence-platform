# Knowledge Intelligence Platform (KIP)

A modular, evaluation-driven Retrieval-Augmented Generation (RAG)
platform for asking natural-language questions over organizational
documents and receiving answers grounded in traceable source passages.

> **Project status:** The document-ingestion, hybrid-retrieval,
> context-management, evaluation, provider-independent generation
> contracts, citation validation, RAG orchestration, and FastAPI
> question endpoint foundations are implemented. A concrete LLM provider
> has **not** yet been configured. Consequently, the question-answering
> API is integrated, but real generated answers are not available until
> the next milestone connects a provider.

------------------------------------------------------------------------

## Table of contents

-   [Overview](#overview)
-   [Problem and design goals](#problem-and-design-goals)
-   [Current capabilities](#current-capabilities)
-   [Architecture](#architecture)
-   [End-to-end workflows](#end-to-end-workflows)
-   [Technology stack](#technology-stack)
-   [Repository structure](#repository-structure)
-   [Getting started](#getting-started)
-   [Configuration](#configuration)
-   [Database and document lifecycle](#database-and-document-lifecycle)
-   [Retrieval design](#retrieval-design)
-   [Context management](#context-management)
-   [Evaluation and engineering
    decisions](#evaluation-and-engineering-decisions)
-   [API overview](#api-overview)
-   [Testing and code quality](#testing-and-code-quality)
-   [Security and operational
    considerations](#security-and-operational-considerations)
-   [Roadmap](#roadmap)
-   [Current limitations](#current-limitations)

------------------------------------------------------------------------

## Overview

Organizations often store important operational knowledge in PDFs,
policies, standard operating procedures, compliance documents, and
internal manuals. Finding the right passage across these materials can
be slow, and conventional keyword search may miss relevant passages when
users phrase questions differently from the source documents.

KIP is being built to address this problem. It ingests documents,
extracts and chunks their text, indexes passages for semantic and
lexical retrieval, combines retrieval signals, assembles a bounded
evidence context, and prepares that evidence for grounded answer
generation with source citations.

The initial product hypothesis is an internal knowledge assistant for
document-heavy organizations, including financial institutions.
Potential use cases include finding credit-policy requirements, locating
operational procedures, and retrieving relevant compliance guidance. The
system is intended to support human decision-making, not replace
professional judgment or act as an autonomous compliance authority.

## Problem and design goals

The project follows these engineering principles:

1.  **Ground answers in source evidence.** Generated answers should be
    supported by retrieved passages and expose their provenance.
2.  **Separate retrieval from generation.** Retrieval quality must be
    measurable independently of an LLM's writing quality.
3.  **Use complementary search methods.** Semantic retrieval handles
    conceptual similarity; BM25 supports exact terms and identifiers.
4.  **Preserve provenance.** Documents, chunks, sections, pages, and
    citation references should remain traceable through the pipeline.
5.  **Control context size.** Remove redundant overlap and enforce a
    global context budget before generation.
6.  **Keep provider integration replaceable.** The generation layer uses
    a provider-independent interface.
7.  **Build incrementally and test boundaries.** Each subsystem has
    focused unit or integration tests.
8.  **Avoid premature enterprise complexity.** The current
    implementation is an MVP foundation; production-grade identity,
    tenant isolation, background workers, and operational controls
    remain future work.

------------------------------------------------------------------------

## Current capabilities

### Implemented

-   FastAPI application foundation and health endpoint.
-   Docker Compose services for PostgreSQL and Qdrant.
-   Environment-based application settings.
-   SQLAlchemy models and Alembic migrations for documents and chunks.
-   PDF and UTF-8 text document ingestion.
-   File validation, SHA-256 duplicate detection, safe file persistence,
    and processing status tracking.
-   PDF/text extraction with page provenance where available.
-   Text cleaning and configurable character-based chunking.
-   Experimental section-aware chunking with section-title metadata.
-   Sentence Transformer embeddings using `BAAI/bge-small-en-v1.5` (384
    dimensions).
-   Qdrant vector indexing with document and chunk metadata.
-   PostgreSQL-backed BM25 lexical retrieval.
-   Semantic retrieval, Reciprocal Rank Fusion (RRF), hybrid retrieval,
    and optional cross-encoder reranking.
-   Optional adjacent-chunk context expansion.
-   Deduplicated context assembly with a global character budget.
-   Retrieval benchmark datasets and separate evaluation reports.
-   Provider-independent generation request/output contracts.
-   Grounded prompt construction.
-   Citation bundle construction and citation-ID validation.
-   End-to-end RAG service orchestration.
-   FastAPI question endpoint and integration tests.
-   Unit, integration, and linting test configuration.

### Not yet implemented

-   A concrete hosted or local LLM provider adapter.
-   Live structured-output generation against a provider.
-   A user-facing Streamlit interface.
-   Authentication, authorization, document-level access control, and
    tenant isolation.
-   Durable background processing for ingestion and indexing.
-   Production monitoring, deployment hardening, and load testing.

------------------------------------------------------------------------

## Architecture

### High-level system architecture

``` mermaid
flowchart TB
    U[User / Client] --> API[FastAPI]
    API --> ING[Document Ingestion]
    API --> QA[Question Answering Endpoint]

    ING --> VAL[File Validation and Storage]
    VAL --> EXT[PDF / TXT Extraction]
    EXT --> CLEAN[Text Cleaning]
    CLEAN --> CHUNK[Chunking]
    CHUNK --> PG[(PostgreSQL)]
    CHUNK --> EMB[Embedding Service]
    EMB --> QD[(Qdrant Vector Store)]

    QA --> RET[Retrieval Pipeline]
    RET --> SEM[Semantic Search]
    RET --> BM[BM25 Search]
    SEM --> FUS[Reciprocal Rank Fusion]
    BM --> FUS
    FUS --> RR[Optional Cross-Encoder Reranking]
    RR --> EXP[Optional Context Expansion]
    EXP --> ASM[Deduplicated Context Assembly]
    ASM --> CIT[Citation Bundle]
    CIT --> GEN[Generation Service Interface]
    GEN -. provider adapter to be added .-> LLM[LLM Provider]
    LLM --> CV[Generation and Citation Validation]
    CV --> RESP[Structured Answer Response]
    RESP --> API
```

The diagram shows the intended complete request path. The provider
adapter and live LLM call are the remaining integration step; the
current application uses an unconfigured provider placeholder that
reports provider unavailability.

### Storage responsibilities

``` mermaid
flowchart LR
    DOC[Uploaded document] --> META[PostgreSQL]
    DOC --> FILE[Local document storage]
    META --> CHUNKS[Chunk records]
    CHUNKS --> IDS[Stable document and chunk UUIDs]
    IDS --> VECTOR[Qdrant points]
    CHUNKS --> LEX[BM25 corpus at query time]
    VECTOR --> SEM[Semantic candidates]
    LEX --> KEY[Lexical candidates]
    SEM --> RRF[Hybrid fusion]
    KEY --> RRF
```

-   **PostgreSQL** is the canonical relational store for document
    metadata, processing/indexing state, chunk text, and provenance.
-   **Qdrant** stores embedding vectors and searchable payload metadata
    for semantic retrieval.
-   **Local file storage** holds uploaded source files in the current
    development implementation.
-   **BM25** currently builds its lexical corpus from eligible
    PostgreSQL chunk records at query time.

PostgreSQL and Qdrant share stable document and chunk identifiers. This
allows retrieved vector points to be associated with canonical
relational records and source provenance.

------------------------------------------------------------------------

## End-to-end workflows

### 1. Document ingestion and indexing

``` mermaid
flowchart TD
    A[Upload PDF or TXT] --> B{Validate file}
    B -- Invalid --> X[Return validation error]
    B -- Valid --> C[Calculate SHA-256]
    C --> D{Duplicate content?}
    D -- Yes --> Y[Return duplicate response]
    D -- No --> E[Persist source file]
    E --> F[Create document record: pending]
    F --> G[Extract text and page information]
    G --> H[Clean extracted text]
    H --> I[Split into chunks]
    I --> J[Persist chunks and metadata]
    J --> K[Set document processing status: completed]
    K --> L[Build enriched embedding text]
    L --> M[Generate embeddings]
    M --> N[Upsert points into Qdrant]
    N --> O[Set indexing status: completed]
    G -. extraction failure .-> P[Mark processing failed]
    M -. indexing failure .-> Q[Mark indexing failed]
```

The ingestion implementation validates supported file types and content,
enforces upload-size constraints, detects duplicate file content by
SHA-256, and writes files using a temporary-file/atomic-replacement
approach. PDF extraction preserves page numbers. TXT extraction uses
strict UTF-8 handling (including UTF-8 BOM support).

Processing and indexing are tracked separately:

-   `status` describes document extraction and chunk persistence.
-   `indexing_status` describes vector-indexing progress.

This separation allows a document to be successfully processed even if
vector indexing subsequently fails and needs to be retried.

### 2. Question answering and retrieval

``` mermaid
flowchart TD
    A[Question and optional document filter] --> B[Hybrid retrieval orchestration]
    B --> C[Semantic search in Qdrant]
    B --> D[BM25 search in PostgreSQL]
    C --> E[Reciprocal Rank Fusion]
    D --> E
    E --> F{Reranking enabled?}
    F -- Yes --> G[Cross-encoder reranking]
    F -- No --> H[Keep fused ranking]
    G --> I[Optional adjacent-context expansion]
    H --> I
    I --> J[Deduplicate overlap and assemble context]
    J --> K{Evidence available?}
    K -- No --> L[Insufficient-evidence response]
    K -- Yes --> M[Build citation bundle]
    M --> N[Build grounded generation request]
    N --> O[Generation provider]
    O --> P[Validate citation IDs and output]
    P --> R[Structured answer with citations]
```

The retrieval pipeline can filter by one document or a set of documents.
It combines semantic and lexical candidates using RRF, optionally
reranks the fused results, optionally expands retrieved passages with
neighboring chunks, and assembles a deduplicated evidence context
subject to a global character limit.

If no usable evidence is retrieved, the RAG service can return an
insufficient-evidence response without invoking generation.

### 3. Evidence and citation flow

``` mermaid
flowchart LR
    A[Assembled context source] --> B[Assign citation ID: C1, C2, ...]
    B --> C[Generation evidence]
    B --> D[Citation metadata]
    C --> E[LLM output references citation IDs]
    D --> F[Available citation registry]
    E --> G[Validate referenced IDs]
    F --> G
    G --> H[Return only validated citations]
```

Each citation is associated with source metadata including document ID,
filename, optional section title, page range, chunk IDs, and the exact
evidence text included in the assembled context. The model is expected
to return citation IDs, not invent document metadata. The application
validates those IDs against the citation registry before returning the
response.

------------------------------------------------------------------------

## Technology stack

  Area                  Technology
  --------------------- ----------------------------------------
  Language              Python 3.11
  API                   FastAPI, Uvicorn
  Configuration         Pydantic Settings, python-dotenv
  Relational database   PostgreSQL 16
  ORM and migrations    SQLAlchemy 2, Alembic
  Database driver       psycopg 3
  Vector database       Qdrant
  Embeddings            Sentence Transformers
  Embedding model       `BAAI/bge-small-en-v1.5`
  Lexical retrieval     `rank-bm25`
  Hybrid fusion         Reciprocal Rank Fusion (RRF)
  Optional reranking    `cross-encoder/ms-marco-MiniLM-L-6-v2`
  Document extraction   pypdf, Python text handling
  Testing               pytest, HTTPX
  Linting               Ruff
  Local services        Docker Compose

------------------------------------------------------------------------

## Repository structure

The repository is organized by responsibility. The tree below describes
the main project areas; individual modules may evolve as implementation
continues.

``` text
knowledge-intelligence-platform/
├── app/
│   ├── api/
│   │   ├── routes/
│   │   │   ├── documents.py
│   │   │   └── questions.py
│   │   ├── schemas/
│   │   │   └── questions.py
│   │   └── dependencies.py
│   ├── core/
│   │   └── config.py
│   ├── database/
│   │   ├── base.py
│   │   ├── models.py
│   │   ├── session.py
│   │   └── dependencies.py
│   ├── ingestion/
│   │   ├── extractors/
│   │   ├── services/
│   │   └── chunking/
│   ├── retrieval/
│   │   ├── semantic_search.py
│   │   ├── bm25_search.py
│   │   ├── fusion.py
│   │   ├── context_expansion.py
│   │   ├── context_assembly.py
│   │   └── pipeline.py
│   ├── vector_store/
│   │   └── indexing.py
│   ├── generation/
│   │   ├── base.py
│   │   ├── dependencies.py
│   │   ├── schemas.py
│   │   ├── service.py
│   │   ├── prompts.py
│   │   ├── citations.py
│   │   └── rag_service.py
│   ├── evaluation/
│   └── main.py
├── alembic/
│   └── versions/
├── data/
│   ├── raw/
│   ├── processed/
│   └── evaluation/
├── docs/
├── scripts/
├── tests/
│   ├── unit/
│   └── integration/
├── .env.example
├── .gitignore
├── alembic.ini
├── docker-compose.yml
├── pyproject.toml
├── requirements.txt
└── requirements-dev.txt
```

------------------------------------------------------------------------

## Getting started

### Prerequisites

-   Python 3.11
-   Docker Desktop with Docker Compose
-   Git
-   A local working copy of this repository

### 1. Clone the repository

``` bash
git clone <your-repository-url>
cd knowledge-intelligence-platform
```

Replace `<your-repository-url>` with the repository's actual remote URL.

### 2. Create and activate a virtual environment

Windows PowerShell:

``` powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

macOS/Linux:

``` bash
python3.11 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

``` bash
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
```

### 4. Configure environment variables

Copy `.env.example` to `.env` and set local values appropriate to your
environment.

Windows PowerShell:

``` powershell
Copy-Item .env.example .env
```

macOS/Linux:

``` bash
cp .env.example .env
```

Do not commit `.env`. The repository's `.gitignore` excludes environment
files while allowing `.env.example` to be tracked.

### 5. Start PostgreSQL and Qdrant

``` bash
docker compose up -d
docker compose ps
```

The current Compose configuration binds the development database ports
to localhost:

-   PostgreSQL: `127.0.0.1:5432`
-   Qdrant HTTP: `127.0.0.1:6333`

### 6. Apply database migrations

``` bash
alembic upgrade head
alembic current
```

The database schema is managed through Alembic. Do not edit migrations
that have already been applied to shared or persistent databases; create
a new forward migration for schema changes.

### 7. Start the API

``` bash
python -m uvicorn app.main:app --reload
```

The API's interactive documentation is normally available at:

-   `http://127.0.0.1:8000/docs`
-   `http://127.0.0.1:8000/redoc`

The health endpoint is available at `GET /health`.

> **Note:** Exact environment variable values and any additional
> deployment-specific settings should be taken from the current
> `.env.example` and `app/core/config.py`. The examples in this README
> do not replace those source-of-truth files.

------------------------------------------------------------------------

## Configuration

The application uses Pydantic Settings and environment-based
configuration. The implemented configuration areas include:

-   Application name, environment, and debug mode.
-   PostgreSQL connection settings.
-   Qdrant connection settings.
-   Embedding model name, batch size, and expected vector dimension.
-   Reranker configuration.
-   Upload size and storage settings.

The embedding configuration used during development includes:

``` dotenv
KIP_EMBEDDING_MODEL_NAME=BAAI/bge-small-en-v1.5
KIP_EMBEDDING_BATCH_SIZE=32
KIP_EMBEDDING_DIMENSION=384
```

Use `.env.example` as the authoritative list of supported environment
variables. Do not place real API keys, passwords, or production
credentials in source control.

------------------------------------------------------------------------

## Database and document lifecycle

The relational data model centers on two records:

### Document

A document record tracks:

-   UUID and original filename.
-   Content type and file size.
-   SHA-256 content hash.
-   Storage path.
-   Processing status and indexing status.
-   Page count and extracted character count.
-   Processing error details.
-   Creation and update timestamps.

### Chunk

A chunk record tracks:

-   UUID and parent document UUID.
-   Chunk index within the document.
-   Extracted chunk content.
-   Optional section title.
-   Page start and end where available.
-   Character start and end offsets where available.
-   Creation timestamp.

The document-to-chunk relationship uses cascading deletion, and chunk
indexes are unique within a document. Section titles are nullable so
documents without recognized numbered headings remain supported.

### Processing and indexing states

Both processing and indexing track pending, processing, completed, and
failed states. The API supports retrying indexing for a document whose
extraction/chunking has already completed.

------------------------------------------------------------------------

## Retrieval design

### Semantic retrieval

Semantic search embeds the query using the configured Sentence
Transformer model and searches Qdrant using cosine similarity. Results
include chunk content and payload metadata such as document ID,
filename, section title, and page range.

The current embedding model is `BAAI/bge-small-en-v1.5`, producing
384-dimensional vectors. Query instruction prefixes are supported as an
experiment but are not enabled by default.

### Lexical retrieval

BM25 search operates over chunks stored in PostgreSQL. It considers
completed documents and supports document filters. Section titles are
included in the searchable text representation while the original chunk
content is retained in returned results.

The current implementation builds the BM25 corpus per query. This is
appropriate for the current MVP and benchmark corpus, but may need a
persistent lexical index or dedicated search engine as the corpus grows.

### Hybrid retrieval and RRF

Semantic and BM25 rankings are combined using Reciprocal Rank Fusion:

\[ RRF(d) = `\sum`{=tex}\_{r `\in `{=tex}R}
`\frac{1}{k + rank_r(d)}`{=tex} \]

where `rank_r(d)` is the rank of candidate `d` in retriever `r`, and the
default RRF constant is `k = 60`.

The system uses RRF because semantic similarity and BM25 scores are not
directly comparable. Hybrid retrieval is the current primary retrieval
strategy.

### Optional cross-encoder reranking

The optional `cross-encoder/ms-marco-MiniLM-L-6-v2` model reranks the
fused candidate set. Its scores are ranking signals, not calibrated
probabilities. Reranking remains configurable because it adds inference
latency.

### Section-aware chunking

Two chunking approaches have been evaluated:

-   **Character-based chunking:** the current default and baseline.
-   **Section-aware chunking:** an experimental approach that recognizes
    numbered headings and keeps section boundaries intact where
    possible.

Section titles are stored as metadata and incorporated into embedding
and BM25 search text. The section-aware approach is not the default
because its observed behavior varied by retrieval strategy and
evaluation measure on the current small synthetic benchmark.

------------------------------------------------------------------------

## Context management

Retrieval candidates are not passed directly to generation. The current
context pipeline provides two additional controls.

### Context expansion

Expansion can include neighboring chunks from the same document and
section around a retrieved passage. This can restore surrounding
information needed to interpret a passage, but it can also increase
context size and introduce irrelevant text.

Expansion is configurable and evaluated separately from retrieval.

### Deduplicated context assembly

Context assembly:

-   Preserves the first-seen retrieval order.
-   Loads chunk records in a consolidated database query.
-   Removes exact suffix/prefix overlap between consecutive chunks from
    the same document and section.
-   Adds document and section headers where applicable.
-   Enforces a global character budget.
-   Truncates the final included passage when necessary.
-   Preserves the exact evidence text and source metadata used to build
    citations.

The current budgets are character-based, not tokenizer-based token
counts. A future provider integration should account for the selected
model's tokenization and context-window limits.

------------------------------------------------------------------------

## Evaluation and engineering decisions

Evaluation has been developed as a first-class part of the project
rather than relying on subjective demonstrations.

### Retrieval benchmark

The current synthetic benchmark contains five documents:

-   `credit_policy.txt`
-   `loan_operations_sop.txt`
-   `risk_management_policy.txt`
-   `compliance_policy.txt`
-   `general_office_procedures.txt` (a distractor document)

It includes ten queries (`q001`--`q010`) covering document verification,
repayment capacity, credit history, approval escalation, auditability,
missing documents, suspicious activity, disbursement, cross-document
controls, and a distractor question about meeting-room reservations.

The benchmark uses evidence phrases associated with source documents.
These are useful for repeatable retrieval experiments, but they are not
a substitute for a large, independently judged production relevance
dataset.

### Strategies compared

The experiments compare:

-   Semantic retrieval.
-   Semantic retrieval with a query instruction prefix.
-   BM25 retrieval.
-   Hybrid retrieval.
-   Hybrid retrieval with a query instruction prefix.
-   Hybrid retrieval with cross-encoder reranking.

Metrics include precision@k, recall@k, reciprocal rank, nDCG@k, evidence
recall, evidence MRR, evidence hit rate, and context coverage under
character budgets. Latency is measured separately, including repeated
latency trials in the reliability experiment.

### Important findings so far

On the initial five-document, ten-query benchmark:

-   Hybrid retrieval improved aggregate MRR from `0.90` for semantic
    retrieval to `0.95`, and nDCG@5 from approximately `0.9101` to
    `0.9551`.
-   BM25 was very fast on this small corpus, but its per-query corpus
    construction means the observed latency should not be generalized to
    larger collections.
-   The query instruction prefix did not improve the measured results
    and was therefore left disabled by default.
-   Cross-encoder reranking produced a small nDCG improvement in one
    experiment, with additional latency, so it remains optional.
-   Character-based chunking remained the default because it performed
    more consistently on first-stage ranking in the current comparisons.
-   Section-aware chunking sometimes improved evidence coverage under a
    tight context budget, but did not consistently improve ranking.
-   Context expansion improved some evidence-ranking measures, but could
    reduce evidence coverage under a strict 1,000-character budget by
    adding too much surrounding material.
-   Deduplicated assembly reduced repeated overlap in character-based
    chunks and enforced a global context budget.

These findings are specific to the current synthetic dataset, relevance
labels, chunking configurations, and local execution environment. They
guide implementation decisions; they do not establish universal
performance claims.

### Evaluation artifacts

Evaluation scripts and JSON reports are stored under:

``` text
data/evaluation/
```

The completed experiments include separate reports for the baseline
retrieval benchmark, reliability/latency measurements, section-aware
chunking, chunking-invariant evaluation, context expansion, and context
assembly.

The reports should be retained independently so that experimental
changes do not overwrite earlier baselines.

------------------------------------------------------------------------

## API overview

The API currently exposes the following application capabilities:

  ----------------------------------------------------------------------------------
  Method                  Endpoint                           Purpose
  ----------------------- ---------------------------------- -----------------------
  `GET`                   `/health`                          Health check

  `POST`                  `/documents`                       Upload and process a
                                                             supported document

  `POST`                  `/documents/{document_id}/index`   Retry vector indexing
                                                             for a processed
                                                             document

  `POST`                  `/questions/ask`                   Submit a question with
                                                             optional document scope
  ----------------------------------------------------------------------------------

The question request accepts:

-   `question`: required, non-empty question text (maximum 4,000
    characters).
-   `document_id`: optional UUID for a single-document scope.
-   `document_ids`: optional non-empty list/tuple of unique document
    UUIDs.

The request rejects simultaneous use of `document_id` and
`document_ids`, and rejects duplicate IDs in `document_ids`.

### Example question request

``` http
POST /questions/ask
Content-Type: application/json
```

``` json
{
  "question": "What checks are required before a loan is approved?",
  "document_ids": [
    "00000000-0000-0000-0000-000000000001"
  ]
}
```

The actual UUID must refer to a document in the local database.

The response contract is structured around the question, answer, status,
and citations. A citation includes a citation ID, document ID, filename,
optional section and page metadata, chunk IDs, and the exact evidence
text.

**Provider status:** Until a real generation provider is configured, the
question endpoint can return HTTP `503 Service Unavailable` when
generation is attempted. Retrieval and the RAG orchestration contracts
are implemented, but live LLM generation is the next milestone.

------------------------------------------------------------------------

## Testing and code quality

Run the full test suite from the project root:

``` bash
python -m pytest
```

Run a focused test module:

``` bash
python -m pytest tests/unit/test_retrieval_pipeline.py -v
```

Run lint checks:

``` bash
python -m ruff check .
```

The project uses `python -m pytest` consistently to ensure tests run
with the active interpreter and virtual environment.

The completed development stages have added tests for:

-   File validation and document ingestion.
-   PDF and TXT extraction.
-   Text cleaning and chunking.
-   Section-title detection and propagation.
-   Embedding and vector indexing.
-   Semantic, BM25, hybrid, and reranked retrieval.
-   Retrieval metrics and evaluation datasets.
-   Context expansion and context assembly.
-   Generation request and output schemas.
-   Grounded prompt construction.
-   Citation construction and citation validation.
-   RAG service orchestration.
-   FastAPI question endpoint behavior and error mapping.

The latest confirmed full-suite result before this README work was that
the user reported all tests passing after the Stage 3.17.7 API
integration correction. No fixed total is stated here because the final
post-correction count was not recorded.

------------------------------------------------------------------------

## Security and operational considerations

The current implementation is a development/MVP foundation. Before
handling real organizational data, the following work is required:

-   Authentication and authorization for every document and question
    operation.
-   Document ownership and access-control enforcement in both relational
    and vector retrieval.
-   Tenant isolation for multi-organization deployments.
-   Secure secret management and credential rotation.
-   File scanning and stricter upload policy for untrusted files.
-   Durable background jobs for extraction and indexing.
-   Idempotent processing and recovery for partial failures across
    PostgreSQL and Qdrant.
-   Request, upload, and retrieval rate limits.
-   Audit logging and privacy-aware observability.
-   Retention and deletion policies covering source files, relational
    records, and vector points.
-   Backup and restore procedures for PostgreSQL, Qdrant, and uploaded
    files.
-   Pinned container image versions and reproducible deployment
    configuration.
-   Load, concurrency, and failure-recovery testing.

In the current implementation, document processing and indexing are
performed synchronously in the request path. This is acceptable for
controlled development but should move to a durable worker/outbox
architecture before production use. SQLAlchemy sessions must not be
shared unsafely across worker threads.

Use only synthetic or public documents during development. Do not upload
confidential customer, employee, financial, or regulated information
into an environment that has not been secured and approved for that
data.

------------------------------------------------------------------------

## Roadmap

  -----------------------------------------------------------------------
  Milestone               Scope                   Status
  ----------------------- ----------------------- -----------------------
  1                       Application, database,  Completed
                          vector-store, and       
                          development foundation  

  2                       Document ingestion,     Completed
                          extraction, chunking,   
                          and persistence         

  3                       Embeddings, indexing,   Completed
                          retrieval, evaluation,  
                          context management, and 
                          RAG orchestration/API   
                          integration             

  3.18                    Real LLM provider       Next
                          integration, structured 
                          outputs, timeouts,      
                          retries, and provider   
                          tests                   

  3.19                    Streamlit user          Planned
                          interface for uploads,  
                          questions, citations,   
                          and source inspection   

  3.20                    Authentication,         Planned
                          authorization, document 
                          ownership, and tenant   
                          isolation               

  3.21                    Production readiness:   Planned
                          observability,          
                          performance,            
                          deployment, and         
                          documentation hardening 
  -----------------------------------------------------------------------

### Next milestone: Real LLM provider integration

The next milestone will:

1.  Select and configure an LLM provider.
2.  Implement a concrete adapter for the existing `GenerationProvider`
    interface.
3.  Convert provider responses into the validated `GenerationOutput`
    schema.
4.  Handle timeouts, rate limits, provider failures, and malformed
    outputs.
5.  Add provider integration tests using mocked API responses.
6.  Verify the complete question-to-grounded-answer flow against indexed
    documents.

The provider integration should preserve the current
provider-independent generation interface so that a different provider
can be introduced without rewriting retrieval, citation, or RAG
orchestration logic.

------------------------------------------------------------------------

## Current limitations

-   No concrete LLM provider is connected yet.
-   No user-facing Streamlit interface is available yet.
-   No authentication, authorization, or tenant isolation is
    implemented.
-   BM25 builds its corpus per query.
-   Document processing/indexing is synchronous.
-   Section-aware chunking is experimental and currently recognizes
    numbered heading patterns rather than every possible document
    heading style.
-   Context budgets are measured in characters rather than model tokens.
-   Evaluation uses a small synthetic benchmark and phrase-based
    evidence labels.
-   Retrieval evaluation does not yet measure generated-answer
    faithfulness because live generation has not been integrated.

------------------------------------------------------------------------

## Contributing and development workflow

The project is being developed in small, verifiable stages:

1.  Agree on the design and contracts before implementation.
2.  Implement one stage at a time.
3.  Add focused tests for the new behavior and its failure modes.
4.  Run the focused tests.
5.  Run the related regression tests and full suite.
6.  Run Ruff.
7.  Review evaluation results before changing defaults.
8.  Update this README when architecture, setup, API behavior, or
    milestone status materially changes.

This workflow is intended to keep the codebase understandable,
reproducible, and evidence-driven as the platform grows.