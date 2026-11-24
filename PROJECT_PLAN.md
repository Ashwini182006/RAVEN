# RAVEN Project Plan

## Initial audit (2026-11-22)

### Current architecture

- The repository is initialized on `main`, with no commits and no tracked project files.
- No frontend, backend, README, dependency manifests, configuration, database connection, or AI workflow is present.
- No existing authentication, API contracts, research processing, or tests were found.
- Node.js 22, npm 10, and Python 3.11 are available in the development environment.

### Current architecture after Phase 2A

- Frontend: React + TypeScript + Vite. `src/api.ts` calls the same-origin `/api/v1` API, with the Vite development proxy forwarding to FastAPI.
- Backend: FastAPI + Pydantic request/response schemas, organized into auth and workspace routers.
- Persistence: MongoDB through PyMongo's async client. Startup verifies connectivity and creates user, workspace, and session indexes.
- Auth: normalized email, scrypt password hashes, signed HTTP-only session cookie, and server-side session records that are revoked on logout.
- Workspaces: create/list/read/update/delete endpoints scope every database query to the authenticated owner.
- No live MongoDB URI/server is configured in the development environment; API tests use a test-only Mongo-compatible fixture. Live persistence still needs environment-level verification.

### Existing features

- None found. There is no functioning app to reuse.

### Gaps and integration considerations

- All product capabilities need to be implemented from a clean baseline.
- There are no credentials, external services, or data stores configured. AI analysis, semantic search, PDF processing, secure authentication, and user-owned data require service/API configuration before they can be real.
- Establish a frontend foundation first, while avoiding fabricated analytics or claims that processing has happened.
- Backend architecture and persistence need a deliberate follow-up design; this plan assumes FastAPI/Pydantic and MongoDB as requested, subject to deployment and credential choices.
- Generated code execution must remain disabled until isolated sandbox infrastructure is designed and available.

## Implementation phases and checklist

### Phase 1 — Foundation and application shell

- [x] Audit repository and record baseline.
- [x] Create this implementation plan and checklist.
- [x] Establish React + TypeScript + Vite project setup and design tokens.
- [x] Create public landing page and responsive application shell.
- [x] Wire primary navigation and clear, honest module states.
- [x] Add theme preference and workspace selector interactions.
- [x] Document authentication integration boundary; avoid insecure mock auth.
- [x] Run the production build; browser screen verification is blocked by the local browser environment.

### Phase 2A — Backend, authentication, and persistent workspaces

- [x] Choose/document FastAPI + Pydantic + MongoDB async API configuration and environment settings.
- [x] Add FastAPI lifespan database connection/index setup and health endpoint.
- [x] Add registration/login/logout, password hashing, HTTP-only session cookie, and server-side session revocation.
- [x] Add workspace CRUD with ownership filtering, request validation, and origin checks on state-changing requests.
- [x] Connect authentication, dashboard workspace count/list, and workspace CRUD UI to `/api/v1`.
- [x] Add user-triggered import for Phase 1 browser-only workspaces; retain the source data in the browser.
- [x] Add API tests for auth, session invalidation, validation, CRUD, and cross-account isolation.
- [x] Rebuild the frontend production bundle after API integration.
- [ ] Run browser-level smoke tests for the integrated sign-in/workspace flow when local browser access is available.
- [ ] Configure a real MongoDB service and verify startup/persistence against it.

### Phase 2B — Research library and PDF upload

- [x] Add a user-owned paper schema and workspace association.
- [x] Add private GridFS file storage, PDF validation/size/page limits, upload progress, and metadata indexes.
- [x] Extract embedded text and metadata; report processed, no-text, encrypted, and parser failure states without claiming OCR.
- [x] Add the connected library UI for upload, filtering, details, download, delete, and workspace selection.
- [x] Add API coverage for extraction, validation, detail/download/delete, summary counts, and workspace cascade cleanup.
- [ ] Verify persistence against a live MongoDB/GridFS service; no service is configured in this environment.
- [ ] Run browser-level upload/download smoke tests when local browser access is available.

### Phase 3 — Individual paper analysis

