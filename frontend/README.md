# Knowledge Intelligence Platform — Frontend

The frontend application for the Knowledge Intelligence Platform (KIP), an evidence-first platform for searching, understanding, and managing organizational knowledge.

The application provides a responsive workspace for knowledge-source management, AI-assisted question answering, evaluation analytics, and system administration.

## Architecture

The frontend is a standalone Next.js application within the KIP repository. Its typed API integration layer communicates with the existing FastAPI backend through explicit same-origin Next.js rewrites.

```mermaid
flowchart TD
    UI["Next.js Workspace"]
    QUERY["TanStack Query Hooks"]
    API["Typed API Client and Runtime Decoders"]
    GATEWAY["Next.js Gateway: /api/kip/*"]
    BACKEND["FastAPI Backend"]
    PG["PostgreSQL"]
    QDRANT["Qdrant"]

    UI -->|Knowledge Sources| QUERY
    QUERY --> API
    API --> GATEWAY
    GATEWAY --> BACKEND
    BACKEND --> PG
    BACKEND --> QDRANT
```

Business logic, document processing, retrieval, generation, citation validation, and persistence remain the responsibility of the backend.

## Technology Stack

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

## Current Capabilities

- Responsive desktop, tablet, and mobile application shell.
- Collapsible desktop sidebar.
- Mobile navigation drawer.
- Route-aware navigation and workspace headers.
- Light, dark, and system appearance modes.
- Theme preference persistence.
- Shared application providers.
- Reusable page headers and content layouts.
- Accessible navigation and keyboard interactions.
- Production compilation and static prerendering.

The typed frontend integration foundation includes:

- Same-origin API gateway through explicit Next.js rewrites.
- Typed document list, detail, upload and indexing-retry operations.
- Runtime response validation and public-field selection.
- Structured API errors and correlation ID propagation.
- HTTP validation-error extraction without exposing raw inputs.
- Request cancellation and multipart upload support.
- Pagination-aware query keys and cached document responses.
- Selective retries for transient query errors.
- Mutation-driven cache invalidation without automatic mutation retries.

The Knowledge Sources workspace is connected to the validated document API and query hooks.

Implemented document features:

- Live document library with server-side pagination and manual refresh.
- Responsive document tables and mobile cards with bounded filename wrapping.
- Independent processing and indexing badges.
- Document detail sheet with extraction metadata, file information, document ID and UTC timestamps.
- Upload sheet for PDF and TXT documents, with client-side validation and backend-authoritative content checks.
- Upload submission protection, duplicate conflict feedback and partial-success reporting when indexing fails.
- Contextual Index document and Retry indexing actions for eligible processed documents.
- Indexing progress, success and failure feedback, including request IDs when available.
- Automatic query invalidation following uploads and indexing operations.
- Loading skeletons, empty-library feedback and recoverable API error states.

The assistant, analytics, system health and settings pages remain presentational foundations for subsequent feature integration.

## Application Routes

| Route | Purpose |
|---|---|
| `/` | Workspace overview |
| `/documents` | Live knowledge-source library, details, uploads and indexing recovery |
| `/assistant` | Evidence-first AI assistant |
| `/analytics` | Evaluation and operational analytics |
| `/admin/health` | System health and readiness |
| `/settings` | Application settings |

## Project Structure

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
│   │   ├── documents/
│   │   │   ├── document-detail-sheet.tsx
│   │   │   ├── document-list.tsx
│   │   │   ├── document-pagination.tsx
│   │   │   ├── document-status-badge.tsx
│   │   │   ├── document-upload-sheet.tsx
│   │   │   └── documents-workspace.tsx
│   │   ├── ui/
│   │   ├── app-header.tsx
│   │   ├── app-sidebar.tsx
│   │   ├── page-content.tsx
│   │   ├── page-header.tsx
│   │   ├── providers.tsx
│   │   └── theme-switcher.tsx
│   ├── hooks/
│   │   ├── use-documents.ts
│   │   └── use-mobile.ts
│   └── lib/
│       ├── api/
│       │   ├── contracts/
│       │   │   └── documents.ts
│       │   ├── decoders/
│       │   │   └── documents.ts
│       │   ├── client.ts
│       │   └── documents.ts
│       ├── documents/
│       │   ├── formatting.ts
│       │   ├── indexing-action.ts
│       │   └── upload-validation.ts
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
│   └── documents-api.test.mjs
├── AGENTS.md
├── components.json
├── eslint.config.mjs
├── next.config.ts
├── package.json
├── package-lock.json
└── tsconfig.json
```

## Prerequisites

- Node.js 24 recommended for the complete workflow, including native TypeScript execution in automated tests.
- npm.
- Git.

The frontend baseline was validated using Node.js 24.24.0 and npm 10.1.0.

## Installation

From the repository root:

```powershell
Set-Location .\frontend
npm ci
```

Use `npm ci` to install dependencies from the committed lockfile.

## Backend Connectivity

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

### API gateway routes

| Frontend gateway | Backend endpoint | Method |
|---|---|---|
| `/api/kip/documents` | `/documents` | GET, POST |
| `/api/kip/documents/{documentId}` | `/documents/{document_id}` | GET |
| `/api/kip/documents/{documentId}/index` | `/documents/{document_id}/index` | POST |
| `/api/kip/health` | `/health` | GET |
| `/api/kip/health/ready` | `/health/ready` | GET |

The same-origin gateway avoids requiring direct cross-origin browser requests. It is a connectivity mechanism, not an authentication or authorization boundary.

### Server-state management

Document list and detail queries use normalized query keys, a 30-second stale time and selective transient-error retries. Pagination retains previous page data during transitions.

Upload and indexing-retry mutations do not retry automatically. They invalidate affected list and detail queries after settlement so the frontend can recover authoritative backend state.

## Development

Keep PostgreSQL and Qdrant available before starting the backend.

In a dedicated PowerShell terminal, from the repository root with the Python virtual environment activated:

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a separate terminal, from the frontend directory:

```powershell
npm run dev -- --hostname 127.0.0.1 --port 3000
```

Open http://127.0.0.1:3000 in a browser.

Verify backend readiness and gateway connectivity:

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/health/ready"
Invoke-RestMethod -Uri "http://127.0.0.1:3000/api/kip/health/ready"
Invoke-RestMethod -Uri "http://127.0.0.1:3000/api/kip/documents?limit=5&offset=0"
```

