# Knowledge Intelligence Platform (KIP)

**Evidence before answers.**

An evaluation-driven Retrieval-Augmented Generation (RAG) platform for searching organizational documents and answering natural-language questions with traceable source citations.

KIP combines semantic and keyword retrieval, bounded evidence context, and structured LLM generation in a modular FastAPI backend with an integrated Next.js workspace. It is designed for document-heavy organizations that need to locate policies, procedures and institutional knowledge while retaining visibility into the sources behind each answer.

This repository is a development-stage AI engineering project with a functional end-to-end MVP. It supports human decision-making; it is not a production-certified, multi-tenant service or an autonomous compliance authority.

## Features

| Capability | Implementation |
|---|---|
| Knowledge Sources | PDF/TXT upload, document metadata, processing and indexing status, pagination and indexing recovery |
| AI Assistant | Corpus-wide or document-scoped questions, grounded answers, source citation inspection and explicit abstention |
| Hybrid retrieval | Local embeddings, semantic search in Qdrant, PostgreSQL-backed BM25 and weighted Reciprocal Rank Fusion |
| Evidence management | Section-aware chunking, optional reranking, neighboring-chunk expansion and deduplicated context assembly |
| Evaluation Analytics | Validated historical answer-quality, ranking and evidence-retrieval reports with methodology and provenance |
| System Health | Independent API liveness, PostgreSQL and Qdrant readiness, request diagnostics and optional refresh |
| Settings | Appearance, persistent browser-local workspace preferences and on-demand backend verification |
| Engineering reliability | Independent processing/indexing states, idempotent upserts, structured logs, correlation IDs and regression tests |

## Architecture

```mermaid
flowchart LR
    U["Next.js workspace"] --> G["Same-origin API gateway"]
    G --> API["FastAPI"]
    API --> I["Document ingestion"]
    I --> P[("PostgreSQL: metadata and chunks")]
    I --> E["Local embedding model"]
    E --> Q[("Qdrant: vector index")]
    API --> R["Hybrid retrieval"]
    P --> R
    Q --> R
    R --> C["Bounded evidence context"]
    C --> L["OpenAI generation adapter"]
    L --> V["Citation validation"]
    V --> API
    API --> A[("Historical evaluation reports")]
```

### Retrieval and answer pipeline

1. Validate and store uploaded PDF or UTF-8 TXT files (up to 10 MiB); detect duplicate content using SHA-256.
2. Extract text and source provenance, produce section-aware chunks, and index local embeddings in Qdrant.
3. Retrieve semantic and lexical candidates, combine ranked lists using Reciprocal Rank Fusion, and optionally rerank.
4. Expand qualifying neighboring evidence and assemble a bounded, deduplicated context.
5. Generate a structured response using an OpenAI provider adapter and validate citation IDs against the supplied evidence.
6. Return the answer with traceable references, or an insufficient-evidence response.

Retrieval and generation are independently testable. Valid citation IDs provide traceability but do not establish semantic correctness.

See the [architecture and operations reference](docs/architecture-and-operations.md) for implementation contracts, retrieval settings, failure semantics, and deployment considerations.

## Technology stack

| Layer | Technologies |
|---|---|
| Backend | Python, FastAPI, Uvicorn, Pydantic, SQLAlchemy, Alembic |
| Storage | PostgreSQL, Qdrant, local document storage |
| Retrieval | Sentence Transformers, BAAI/bge-small-en-v1.5, BM25, Reciprocal Rank Fusion |
| Generation | OpenAI Responses API, structured output, provider-independent service |
| Frontend | Next.js, React, TypeScript, Tailwind CSS, shadcn/ui, Base UI, TanStack Query |
| Evaluation and testing | pytest, Ruff, Node.js test runner, ESLint, TypeScript |
| Local infrastructure | Docker Compose |

Resolved dependencies are maintained in the repository's requirements files and frontend lockfile.

## Evaluation and reliability

Evaluation is a first-class engineering capability, separate from live operational health. The repository includes synthetic datasets, retrieval experiments, deterministic answer-quality evaluation, optional semantic judging and a read-only evaluation-report API.

A preserved full answer-quality benchmark over 30 synthetic cases provides the following reference measurements:

| Metric | Result | Assessed cases |
|---|---:|---:|
| Answer-versus-abstention behavior accuracy | 100% | 25 |
| Lexical fact coverage | 25.79% | 19 |
| Expected-source precision | 92.98% | 19 |
| Expected-source recall | 97.37% | 19 |
| Evidence coverage | 94.74% | 19 |