- [x] Reuse extracted paper text and persist analysis state/results inside the existing owner/workspace-scoped paper record.
- [x] Add structured sections with evidence excerpts and literal source-text validation; use explicit missing-information wording.
- [x] Add a separate configurable OpenAI Responses API provider, request timeouts, bounded paragraph-aware chunks, and final evidence combination for long text.
- [x] Add analysis, retrieval, and status endpoints with atomic per-paper concurrency protection, cached successful results, and explicit re-analysis.
- [x] Add Research Library analysis action, loading/error/retry states, structured results, evidence excerpts, and re-analysis UI.
- [x] Add mocked-provider tests for success, persistence/retrieval, re-analysis, chunking, invalid output, provider failure, empty text, owner/workspace isolation, and duplicate handling.
- [ ] Configure a real provider key/model and verify a real provider response; no paid API call was used in automated tests.
- [ ] Verify analysis persistence against live MongoDB and smoke-test the frontend in a browser when these services are available.

#### Phase 3 verification (2026-11-23)

- Backend API suite: 10 tests passed, covering Phase 1/2A regression behavior, Phase 2B PDF upload/list/download/delete/cascade behavior, analysis persistence/retrieval/re-analysis, long-text chunking, provider and malformed-output errors, empty text, ownership/workspace isolation, and duplicate-run handling.
- Frontend production build: `npm run build` passed (TypeScript project build and Vite production bundle).
- `git diff --check`: passed.
- A live OpenAI request, a configured MongoDB/GridFS database, and browser-level UI verification remain untested because those services/credentials are not configured in this workspace.

### Phase 4 — Literature synthesis and semantic search

- [x] Add configurable OpenAI embedding provider, segmentation, cached MongoDB index, and workspace-scoped cosine ranking.
- [x] Add search API and responsive frontend with scores, excerpts, workspace selection, and source-paper actions.
- [x] Add 12-section synthesis grounded in retrieved extracted text and verified Phase 3 analysis evidence.
- [x] Validate cited segment IDs and literal excerpts; persist synthesis results, history, and source revisions.
- [x] Clean up search/synthesis records on paper/workspace deletion and test owner/workspace isolation.
- [x] Update README and environment configuration example.
- [ ] Verify live MongoDB persistence, real provider calls, and browser interaction when services are configured.

#### Phase 4 verification (2026-11-23)

- Backend API suite: 14 tests passed, including Phase 2B/3 regressions and Phase 4 search/synthesis cases.
- `npm run build`: passed.
- Tests used mocked AI and embedding providers; live MongoDB, real provider requests, and browser-level checks remain unverified.
- Limitations: OpenAI-only embedding provider; PDF extraction does not retain page offsets; in-process cosine scoring is capped at 5,000 segments by default; synthesis uses broad retrieval with up to three evidence passages per selected paper.

### Phase 5 — Research Gap Miner

- [x] Reuse Phase 3 analysis, Phase 4 semantic retrieval, saved synthesis context, and extracted source text.
- [x] Generate typed candidate gaps across eight categories with explicit vs inferred evidence provenance.
- [x] Validate every citation against selected indexed segments and exact source excerpts; derive evidence strength from distinct paper support.
- [x] Persist source-versioned discovery runs and history; support selected papers, cached results, and reruns.
- [x] Add owner/workspace isolation, malformed/provider error handling, and cleanup for paper/workspace deletion.
- [x] Add responsive Research Gap Miner UI with paper selection, saved runs, evidence excerpts, source links, and novelty disclaimer.
- [x] Add API regression tests and update README.
- [ ] Verify live MongoDB, actual AI/embedding providers, and browser interactions when services are configured.

#### Phase 5 verification (2026-11-23)

- Backend API suite: 18 tests passed, including Phase 2B/3/4 regressions and Phase 5 candidate/evidence/security cases.
- Frontend `npm run build`: passed.
- Test providers were mocked. Live persistence, real provider requests, and browser UI checks remain unverified.
- Evidence strength reflects support within the selected papers, not external coverage or novelty. Deduplication compares normalized lexical titles and can miss semantic duplicates with dissimilar wording.

### Phase 6 — Contradiction Detection