Both application servers must remain running for live integration checks.

## Code Validation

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

The test suite uses the Node.js test runner and native TypeScript execution. It validates API transport, runtime document decoders, document operations, query behavior and mutation invalidation using controlled fetch responses, together with document formatting, upload validation and indexing-action eligibility.

## Production Build

```powershell
npm run build
```

The production configuration uses Turbopack with Cache Components and Partial Prefetching enabled.

Start the compiled application:

```powershell
npm run start -- --hostname 127.0.0.1 --port 3000
```

Open http://127.0.0.1:3000.

Stop the development server before starting the production server on the same port.

## Windows Path Casing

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

## Validation Baseline

The application shell was validated through:

| Validation | Result |
|---|---|
| ESLint | Passed |
| TypeScript | Passed |
| Production build | Passed |
| Static page generation | 9/9 |
| Development browser acceptance tests | 12/12 |
| Production HTTP smoke tests | 6/6 |
| Production browser smoke tests | 7/7 |

These results establish the application shell baseline for milestones 3.21.1 and 3.21.2.

### Typed API integration baseline

Milestone 3.21.3.2 was validated through the following additional checks:

| Validation | Result |
|---|---|
| API client automated tests | 13/13 |
| Document decoder automated tests | 12/12 |
| Document API automated tests | 11/11 |
| Document query and mutation automated tests | 14/14 |
| Total frontend automated tests | 50/50 |
| Live integration checks | 7/7 |
| ESLint | Passed |
| TypeScript | Passed |
| Production browser smoke test | Passed |

The seven live checks verified:

1. Document listing.
2. Document detail retrieval.
3. TanStack Query cache population.
4. Structured HTTP 404 handling.
5. Structured HTTP 422 handling.
6. Correlation ID propagation.
7. Dependency readiness through the gateway.

HTTP 404 and 422 responses are intentional negative-path acceptance checks.

Node.js may report non-fatal MODULE_TYPELESS_PACKAGE_JSON warnings when running the TypeScript modules directly. The current test configuration retains the existing application module configuration.

These results establish the typed integration baseline, not interactive workflow coverage by themselves.

### Knowledge Sources workspace baseline

Milestone 3.21.3.3 was validated on December 21-22, 2026 through isolated live acceptance testing and production verification.

| Validation | Result |
|---|---|
| Previous typed integration tests | 50/50 |
| Document formatting tests | 5/5 |
| Upload validation tests | 7/7 |
| Indexing eligibility tests | 5/5 |
| Total frontend automated tests | 67/67 |
| Manual document upload acceptance | 9/9 |
| Genuine indexing failure and retry failure | Passed |
| Successful indexing recovery | Passed |
| Repeated indexing and vector identity | Passed |
| Responsive desktop, tablet and mobile layouts | Verified |
| Document API connectivity error and recovery | Verified |
| Production build and static page generation | Passed; 9/9 |
| Production HTTP and API smoke checks | 13/13 |
| Production browser smoke check | Passed |
| Acceptance resource cleanup | Passed |

The upload acceptance checks used synthetic PDF and TXT files, including empty, oversized, unsupported, duplicate and invalid-content cases.

Failure recovery was tested by temporarily directing only the isolated acceptance backend to an unavailable Qdrant port. The document remained successfully processed with failed indexing. After restoring connectivity, the browser retry action indexed the original document. A repeated indexing request preserved all six acceptance vector IDs.

The three acceptance documents, six chunks and six vector points were isolated from the development corpus. The test database, vector collection and upload storage were removed after validation. The development baseline remained 14 documents, 69 chunks and 68 vector points.

Pending indexing eligibility is covered by automated tests, while live recovery exercised failed indexing. These checks are development-stage acceptance evidence, not security or accessibility certification, automated browser end-to-end coverage or production load-testing readiness.

## Engineering Principles

- Preserve the existing backend architecture.
- Maintain clear server and client component boundaries.
- Use reusable components and centralized design tokens.
- Prefer accessible, responsive interfaces.
- Derive API contracts from the backend OpenAPI specification.
- Avoid fabricated metrics and placeholder backend responses.
- Keep generated files, dependencies, and secrets out of version control.
- Validate changes incrementally before committing.

Consult `AGENTS.md` and the installed Next.js documentation before introducing framework-specific changes.

## Frontend Roadmap

| Milestone | Scope |
|---|---|
| 3.21.1 | Frontend foundation and project setup |
| 3.21.2 | Design system and application shell |
| 3.21.3 | Knowledge-source management (complete for current scope) |
| 3.21.3.1 | Document listing and detail APIs (complete) |
| 3.21.3.2 | Typed frontend API integration (complete) |
| 3.21.3.3 | Interactive Knowledge Sources interface (complete) |
| 3.21.4 | AI assistant and citation inspection (next) |
| 3.21.5 | Analytics and evaluation dashboard |
| 3.21.6 | System health and administration |
| 3.21.7 | Backend integration, security, and end-to-end validation |

---

Knowledge Intelligence Platform — Evidence before answers.