These are historical, corpus-specific results, not general accuracy claims. The behavior metric excludes five ambiguous cases; lexical matching can miss paraphrases. The archived report's fusion-weight metadata also differs from current defaults. See [evaluation and benchmarks](docs/evaluation-and-benchmarks.md) for the original report, experimental context, denominators and limitations.

Backend logs capture request correlation, stage latency, failure classification, provider token usage and optional cost estimates. Liveness and dependency readiness are independently measured. Public health responses do not establish generation-provider availability.

## API

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health` | API liveness |
| GET | `/health/ready` | PostgreSQL and Qdrant readiness |
| GET | `/documents` | Paginated document listing |
| GET | `/documents/{document_id}` | Document metadata |
| POST | `/documents` | Upload, extract and index |
| POST | `/documents/{document_id}/index` | Retry indexing |
| POST | `/questions/ask` | Grounded question answering |
| GET | `/analytics/reports` | Evaluation report catalog |
| GET | `/analytics/reports/{report_id}` | Validated historical report |

Interactive API documentation is available at http://127.0.0.1:8000/docs when the backend is running. Request examples and detailed response contracts are in the [API reference](docs/architecture-and-operations.md#api-reference).

## Repository structure

```text
knowledge-intelligence-platform/
├── app/                # FastAPI, ingestion, retrieval, generation and evaluation
├── migrations/         # Alembic database migrations
├── data/               # Local uploads and versioned evaluation artifacts
├── scripts/            # Evaluation and diagnostic scripts
├── tests/              # Backend unit and integration tests
├── frontend/           # Next.js workspaces and frontend tests
├── docs/               # Detailed engineering references and project history
├── .env.example        # Local configuration template
├── docker-compose.yml  # PostgreSQL and Qdrant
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

The backend uses `KIP_`-prefixed environment variables. Configure database access, Qdrant, upload storage, embedding settings and optional provider access in your local `.env`.

The frontend uses the same-origin `/api/kip` gateway; the default backend origin is `http://127.0.0.1:8000`. Set `KIP_API_BASE_URL` server-side when overriding it. Rebuild the production frontend after changing its rewrite destination.

The authoritative configuration is [app/core/config.py](app/core/config.py), [.env.example](.env.example), and [frontend/next.config.ts](frontend/next.config.ts). See the [configuration reference](docs/architecture-and-operations.md#configuration) for the detailed environment-variable table.

## Testing

From the repository root with the virtual environment active:

```powershell
python -m pytest
python -m ruff check .
```

From the frontend directory:

```powershell
npm test
npm run lint
npx tsc --noEmit
npm run build
```

The automated suites cover backend ingestion, indexing, retrieval, generation, evaluation, API contracts and frontend transport, observations, presentation and preferences. See [engineering history](docs/engineering-history.md) for recorded validation runs and acceptance evidence. Historical passing tests are not a substitute for running the current suite.

## Scope and limitations

- Local development MVP; authentication, role-based authorization, tenant isolation and document-level access policies are not implemented.
- Use synthetic or approved public documents only; untrusted-file scanning and stronger protection against prompt injection are outstanding.
- Processing and indexing run in the request path. Durable background processing, cross-store reconciliation and coordinated document deletion remain future work.
- BM25 is built at query time; large-corpus scalability and load testing are outstanding.
- The assistant does not persist conversations, stream responses or expose a public clarification status.
- Evaluation Analytics displays historical experiments, not live telemetry; System Health does not measure model-provider availability.
- Hosted deployment, security hardening, disaster recovery, broader quality evaluation and automated browser end-to-end coverage require further work.

## Documentation

| Guide | Contents |
|---|---|
| [Frontend guide](frontend/README.md) | Workspaces, client architecture, setup and validation |
| [Architecture and operations](docs/architecture-and-operations.md) | Backend design, APIs, configuration, operational behavior and detailed frontend reference |
| [Evaluation and benchmarks](docs/evaluation-and-benchmarks.md) | Evaluation methodology, historical experiments, recorded configurations, datasets and results |
| [Engineering history](docs/engineering-history.md) | Milestones, dated validation evidence, engineering checkpoints and development workflow |

Development is guided by evidence-first retrieval, modular contracts, reproducible experiments, incremental validation and explicit limitations.

**Knowledge Intelligence Platform — Evidence before answers.**