- [x] Compare selected/all workspace papers using Phase 3 analyses, Phase 4 semantic evidence, and applicable saved synthesis.
- [x] Preserve claim attribution, citation excerpts, method/dataset/context/metric differences, and possible explanations.
- [x] Distinguish direct conflict, contextual difference, conditional agreement, and uncertain comparison; downgrade low-comparability direct claims.
- [x] Derive evidence-strength indicators from cited-paper breadth, structured evidence, and comparability; clearly label them as non-statistical.
- [x] Persist source-versioned runs/history with workspace isolation and paper/workspace deletion cleanup.
- [x] Add responsive comparison UI with side-by-side claims, citations, source-paper actions, history, regeneration, and researcher-verification disclaimer.
- [x] Add tests and update README.
- [ ] Verify live MongoDB, actual AI/embedding services, and browser interaction when available.

#### Phase 6 verification (2026-11-23)

- Backend API suite: 20 tests passed, including Phase 2B–5 regressions and Phase 6 multi-paper, selected-paper, single-paper, contextual, citation, persistence, failure, access-control, and cleanup cases.
- `npm run build`: passed.
- AI and embedding providers were mocked; live persistence, real provider calls, and browser smoke tests remain unverified.
- Model-generated claim paraphrases, explanations, and comparability judgments require human review; they are not claims of scientific certainty.

### Phase 7 — Research Idea Generator

- [x] Generate structured, source-linked exploratory ideas from Phase 3 analyses, Phase 4 synthesis/retrieval, and applicable Phase 5/6 records, with missing-record handling.
- [x] Validate segment IDs and quoted excerpts; verify linked gap and contradiction candidate IDs; enrich attribution using stored source metadata.
- [x] Add idea categories, provenance labels, evidence strength, feasibility indicators, and a transparent weighted exploratory score (30% evidence, 20% gap alignment, 15% relevance, 15% feasibility, 10% contribution, 10% scope; omit/renormalize gap weight when unavailable).
- [x] Persist workspace-scoped runs, history/detail APIs, source-revision cache, explicit regeneration, provider metadata, and paper/workspace cleanup.
- [x] Add responsive generator UI with eligible-paper selection, run history, regeneration, score explanations, source navigation, provenance, and the requested disclaimer.
- [x] Add mocked API tests for selected/all-paper generation, persistence/cache/rerun, single-paper evidence, invalid segment/excerpt rejection, and cleanup.
- [ ] Verify live MongoDB, actual AI/embedding services, and browser interaction when available.

#### Phase 7 verification (2026-11-23)

- Backend API suite: 21 tests passed, including Phase 2B–7 regressions and idea generation, validation, persistence/cache, rerun, history, and cleanup using mocked providers.
- `npm run build`: passed (TypeScript and Vite production build).
- `git diff --check`: passed.
- No live MongoDB/provider or browser smoke run was performed in this environment.
- Scores and idea content are exploratory model-assisted judgments, not validated measures or originality guarantees. Retrieval only cites selected-workspace indexed segments.

### Phase 8 — Autonomous Code Synthesis

- [x] Generate a structured, provenance-labeled implementation plan before generating Python project files from a selected saved Phase 7 research idea.
- [x] Include evidence, relevant paper analysis, linked gap/contradiction runs, and synthesis context where available.
- [x] Support Python framework preference, implementation scope and optional instructions; mark assumptions and missing information.
- [x] Validate file paths, duplicate paths, required files, file count, per-file and total content size, completion status, and evidence-reference IDs.
- [x] Persist owner/workspace-scoped artifacts and history, source-version-aware cache, regeneration, validation status, and paper/workspace cleanup.
- [x] Add a responsive idea selector, implementation plan, artifact file tree/viewer, clipboard copy, history and explicit unverified-code warning.
- [x] Add mocked provider tests for plan/artifact generation, validation, cache/history, invalid idea references, unsafe paths and cleanup.
- [x] Do not execute generated code, install dependencies or run commands. Code verification and safe execution remain Phase 9.
- [ ] Verify live MongoDB, actual AI provider, and browser interaction when available.

#### Phase 8 verification (2026-11-23)

- Backend API suite: 22 tests passed, including Phase 2B–7 regressions and Phase 8 planning/artifact generation, cache/history, malformed/provider errors, unsafe/duplicate paths, missing/oversized files, idea validation and cleanup.
- `npm run build`: passed (TypeScript and Vite production build).
- `git diff --check`: passed.
- Generated projects are persisted as bounded text artifacts in MongoDB, not written to the workspace filesystem.
- Provider output and file validation do not establish syntax, runtime behavior, security, scientific validity or reproducibility.
- Generated Python files, commands, and dependencies were not executed or installed.

