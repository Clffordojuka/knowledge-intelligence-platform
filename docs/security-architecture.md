# KIP security architecture and threat model

Status: proposed engineering design; implementation and verification pending.

Reviewed baseline: 9eb1a36. This review uses the supplied source inventory and
the previously supplied application, route, and RAG service code. It is not a
penetration test, a compliance assessment, or an approval to process real
confidential documents.

## Scope and security objectives

KIP is a private, single-organization knowledge platform. The proposed first
deployment supports multiple internal groups (for example HR, Finance, and IT),
not independent customer tenants. All identities, permissions, lifecycle state,
and outbound-data decisions are enforced in FastAPI; the browser is untrusted.

Protect original PDF/TXT uploads, metadata, extracted chunks, embeddings,
prompts, questions, citations, answers, evaluation artifacts, credentials,
sessions, logs, caches and backups. Prevent unauthorized disclosure and
modification, including through indirect retrieval. Preserve availability and
produce attributable, content-minimized security audit events.

Use synthetic data only until the applicable release gates below are met.
Corporate SSO, MFA, cross-organization isolation, retention schedules, hosting
region, organizational policies and compliance requirements require separate
decisions before a real confidential deployment.

## Current trust boundaries

1. Browser -> same-origin Next.js gateway -> FastAPI. A rewrite is routing,
   not authentication. Direct backend calls must receive the same protections.
2. FastAPI -> PostgreSQL: authoritative document/chunk records; future identity
   and authorization state.
3. FastAPI -> private upload storage: original files and ingestion operations.
4. FastAPI -> Qdrant and local ranking models: searchable derived content.
5. Uploaded evidence -> model prompt: document text is untrusted data.
6. FastAPI -> OpenAI: an external processing boundary for question and evidence.
7. API, jobs, logs, evaluation artifacts and backups -> operators: privileged
   operational access, separate from normal application users.

The review did not inspect the effective production firewall, TLS, database
grants, filesystem ACLs, provider account retention configuration, backup
handling or every parser/caching path. Their protections are unverified.

## Source findings and risk register

Priorities are provisional for a deployment with confidential documents.
Critical means a blocker to any such deployment; High requires mitigation
before that capability may process confidential data.

