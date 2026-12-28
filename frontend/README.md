# Knowledge Intelligence Platform — Frontend

The frontend application for the Knowledge Intelligence Platform (KIP), an evidence-first platform for searching, understanding, and managing organizational knowledge.

The application provides a responsive workspace for knowledge-source management, AI-assisted question answering, evaluation analytics, and system administration.

> **Current status - December 28, 2026:** Knowledge Sources, AI Assistant, Evaluation Analytics, System Health and Settings are implemented for the planned MVP scope. The frontend has passed 380 automated tests, ESLint, TypeScript, responsive browser acceptance and a local production build. Latest engineering checkpoint: `3b8936f` (Milestone 3.21.7).

## Architecture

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

### AI Assistant

- Live integration with the public question-answering API.
- Corpus-wide and document-scoped questions.
- Grounded answer presentation and evidence citation inspection.
- Explicit insufficient-evidence responses.
- Validated response contracts, request feedback and safe API errors.

Persistent conversation history, generation streaming and a public clarification response status are not implemented.

### Evaluation Analytics

- Nine registered historical reports: five answer-quality, three chunk-ranking and one evidence-retrieval report.
- Report selection, refresh, dataset metadata and source provenance.
- Answer-quality indicators, category results and operational measurements.
- Ranking performance comparisons, chunking-invariant evidence comparisons and retrieval latency tables.
- Evaluation case searching, filtering, pagination and diagnostic inspection.
- Expandable methodology, metric definitions and recorded configuration.
- Explicit full-dataset and focused-subset coverage labels.
- Distinction between measured zero values and unavailable measurements.

The dashboard displays historical evaluation artifacts, not live usage telemetry. Deterministic quality metrics do not establish semantic correctness or faithfulness.

### System Health and Observability

- Independent API liveness and dependency readiness checks.
- Separately reported PostgreSQL and Qdrant status.
- Manual refresh and optional 60-second polling while the tab is active.
- A bounded 30-second request deadline and cancellation-aware observation handling.
- Validated degraded readiness responses, including HTTP 503.
- Unknown statuses for unverified or malformed observations.
- HTTP status, gateway request latency, UTC timestamps, and correlation IDs.
- Safe failure notifications and recovery without reloading the application.

The workspace does not measure OpenAI availability, infrastructure resource utilization, distributed traces or historical uptime.

### Settings

- Light, dark and system appearance controls synchronized with the existing header theme selector.
- Document page-size preference (10, 20 or 50), with pagination reset when the selected size changes and no unnecessary default-size request during hydration.
- Optional 60-second System Health refresh preference shared bidirectionally with the health workspace.
- On-demand backend connection verification, with validated service name, runtime environment and UTC verification time.
- Safe unchecked, checking, verified and unverified states. A failed check does not display stale service metadata as verified.
- Restore defaults (10 documents per page and automatic health refresh disabled) without changing theme or stored documents.

Workspace preferences are stored under the browser-local key `kip-workspace-preferences` with schema version 1. The theme remains separately managed by `next-themes` under `kip-theme`. Preferences are validated, use a deterministic server-rendering snapshot, synchronize across same-origin tabs through storage events, and fall back to in-memory behavior in the current tab when local storage is unavailable.

These preferences are per browser origin, not user-account settings. The Settings workspace uses the existing liveness endpoint through `/api/kip/health` only when requested; it does not poll or expose any protected backend configuration. Detailed dependency diagnostics remain in System Health.

## Application Routes

| Route | Purpose |
|---|---|
| `/` | Workspace overview |
| `/documents` | Live knowledge-source library, details, uploads and indexing recovery |
| `/assistant` | Evidence-first AI assistant |
| `/analytics` | Historical answer-quality, chunk-ranking and evidence evaluation |
| `/admin/health` | System health and readiness |
| `/settings` | Appearance, persistent workspace preferences and read-only platform verification |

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
| `/api/kip/questions/ask` | `/questions/ask` | POST |
| `/api/kip/analytics/reports` | `/analytics/reports` | GET |
| `/api/kip/analytics/reports/{reportId}` | `/analytics/reports/{report_id}` | GET |
| `/api/kip/health` | `/health` | GET |
| `/api/kip/health/ready` | `/health/ready` | GET |

The same-origin gateway avoids requiring direct cross-origin browser requests. It is a connectivity mechanism, not an authentication or authorization boundary.

### Server-state management