### Phase 9 — Code Verification

- [x] Add staged artifact validation, non-executing Python AST syntax checks, and exact pinned dependency validation against an administrator-configured allowlist.
- [x] Add fixed syntax, basic Python, unit-test, and research-implementation profiles; arbitrary commands are not accepted or executed.
- [x] Add a modular rootless Docker executor requiring a local rootless Unix socket and locally present sha256-pinned image; fail closed with no host fallback.
- [x] Apply network isolation, read-only root filesystem, read-only artifact mount, non-root user, dropped capabilities, no-new-privileges, default seccomp, CPU/memory/PID/file-size/temp-space/timeout/output/concurrency limits, and container cleanup.
- [x] Add authenticated workspace-scoped reports, history, single-run retrieval, stale-run recovery, and cleanup with synthesis/paper/workspace deletion.
- [x] Add explicit frontend profile/files review and confirmation before execution, staged status, logs, limits, syntax/dependency results, and limitations.
- [x] Add mocked-executor tests for success, syntax errors, unavailable sandbox, timeouts, dependencies, paths, files/size limits, history, and cleanup. Automated tests do not execute generated code on the host.
- [ ] Verify rootless Docker, pinned image, seccomp behavior, and real sandbox smoke test in an appropriately configured Linux environment.

#### Phase 9 verification (2026-11-23)

- Backend API suite: 24 tests passed, including Phase 2B–8 regressions and Phase 9 artifact/path/file/dependency validation, syntax-only checks, mocked pass/timeout results, unavailable-sandbox fail-closed behavior, output caps, access scope, concurrency guard, history, and cleanup.
- `npm run build`: passed (TypeScript and Vite production build).
- `git diff --check`: passed.
- This Windows environment has no Docker/Podman executable. The real executor was tested only for fail-closed behavior; no real sandbox smoke test was performed.
- Security controls depend on the administrator-provided rootless Docker daemon and trusted digest-pinned image. This configuration was not available for live verification.
- The default is disabled; syntax checks may run without Docker, but execution profiles return `sandbox_unavailable` and never run code on the host.
- Actual CPU, peak-memory, and process-count usage is not sampled; the report exposes configured limits and explicit measurement limitations.

### Phase 10 — Reports, settings, security, release

- [x] Add deterministic, reviewable workspace reports assembled from saved Phase 2B–9 records, selected-idea snapshots, history, explicit finalization, and explicit new-snapshot regeneration.
- [x] Add Markdown and paginated PDF exports for finalized reports; do not advertise DOCX without a reliable dependency.
- [x] Add account-scoped research, framework, verification, report-format and report-section preferences with strict validation.
- [x] Display safe provider readiness, missing prerequisites, public sandbox limits and status; enforce the user runtime preference without bypassing server configuration.
- [x] Add integrated workspace module readiness, saved-record counts, available prerequisites, module links and saved-record activity.
- [x] Add workspace and paper deletion cleanup for final report snapshots, with report/settings indexes.
- [x] Add report, settings, workflow, ownership, export, validation and cleanup tests. Full regression suite: 25 passed; frontend production build passed.
- [ ] Live deployment, MongoDB, provider, browser and real isolated-sandbox verification (environment unavailable in this development session).

Phase 10 outcomes and current limits are documented in [README.md](README.md). No semantic-search event is shown because search requests are not persisted. User preferences do not expose or change server provider credentials. Runtime execution stays disabled unless the server operator enables and configures the supported restricted sandbox.

## Next development phase

### Phase 11 — Deployment Readiness and Live End-to-End Validation

