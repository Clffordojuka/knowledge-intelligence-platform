# Engineering history

Historical development checkpoints, milestone records and validation evidence. These records preserve the previous README's engineering context; they do not claim that historical tests were rerun during documentation restructuring.

[Platform guide](../README.md) · [Frontend guide](../frontend/README.md) · [Evaluation and benchmarks](evaluation-and-benchmarks.md)

## Archived project-status record

> **Project status - December 28, 2026:** KIP has completed its core Retrieval-Augmented Generation (RAG) backend and all five planned frontend workspaces for the current MVP scope: Knowledge Sources, AI Assistant, Evaluation Analytics, System Health and Settings.
>
> The latest backend regression baseline records 1,074 passing tests and one skipped test. The frontend has passed 380 automated tests, ESLint, TypeScript, responsive browser acceptance and a local production build.
>
> Latest engineering checkpoint: `3b8936f` (Milestone 3.21.7); preserved answer-quality baseline: `4cbfd64` (December 18, 2026). KIP is a development-stage AI engineering portfolio project, not a production-certified or multi-tenant service.

## Recorded validation snapshot

| Evidence | Result |
|---|---|
| Latest backend regression baseline (Dec 24) | 1,074 passed, 1 skipped |
| Backend Ruff validation | Passed |
| Frontend regression suite (Dec 28) | 380/380 |
| Settings regression tests | 34/34 |
| Production Settings API smoke requests | 5/5 |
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

The 25 original acceptance checks establish the historical frontend shell baseline. Subsequent milestones added live document management, grounded question answering, historical evaluation analytics, independent health observations and persistent workspace preferences.

| Current validation | Result |
|---|---|
| Frontend automated regression tests (Dec 28) | 380/380 |
| Settings regression tests | 34/34 |
| Settings production gateway checks | 5/5 (one liveness, four document-list requests) |
| Preference persistence, cross-tab synchronization and reset | Passed |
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
| 3.21.7 | Settings workspace | Complete - `3b8936f` |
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
| `3b8b29f` | Dec 26 | Analytics and observability documentation |
| `3b8936f` | Dec 28 | Settings and persistent workspace preferences |

All dates in this table are in 2026.

### Subsequent engineering priorities

Milestone 3.21.7 completes the five planned MVP frontend workspaces. The next engineering priorities are broader integration validation, security, deployment hardening and operational readiness. Browser-local preferences do not provide authentication, authorization or user-account configuration.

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

## Archived frontend-status record

> **Current status - December 28, 2026:** Knowledge Sources, AI Assistant, Evaluation Analytics, System Health and Settings are implemented for the planned MVP scope. The frontend has passed 380 automated tests, ESLint, TypeScript, responsive browser acceptance and a local production build. Latest engineering checkpoint: `3b8936f` (Milestone 3.21.7).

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
