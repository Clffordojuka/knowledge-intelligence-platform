# Knowledge Intelligence Platform — Frontend

The frontend application for the Knowledge Intelligence Platform (KIP), an evidence-first platform for searching, understanding, and managing organizational knowledge.

The application provides a responsive workspace for knowledge-source management, AI-assisted question answering, evaluation analytics, and system administration.

## Architecture

The frontend is a standalone Next.js application within the KIP repository. It is designed to communicate with the existing FastAPI backend through HTTP APIs.

```text
Next.js Frontend
       |
       | HTTP / REST API (planned integration)
       |
FastAPI Backend
       |
       +-- PostgreSQL
       +-- Qdrant
       +-- Retrieval and Generation Services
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
| TanStack Query | Server-state management foundation |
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

Feature-specific pages currently provide the application structure for subsequent backend integration. They do not yet expose live backend data.

## Application Routes

| Route | Purpose |
|---|---|
| `/` | Workspace overview |
| `/documents` | Knowledge-source management |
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
│   │   ├── ui/
│   │   ├── app-header.tsx
│   │   ├── app-sidebar.tsx
│   │   ├── page-content.tsx
│   │   ├── page-header.tsx
│   │   ├── providers.tsx
│   │   └── theme-switcher.tsx
│   ├── hooks/
│   └── lib/
├── AGENTS.md
├── components.json
├── eslint.config.mjs
├── next.config.ts
├── package.json
├── package-lock.json
└── tsconfig.json
```

## Prerequisites

- Node.js 20.9 or later.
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

## Development

```powershell
npm run dev
```

Open http://localhost:3000 in a browser.

## Code Validation

Run ESLint:

```powershell
npm run lint
```

Run TypeScript validation:

```powershell
npx tsc --noEmit
```

## Production Build

```powershell
npm run build
```

The production configuration uses Turbopack with Cache Components and Partial Prefetching enabled.

Start the compiled application:

```powershell
npm run start
```

Open http://localhost:3000.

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

These results validate the frontend foundation and application shell. They do not constitute backend integration, security, accessibility certification, or load-testing results.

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
| 3.21.3 | Knowledge-source management |
| 3.21.4 | AI assistant and citation inspection |
| 3.21.5 | Analytics and evaluation dashboard |
| 3.21.6 | System health and administration |
| 3.21.7 | Backend integration, security, and end-to-end validation |

---

Knowledge Intelligence Platform — Evidence before answers.