- [x] Add authenticated, read-only deployment readiness diagnostics for backend dependencies, MongoDB connectivity/collections/indexes, GridFS, provider configuration/connectivity, HTTPS cookies, CORS, frontend build, routing, and rootless sandbox preflight. Return sanitized status only.
- [x] Add regression coverage for readiness access control, secret/host sanitization, database/index checks, missing-index blockers, provider probe behavior, and degraded local configuration.
- [x] Review operational observability, authentication rate limiting, retention/backups, and recovery requirements; document current gaps below and in README.
- [ ] Deploy/configure a supported MongoDB instance and verify indexes, report/settings persistence, and cascade cleanup against it.
- [ ] Validate an operator-configured AI/embedding provider using explicit credentials outside automated tests.
- [ ] In a supported Linux environment, validate rootless Docker daemon health and the digest-pinned Phase 9 sandbox with bounded harmless smoke artifacts; never execute them on the host.
- [ ] Exercise registration, workspace creation, paper upload, analysis/search/generation, verification, report review/export and cleanup in an authenticated browser.

#### Phase 11 implementation and verification (2026-11-23)

- `GET /api/v1/system/readiness` is authenticated and read-only. Provider connectivity uses a bounded read-only models-list request only for the exact official OpenAI host; custom hosts are not sent credentials. MongoDB checks ping the configured client and inspect expected collections and named indexes. Sandbox readiness performs only the existing bounded rootless-daemon/image preflight; it does not start a container. Diagnostic details do not include credentials or connection URIs.
- The test-only Mongo-compatible fixture exercised readiness, secret and host sanitization, expected indexes/collections, missing-index blocking, provider-check mocking, custom-host no-probe behavior, and authentication. No real service was changed or used by this test.
- Local environment review found no `.env`, no configured MongoDB/provider credentials in process environment, no listener on `127.0.0.1:27017`, and no Docker or `mongosh` executable. Consequently live MongoDB persistence/GridFS/cascade cleanup, real provider connectivity, rootless Docker isolation, and authenticated browser end-to-end validation remain blocked by unavailable deployment services and credentials.
- Production operations review: the application has bounded health/readiness checks and sanitized application logs, but no deployed metrics/alerting integration or authentication rate limiter. Session expiry has a MongoDB TTL index; no research-data retention schedule, backup policy, restore drill, or operational recovery procedure is configured or verified. Configure these at deployment before public use.
- Final checks: full backend suite passed (26 tests, including Phase 2B–10 regression coverage and the Phase 11 readiness test); `npm run build` passed; Python compile checks passed; `git diff --check` passed. Because every project file is untracked in this repository, `git diff --check` has no tracked-file content to inspect; a supplemental scan of all workspace text files found no trailing whitespace. Generated code was not executed.
- Phase 11 is **not complete** until the remaining live deployment and browser checks above run successfully.

## Dependencies

- Phase 1: Node.js and npm; React, React DOM, Vite, TypeScript, and Lucide icons.
- Phase 2A: Python, FastAPI, Pydantic v2, PyMongo Async API, and python-dotenv.
- Phase 2B: private MongoDB GridFS storage, pypdf extraction, and python-multipart.
- Phase 3: configurable OpenAI Responses API (standard-library HTTP client; no additional package).
- Later: OCR libraries, other provider adapters, embeddings, and isolated code execution infrastructure.

## Risks

- Empty repository means there is no working feature or data model to validate against.
- AI functions need a configured provider; a local or free model can be selected later.
- MongoDB is implemented but not configured in this environment; real persistence cannot be end-to-end verified until a server/URI is supplied.
- Authentication endpoints need an operational rate limit before public deployment; password reset/email verification are not included in Phase 2A.
- File storage and sandbox services are not configured.
- Upload security and generated-code execution require backend controls before enabling those workflows.

## Testing plan

- Phase 1: install dependencies, run production build, launch Vite, and verify landing/app navigation and theme behavior in a browser where available.
- Phase 2A: API contract tests cover registration/login/logout, cookie-backed session revocation, input validation, workspace CRUD, and owner isolation. Run a separate live MongoDB integration check once configured.
- Phase 2B: API contract tests cover PDF validation/extraction, paper details, downloads/deletes, summary counts, and workspace cascade cleanup. Live MongoDB/GridFS and browser smoke verification remain environment-dependent.
- Phase 3: mocked API/provider tests cover structured persistence/retrieval, re-analysis, text chunking, provider/malformed-response errors, empty text, owner/workspace boundaries, and duplicate-run protection. Real-provider, live MongoDB, and browser verification remain environment-dependent.
- Later phases: frontend interaction tests; PDF extraction fixtures; provider error tests; isolated sandbox tests; end-to-end workflow checks.