Document list and detail queries use normalized query keys, a 30-second stale time and selective transient-error retries. Pagination retains previous page data during transitions.

Upload and indexing-retry mutations do not retry automatically. They invalidate affected list and detail queries after settlement so the frontend can recover authoritative backend state.

Evaluation report data is decoded against its metric family before presentation. Health checks use independent TanStack Query observations. Automatic retries are disabled, refresh is guarded against overlapping manual submissions, and polling is opt-in. Valid degraded readiness responses are decoded as observations; ordinary API error handling remains unchanged for other requests.

## Development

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

The test suite uses the Node.js test runner and native TypeScript execution. Coverage includes API transport, runtime response decoding, error classification, document handling, question-answering contracts, evaluation analytics, health observation deadlines and cancellation, presentation logic, workspace preference validation, browser storage synchronization and platform metadata projection.

The latest full regression run on December 28 passed 380 tests with zero failures or skipped tests.

## Production Build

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

### AI Assistant workspace baseline

Completed through commits `8c942d3` and `35d3d41` on December 22-23, 2026. The typed question-answering integration and evidence-first Assistant workspace were validated through a full frontend regression run of 166 passing tests.

### Evaluation Analytics workspace baseline

Completed through backend commit `d25fb8a` and frontend commit `9f22759` on December 24-25, 2026.

| Validation | Result |
|---|---|
| Analytics frontend regression tests | 136/136 |
| Full frontend regression suite | 302/302 |
| Registered answer-quality reports | 5 |
| Registered chunk-ranking reports | 3 |
| Registered evidence-retrieval reports | 1 |
| Production application routes | 6/6 |
| Production analytics HTTP requests | 11 |
| Unknown report handling | HTTP 404 verified |
| Correlation ID propagation | Verified |
| Responsive browser presentation | Verified |

The production gateway checks validated the report catalog, all nine report details and an unknown-report response.

### System Health workspace baseline

Completed through commit `3e0698a` on December 26, 2026.

| Validation | Result |
|---|---|
| Health API regression tests | 18/18 |
| Health observation regression tests | 18/18 |
| Health presentation regression tests | 8/8 |
| Total health regression tests | 44/44 |
| Full frontend regression suite | 346/346 |
| ESLint and TypeScript | Passed |
| Production build | Passed |
| Static page generation | 9/9 |
| Production application routes | 6/6 |
| Live liveness and readiness | HTTP 200 |
| Controlled degradation and malformed response handling | Passed |
| Timeout and healthy-state recovery | Passed |
| Manual refresh request counts | One request per endpoint |
| Automatic refresh cadence | Observed at 60 seconds |

The controlled health acceptance environment used a temporary mock backend. The production gateway checks subsequently targeted the actual local FastAPI backend and its PostgreSQL and Qdrant dependencies.

One production-build acceptance run recorded liveness at 179.72 ms and readiness at 323.09 ms. These are individual local gateway measurements, not service-level performance guarantees.

### Settings workspace baseline

Completed through commit `3b8936f` on December 28, 2026.

| Validation | Result |
|---|---|
| Workspace preference regression tests | 17/17 |
| Browser storage regression tests | 9/9 |
| Platform information regression tests | 8/8 |
| Total Settings regression tests | 34/34 |
| Full frontend regression suite | 380/380 |
| ESLint, TypeScript and production build | Passed |
| Static page generation | 9/9 |
| Production application routes | 6/6 HTTP 200 |
| Production Settings gateway requests | 5/5 |
| Responsive presentation and theme synchronization | Passed |
| Persistence, cross-tab updates and pagination reset | Passed |
| System Health refresh synchronization | Passed |
| Connection verification, failure recovery and restore defaults | Passed |

The local production smoke test made one liveness request and four document-list requests, with correlation ID propagation verified. Pagination returned 10, 14 and 14 documents at limits of 10, 20 and 50, respectively, and four documents at limit 10 and offset 10, preserving the 14-document development collection.

These validation records do not establish production security, load-testing readiness or comprehensive automated browser coverage.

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
| 3.21.4 | AI assistant and citation inspection (complete) |
| 3.21.5 | Evaluation analytics API and dashboard (complete) |
| 3.21.6 | System health and observability (complete) |
| 3.21.7 | Settings workspace (complete) |
| Subsequent work | Security, deployment hardening and broader end-to-end validation |

---

Knowledge Intelligence Platform — Evidence before answers.