| ID | Priority | Observation and impact | Required control |
| --- | --- | --- | --- |
| KIP-S01 | Critical | `app/main.py`, API routes and dependencies: no authenticated principal is required in reviewed document, question and analytics routes. | Server-side authentication; protected route inventory and deny-by-default access. |
| KIP-S02 | Critical | `database/models.py`, `document_query_service.py`: no access ownership/group relationship; list rows and total count are unscoped; detail and retry select by supplied ID. | Apply object authorization before reads, counts and mutations; permissions never originate in the request body. |
| KIP-S03 | Critical | `rag_service.py`, `pipeline.py`, `semantic_search.py`, `bm25_search.py`: missing filters currently mean whole-corpus search. | Resolve server-authorized document scope before any retrieval; apply before ranking in both branches; empty scope never widens. |
| KIP-S04 | High | `vector_store/indexing.py`: vector payloads contain raw chunk text, filenames and section/page metadata. Semantic search parses this payload as evidence; stale/mismatched payloads may contaminate results. | Limit vector payloads to essential provenance where feasible; authoritative relational rehydration and validation before ranking/context; private network and service credentials; integrity reconciliation. |
| KIP-S05 | High | `context_expansion.py` constrains document, section, chunk index and processing state but has no permission check. `citations.py` checks registry IDs, not user entitlements. | Revalidate authorized provenance and eligibility across expansion, assembly, citations and responses; deny on mismatch. |
| KIP-S06 | High | `generation/prompts.py` passes question and evidence to the provider; `providers/openai.py` does not explicitly disable response storage. | Apply classification/provider policy before generation, including question handling; explicit store=false; verify contractual/technical retention settings; fail closed on prohibited external transfer. |
| KIP-S07 | High | `documents.sha256` is globally unique; `document_service.py` checks globally and raises duplicate conflict. This may reveal inaccessible document existence. | Scope deduplication to a defined authorization boundary, prevent metadata/existence disclosure and preserve race-safe uniqueness within that boundary. |
| KIP-S08 | High | Analytics routes expose registered report details without a dedicated permission. Existing registry reduces arbitrary file access but report content may be sensitive. | Dedicated analytics entitlement; publish only approved datasets and artifacts; do not reuse private reports as public examples. |
| KIP-S09 | High | `core/logging.py` allowlists extra fields but emits record.getMessage(); storage cleanup can log a filesystem path. | Use fixed event messages and typed allowlisted metadata; audit exception handling and access logs; exclude credentials, document content, full questions and answers. |
| KIP-S10 | High | Existing size and type checks in `storage.py` are useful but do not establish parser safety, malware protection or per-user resource limits. | Upstream request bounds, bounded parsing, sandbox or isolation where warranted, scanning/quarantine, quotas, request rate/concurrency limits and safe timeouts. |
| KIP-S11 | High | Prompt explicitly treats evidence as untrusted and validates generated citation IDs; this is not proof against injection or unsupported claims. | Adversarial tests, bounded untrusted evidence, risk-aware input/output checks, abstention and no model authority to grant access or execute actions. |
| KIP-S12 | High | Original uploads, plaintext chunks and vectors have distinct lifecycles; historical orphan vectors were observed. Deletion/retention controls are not demonstrated. | Immediate denial after deletion/revocation, verified purge of derived data, lifecycle reconciliation, cache invalidation, backup retention controls. |
| KIP-S13 | High (unverified) | Configuration includes development defaults; connection code does not demonstrate deployed encryption or least privilege. | Isolated secrets, authenticated private service connections, TLS outside local dev, encrypted storage/backups, production fail-closed config, dependency and secret checks. |
| KIP-S14 | High | Same-origin fetch uses no-store and credentials, but no identity-bound cache lifecycle or workspace protection is demonstrated. | Server authentication, sensitive HTTP no-store headers, session-aware query keys and clearing on session transitions; protect cached navigation/response state. |

## Access model

Roles and document grants are separate. The following initial semantics are
proposed; approved user accounts are managed by an administrator. No open
registration. Group ownership is the initial boundary rather than a
user-controlled list of raw document UUIDs.

| Actor | Platform permissions | Document permissions |
| --- | --- | --- |
| Anonymous | Minimal liveness, login and necessary login bootstrap only | None |
| Reader | Use approved workspaces | Read/search/cite only documents in authorized groups |
| Contributor | Reader capabilities; upload/retry within permitted groups | Read plus manage documents within granted write scope |
| Administrator | Manage users, group memberships, operational settings and authorized audit/diagnostics | No automatic read of content; explicit group grants required |

Role permission alone must not imply object permission. For a contributor,
group membership and group-level write rights must be checked. Restrict
permission management to authorized administrators; audit grant changes,
including self-grants, and review separation-of-duties requirements with the
organization. A trusted installation operator is outside the application role
model. Analytics is a separate explicit entitlement.

Initial model: users, server-side sessions, groups, memberships and document
ownership/grants. Design the schema to support extension, but do not add
multi-tenancy or unnecessary platform entities now. Legacy documents lacking
ownership remain inaccessible until deliberately assigned. New uploads require
a permitted destination group. Avoid automatically granting legacy documents to
every user or copying production data into test databases.

## Authentication design

For this first standalone deployment, propose admin-provisioned local accounts
and revocable opaque server-side sessions. External OIDC/enterprise SSO and MFA
should be evaluated before broader organizational rollout. Use an established
Argon2id password library, salted password hashes, a cryptographically random
session credential, and only a digest of the session credential in PostgreSQL.
Never log passwords, raw tokens or session cookies.

