# Knowledge Intelligence Platform — Frontend

A responsive Next.js workspace for interacting with the Knowledge Intelligence Platform (KIP). The application presents validated backend evidence and operational information while leaving ingestion, retrieval, generation and persistence to FastAPI.

See the [platform README](../README.md) for backend setup, system architecture and evaluation context.

## Workspaces

| Route | Workspace | Capabilities |
|---|---|---|
| `/` | Overview | Workspace navigation |
| `/documents` | Knowledge Sources | Upload, list, inspect and retry indexing; configurable page size |
| `/assistant` | AI Assistant | Corpus-wide and document-scoped questions; grounded answers, citations and abstention |
| `/analytics` | Evaluation Analytics | Inspect historical reports, compare metrics, filter cases and review methodology |
| `/admin/health` | System Health | Independent liveness and readiness observations, diagnostics and optional polling |
| `/settings` | Settings | Theme, browser-local preferences, restore defaults and on-demand platform verification |

The shared shell supports desktop, tablet and mobile layouts, route-aware navigation and light, dark and system appearance modes.

## Architecture

```mermaid
flowchart TD
    W["Workspaces"] --> Q["Server-state and request management"]
    W --> P["Shared workspace preferences"]
    P <--> S[("Browser-local storage")]
    Q --> C["Typed API client and runtime decoders"]
    C --> G["Next.js gateway: /api/kip"]
    G --> B["FastAPI"]
```

- **UI:** reusable accessible components, centralized theme tokens and responsive layouts.
- **API:** typed contracts and runtime validation, cancellation, safe error handling and correlation IDs.
- **Server state:** TanStack Query for query caching and mutation-driven invalidation; no automatic mutation retries.
- **Preferences:** versioned local storage with validation, stable server snapshots and same-origin tab synchronization.

The frontend does not contain provider credentials or perform backend business logic.

## Technology stack

Next.js, React, TypeScript, Tailwind CSS, shadcn/ui, Base UI, TanStack Query, next-themes, Lucide React, ESLint and Turbopack. Exact dependencies are in [package.json](package.json) and [package-lock.json](package-lock.json).

## Project structure

```text
frontend/
├── src/
│   ├── app/           # App Router and workspace routes
│   ├── components/    # Shared shell, workspace and UI components
│   ├── hooks/         # Server-state and preference hooks
│   └── lib/           # API contracts, decoders and domain helpers
├── tests/             # Node.js test-runner regression tests
├── next.config.ts     # Gateway and framework configuration
├── package.json
└── README.md
```

Detailed implementation and the complete directory map are in the [frontend engineering reference](../docs/architecture-and-operations.md#frontend-engineering-reference).

## Workspace preferences

| Preference | Options | Default |
|---|---|---|
| Color theme | Light, dark, system | Existing theme preference |
| Documents per page | 10, 20, 50 | 10 |
| Health auto-refresh | On or off | Off |

Workspace preferences are stored in version 1 of `kip-workspace-preferences`; theme remains separately maintained in `kip-theme`. Changes are browser-local, synchronize across same-origin tabs, and fall back to in-memory behavior when storage is unavailable. Restoring workspace defaults does not reset appearance or modify documents.

Health polling is opt-in and runs while System Health is open in an active tab. Settings performs a liveness check only on request and displays service metadata only after successful verification. Neither function exposes credentials.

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

## Scope and limitations

The client is integrated with the backend for the current MVP. The gateway is not an authorization boundary. Preferences are per browser origin, not per account; conversation history and streaming are not implemented. Analytics presents historical reports, not live usage, and dependency health does not establish upstream generation availability.

For detailed engineering decisions, historical acceptance results and next steps, consult the following references:

- [Architecture and operations](../docs/architecture-and-operations.md)
- [Evaluation and benchmarks](../docs/evaluation-and-benchmarks.md)
- [Engineering history](../docs/engineering-history.md)

**Knowledge Intelligence Platform — Evidence before answers.**