Expose login, logout and current-session endpoints through the exact
same-origin gateway. Production cookies must be HttpOnly, Secure, host-only
(no Domain), Path=/ and appropriate SameSite settings. Local HTTP development
must be explicitly limited to loopback and synthetic data. Enforce CSRF
protection (session-bound token and trusted Origin verification for unsafe
browser methods, including login handling), idle and absolute expiry, session
rotation and revocation; enforce account-disabled state on every private
request. Rate-limit authentication and use generic credential-failure
responses. Bootstrap the first administrator locally with interactive secret
input, never hardcoded credentials or a public bootstrap endpoint.

Backend authorization is required regardless of frontend navigation. Use 401
for unauthenticated access, 403 for lack of action permission, and a consistent
404 for inaccessible or missing object identifiers where existence is
sensitive. Public liveness must expose minimal information; operational
readiness details and API documentation require an intentional deployment
policy. Tests should reflect these changed contracts.

## Permission-aware RAG contract

1. Validate session and requested action. Resolve eligible, authorized
   document IDs from authoritative PostgreSQL records, including current
   permissions and completed/indexed publication state.
2. An all-sources request means all eligible *authorized* sources, not the
   full database. Explicit document selection must be a subset of authorized
   eligible documents. Deny an inaccessible/missing member of a selection
   without revealing which private resource exists. Never silently broaden.
3. An empty authorized scope produces a safe abstention without calling
   semantic search, BM25 or generation. Authorization lookup failure returns
   a safe failure; it never becomes unrestricted search.
4. Apply scope before Qdrant ranking and before PostgreSQL corpus selection.
   Rehydrate and check chunk/document identity and status against authoritative
   records; do not trust text or ACL data merely because it came from Qdrant.
5. Verify scope again for fusion/reranking, expansion and context assembly.
   Expansion must not add sources outside the authorized document scope.
   A mismatched or orphaned vector must not enter generation.
6. Recheck permissions/eligibility and external-transfer policy immediately
   before provider submission. Reject unauthorized evidence, not just
   unauthorized citations. Validate citation provenance and recheck
   authorization before returning results. Define and test in-flight
   revocation semantics: after a committed revocation new requests must deny;
   no response should disclose evidence found revoked before release.
   Data already transmitted to an external provider cannot be recalled.
7. Keep user scope out of shared response caches. Clear or isolate client
   state on login/logout/account changes. Use source revision/permission
   change events and reconcile vector state.

Internal offline evaluation scripts may retain explicit full-corpus access
only in separately controlled synthetic/test environments. They must not
become a fallback for unauthenticated API requests.

## Privacy and document lifecycle

Use classification and explicitly approved provider policy separate from
document access. Proposed labels: internal, confidential and restricted,
plus a synthetic development fixture policy. Default-deny external transfer
when classification is unknown or policy is not configured. Restricted
content must not leave the approved environment. Do not silently substitute
an unrestricted provider when the approved one is unavailable.

Minimize context and metadata sent externally; apply an explicit provider
privacy setting even when a document is authorized for the user. Review both
interactive generation and semantic evaluation paths. Add input sensitivity
and output controls proportionate to the organization's needs; document
limitations and false positives. Never describe classification, regex-based
redaction or prompt instructions as guarantees against leakage.

Protect raw, relational and vector storage and their backups. Define retention
and deletion policies with the organization: revoke visibility immediately,
propagate tombstones, remove or reconcile raw files, chunks and vector points,
invalidate derived caches, verify cleanup, and track failures. Backup
retention and deletion semantics require an explicit operator policy.
Duplicate detection must not reveal cross-boundary document existence.

## Security audit events

Record authentication outcomes, logout/revocation, account and membership
changes, document access decisions, upload/reindex/deletion, query authorization
and provider policy decisions. Include timestamp, actor ID when available,
action, target ID when appropriate, decision, reason code and correlation ID.
Limit access and retention; avoid secrets, evidence text, raw prompts,
unnecessary filenames and answers. Audit storage reliability and alert on
abnormal patterns; protect audit records from ordinary user modification.
Do not treat the existing structured operational logs as a complete audit trail.

## Acceptance criteria and implementation sequence

All security tests use isolated services and synthetic documents. Preserve
the previous functional regression baseline through authenticated fixtures
and explicit intentional contract changes. Never bypass authorization merely
to make old tests pass.

| Gate | Required evidence |
| --- | --- |
| A: identity | Migration upgrade on an empty disposable database and representative legacy schema; password hashes not plaintext; no default account; correct bootstrap; login/logout/current-session; generic failed login; session expiry/rotation/replay/revocation and disabled users; CSRF rejection; per-user rate controls; direct and gateway 401; secure production cookie settings. |
| B: authorization | Two groups, readers and contributors, administrator without a document grant, mixed membership and zero-access identity. List totals and pagination scoped; unauthorized detail and retry indistinguishable from missing; unauthorized mutation leaves DB/files/vectors unchanged; invalid selection rejected; grant changes take effect; duplicate detection has no cross-boundary disclosure. |
| C: retrieval | Inject a unique synthetic marker into Finance and HR documents. Test unrestricted, single- and multi-document scopes in both search branches, fusion, reranking, expansion, assembly and citation output. Instrument deterministic provider input: unauthorized marker never reaches it. Zero scope calls no search or provider. Test forged/stale/orphaned payloads, revoked grants and authorization-store errors. |
| D: confidentiality | Inspect test provider calls for store=false, approved scope and classification policy; denied transfer never calls SDK. Verify no raw session tokens, credentials, markers or questions in unintended logs/caches/errors. Validate private DB/vector interfaces and deployment secret/TLS configuration. Test lifecycle/purge and orphan reconciliation with disposable resources. |
| E: guardrails | Synthetic indirect injection, multi-chunk malicious instructions, misleading citation IDs, unsupported answers, oversized/malformed inputs, provider failure and resource limits. Measure benign-case regressions and document residual risk; never rely only on a prompt. |
| F: release | Existing backend, browser, frontend and full-stack regressions pass with explicit security fixtures; adversarial suite passes; dependency/secret review and deployment/backup review completed; residual risks accepted by responsible owner; real provider and organization data policies verified before confidential use. |

Implementation stages:

1. Audit and threat model (this document).
2. Identity/session foundation, security configuration, authentication endpoints,
   bootstrap, and default-deny route policy with test fixture transition.
3. Group permissions, document ownership, list/detail/upload/reindex and
   duplicate semantics.
4. Authorized retrieval and end-to-end evidence provenance.
5. Provider privacy, storage protection and document lifecycle.
6. Ingestion hardening and prompt injection defense.
7. Input/output guardrails and security audit events.
8. Adversarial regression and deployment review.

Authentication-related audit hooks, safe logging and deterministic no-provider
test fixtures belong in the early phases, not only the final gate. Each
intermediate implementation remains development-only until all applicable gates
are satisfied.

## Engineering references

- OWASP API Security Top 10, Broken Object Level Authorization:
  https://api-security.owasp.org/editions/2023/en/0xa1-broken-object-level-authorization/
- OWASP RAG Security Cheat Sheet:
  https://cheatsheetseries.owasp.org/cheatsheets/RAG_Security_Cheat_Sheet.html
- OWASP Password Storage Cheat Sheet:
  https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html
- OWASP Cross-Site Request Forgery Prevention Cheat Sheet:
  https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html
- OpenAI API data controls:
  https://developers.openai.com/api/docs/guides/your-data
- OpenAI conversation state and response storage:
  https://developers.openai.com/api/docs/guides/conversation-state

This document is a proposed engineering acceptance baseline, not a security
certification. Revisit it when the intended deployment, identity provider,
classification requirements, authorization model, or generation provider
changes.
