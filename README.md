# RAVEN

**From Research Papers to Research Discovery.**

RAVEN is an AI-assisted research platform foundation for organizing scientific papers, synthesizing literature, surfacing research directions, and tracking implementation work.

## Current status

Phase 1 provides the landing page and responsive React/TypeScript shell. Phase 2A adds authentication and persistent workspaces. Phase 2B adds private PDF storage in MongoDB GridFS, metadata/text extraction, and the workspace research library. Phase 3 adds evidence-linked individual paper analysis. Phase 4 adds workspace-scoped semantic search and persisted literature synthesis. Phase 5 adds reviewable, source-backed research gap candidates. Phase 6 adds contextual, evidence-linked contradiction detection. Phase 7 generates source-linked exploratory research ideas. Phase 8 creates structured Python implementation drafts. Phase 9 adds syntax/dependency verification and a fail-closed isolated execution path. Phase 10 adds integrated workflow status, persistent user preferences, reviewable saved reports, and Markdown/PDF export.

See [PROJECT_PLAN.md](PROJECT_PLAN.md) for the audit, phases, checklist, risks, and testing plan.

## Run locally

Requires Node.js 20+, Python 3.11+, npm, and a MongoDB server. The frontend uses a Vite development proxy to send `/api` requests to FastAPI on port 8000.

```sh
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements-dev.txt
```

RAVEN reads one environment file at the project root: `RAVEN/.env` (alongside this README), even when the backend is started from the `backend` directory. The file is gitignored. If it does not exist, create it from the checked-in template with `Copy-Item .env.example .env`. Generate a signing secret with `python -c "import secrets; print(secrets.token_urlsafe(48))"` and set it as `RAVEN_AUTH_SECRET`; it must contain at least 32 bytes. Set `MONGODB_URI` to your MongoDB server; the default expects MongoDB on `127.0.0.1:27017`.

For Groq text generation, put your key in the root `.env` as `GROQ_API_KEY=...`. Do not put it in frontend files, `VITE_*` variables, source code, or logs. The app uses the existing server-side Responses provider with `RAVEN_AI_PROVIDER=groq`, `RAVEN_AI_MODEL=openai/gpt-oss-120b`, and `RAVEN_AI_BASE_URL=https://api.groq.com/openai/v1/responses`. These values are configurable in `.env`; `RAVEN_AI_API_KEY`, when set, takes precedence over `GROQ_API_KEY`. No additional Groq SDK is required.

To use OpenAI for analysis and synthesis, set `RAVEN_AI_PROVIDER=openai`, `RAVEN_AI_MODEL=gpt-4.1-mini`, and `RAVEN_AI_BASE_URL=https://api.openai.com/v1/responses` in the root `.env`, then provide the key as `OPENAI_API_KEY=...`. When `OPENAI_API_KEY` is present, it is used exclusively for OpenAI (even if empty); if it is absent, `RAVEN_AI_API_KEY` is used as a fallback. The existing Responses provider sends strict JSON Schema output and keeps the key server-side. `gpt-4.1-mini` supports the Responses API and Structured Outputs. Keep `GROQ_API_KEY` if you want to switch back by changing the provider settings.

Groq's key enables individual paper analysis, literature synthesis generation, gap and contradiction analysis, idea generation, and code-plan/artifact generation. Semantic search and evidence-retrieval workflows use a separate Jina AI embeddings key in `RAVEN_EMBEDDING_API_KEY`; the Groq key is never sent to Jina. Get a Jina key from [Jina's Embeddings API page](https://jina.ai/embeddings/) (API Key & Billing). Its free-key tier currently allows 100 requests/minute and 100,000 tokens/minute; account free-token availability and limits can change. Library/workspace management, report review/export, settings, and syntax-only verification can be used without an embeddings key. Runtime code execution still requires the separately configured isolated sandbox and remains disabled by default.

PDF uploads use `RAVEN_MAX_PDF_UPLOAD_BYTES` (20 MiB default), `RAVEN_MAX_PDF_PAGES` (500), and `RAVEN_MAX_PDF_TEXT_CHARS` (2,000,000). PDFs are stored in the `raven_papers` GridFS bucket. Scanned PDFs without embedded text remain available and are marked `no_text`; OCR is not performed.

Individual paper analysis requires a configured AI key and `RAVEN_AI_MODEL`. `RAVEN_AI_PROVIDER` supports `openai` and `groq`; OpenAI uses `OPENAI_API_KEY` when present (otherwise `RAVEN_AI_API_KEY`), while Groq uses `RAVEN_AI_API_KEY` or `GROQ_API_KEY`. The Responses endpoint defaults to the provider selected by `RAVEN_AI_PROVIDER`; both endpoints must use HTTPS. `RAVEN_AI_TIMEOUT_SECONDS` defaults to 120. Long papers use character-bounded chunks controlled by `RAVEN_ANALYSIS_CHUNK_CHARS` (50,000) and `RAVEN_ANALYSIS_MAX_CHUNKS` (40); character counts approximate token budgets, so tune these values to the selected model's context window. Analysis makes one provider request per chunk plus a combining request; review provider costs and data-processing terms before enabling it for sensitive documents.

Phase 4 synthesis also requires the AI settings above and semantic retrieval. `RAVEN_EMBEDDING_PROVIDER` supports `jina` and `openai`; this setup uses Jina's OpenAI-compatible embeddings request/response format through the existing server-side HTTP client. Defaults are `RAVEN_EMBEDDING_MODEL=jina-embeddings-v5-text-small` and `RAVEN_EMBEDDING_API_URL=https://api.jina.ai/v1/embeddings`. Set the Jina key separately in `RAVEN_EMBEDDING_API_KEY`. Jina's retrieval model receives `retrieval.passage` for indexed paper segments and `retrieval.query` for user searches. OpenAI embeddings remain available by setting the provider, model, URL, and key; its key fallback only applies when both the generation and embeddings providers are OpenAI. Segment size/overlap, batch size, timeout, and maximum indexed passages are controlled by `RAVEN_SEARCH_SEGMENT_CHARS`, `RAVEN_EMBEDDING_BATCH_SIZE`, `RAVEN_EMBEDDING_TIMEOUT_SECONDS`, and `RAVEN_MAX_SEMANTIC_SEARCH_SEGMENTS`. Search indexes are lazily built and cached in MongoDB. Application-side cosine ranking supports up to 5,000 indexed passages by default.

Start MongoDB first. From the RAVEN project root, start the backend with this exact command in a terminal where `.venv` is active: `python -m uvicorn app.main:app --app-dir backend --reload --port 8000` (equivalently, `npm run dev:api`). In another terminal, run `npm install` once and then `npm run dev`. The frontend is served at `http://localhost:5173`; API documentation is at `http://127.0.0.1:8000/docs`, and the health endpoint is `http://127.0.0.1:8000/api/v1/health`.

For production, use HTTPS and set `RAVEN_COOKIE_SECURE=true`. Do not commit `.env` or expose the auth secret.

Create a production frontend build with `npm run build`; preview it with `npm run preview`.

Run API contract tests with `npm run test:api` while the Python environment is active. The test suite uses a test-only Mongo-compatible fixture; runtime storage is MongoDB, and a live MongoDB service is required for deployment verification.

## Architecture

- `src/App.tsx`: public landing page, authenticated shell, account/workspace interactions, dashboard, research workflow, research library, semantic search, synthesis, gap and contradiction discovery, idea generation, code synthesis/verification, reports, and settings.
- `src/AuthPage.tsx`: registration/login experience.
- `src/api.ts`: same-origin API client and typed contracts for workspace research, reports, settings and existing modules, including upload progress.
- `src/styles.css`: responsive design system and light/dark theme variables.
- `src/main.tsx`: React entry point.
- `vite.config.ts`: React plugin and local API proxy.
- `backend/app`: FastAPI routes, request/response schemas, MongoDB connection, ownership checks, authentication, PDF extraction, analysis/retrieval/generation services, Phase 9 verification, and Phase 10 workflow/report/settings integration.
- `backend/tests`: API/authentication/workspace/paper-library/analysis/search/synthesis/gap/contradiction/idea/code-synthesis/verification/report/settings/workflow tests. Mongo/GridFS, AI provider, embedding and sandbox fixtures are test-only.

Phase 8 verification: backend suite passed 22 tests, including Phases 2B–7 regressions and Phase 8 mocked provider cases. `npm run build` and `git diff --check` passed. Generated files were not executed, and dependencies were not installed. Live MongoDB, real provider requests, and browser interaction remain unverified.

## Phase 2A API

- `POST /api/v1/auth/register`, `POST /api/v1/auth/login`, `GET /api/v1/auth/me`, `POST /api/v1/auth/logout`
- `GET/POST /api/v1/workspaces`, `GET/PATCH/DELETE /api/v1/workspaces/{workspace_id}`
- `GET /api/v1/health`

## Phase 2B API

- `GET /api/v1/papers/summary`
- `POST /api/v1/workspaces/{workspace_id}/papers` (multipart PDF upload)
- `GET /api/v1/workspaces/{workspace_id}/papers?limit=100&skip=0`
- `GET /api/v1/workspaces/{workspace_id}/papers/{paper_id}`
- `GET /api/v1/workspaces/{workspace_id}/papers/{paper_id}/download`
- `DELETE /api/v1/workspaces/{workspace_id}/papers/{paper_id}`

Paper access is scoped to the authenticated owner and workspace. Upload checks the extension, content type, signature, size, and page limit. Extraction status distinguishes processed text, no embedded text, encrypted files, and parser failures. Live GridFS persistence still needs verification against a configured MongoDB service.

## Phase 3 API

- `POST /api/v1/workspaces/{workspace_id}/papers/{paper_id}/analysis` starts analysis; send `{"rerun": true}` to re-analyze. Completed results are reused when `rerun` is false.
- `GET /api/v1/workspaces/{workspace_id}/papers/{paper_id}/analysis` retrieves the saved analysis or `not_started` state.
- `GET /api/v1/workspaces/{workspace_id}/papers/{paper_id}/analysis/status` retrieves current status.

The analysis object is embedded in the existing paper record and includes owner/workspace/paper identifiers, title, sections, status, provider/model, and timestamps. Every non-missing result other than the authoritative extracted PDF title must include evidence quotes that match the extracted source text; missing content is explicitly labeled. Provider errors are sanitized and stored as failed status. Analysis runs synchronously per request, using an atomic MongoDB claim to avoid duplicate work and a 15-minute stale-run lease. Automated tests use a mocked provider; a real provider call, live MongoDB persistence, and browser interaction have not been verified here.

Analysis sections include summary, objective, problem, research questions, methodology, methods, data sources, findings, results, contributions, author-stated limitations/future work, technologies/tools, and keywords. Evidence matching and structured validation reduce unsupported output but do not guarantee scholarly correctness; researchers should verify claims against the original paper.

### Phase 3 verification

The backend API suite passed 10 tests, including Phase 2B regressions and mocked-provider analysis cases. `npm run build` and `git diff --check` passed. No real OpenAI call or live MongoDB/GridFS/browser test was performed because credentials and services are not configured in this workspace.

Phase 4 API endpoints are `POST /api/v1/workspaces/{workspace_id}/semantic-search`, `POST /api/v1/workspaces/{workspace_id}/syntheses`, `GET /api/v1/workspaces/{workspace_id}/syntheses?limit=10`, and `GET /api/v1/workspaces/{workspace_id}/syntheses/{synthesis_id}`. Search indexes are stored in `paper_segments`; saved synthesis records are stored in `syntheses`. All endpoints enforce authenticated owner and workspace scope. Search indexes are cleaned up when a paper or workspace is deleted.

Synthesis covers 12 requested sections and validates each citation against a retrieved segment ID and a literal source excerpt. The server fills paper titles, page references, and analysis section names from indexed records; unavailable page references remain null. Unsupported sections must explicitly state that evidence is insufficient. This evidence validation improves traceability but cannot guarantee scholarly correctness.

Phase 4 limitations: page numbers are unavailable because PDF extraction does not preserve page-to-text positions; synthesis uses a broad retrieval query and at most three passages per selected paper; cosine ranking runs in the application and defaults to a 5,000-segment cap. OCR is not performed. Backend tests use mock providers; no real provider call, live MongoDB persistence, or browser interaction was performed.

Phase 4 verification: backend API suite passed 14 tests (including Phase 2B/3 regression tests), and `npm run build` passed. See [PROJECT_PLAN.md](PROJECT_PLAN.md) for phase status.

## Phase 5 — Research Gap Miner

`POST /api/v1/workspaces/{workspace_id}/gap-discoveries` generates candidates from all eligible papers or an optional selected set (`paper_ids`, maximum 20). Send `{"rerun": true}` to create a new run instead of reusing a completed result for the same source revision. `GET /api/v1/workspaces/{workspace_id}/gap-discoveries?limit=10` lists history; `GET /api/v1/workspaces/{workspace_id}/gap-discoveries/{discovery_id}` retrieves a run.

The miner reuses the Phase 4 segment index and embeddings for retrieved source passages, and may use the most recent applicable saved synthesis as context. Existing Phase 3 analysis sections supply methods, data, findings, limitations, and author-stated future work. Candidate citations must match a retrieved segment ID and source excerpt; paper IDs, titles, page numbers, sections, and source types are filled from those stored segment records. Out-of-scope IDs, unknown segments, and non-matching excerpts are rejected. Near-duplicate candidates in the same category are collapsed by normalized title-token overlap.

Supported categories are methodological, dataset, research context, evaluation, technology, application, knowledge, and future research. The server derives evidence basis from verified references: analysis evidence in `limitations`/`future_work` sections is labeled as author-reported; multiple cited papers establish a cross-paper pattern; a single paper is labeled evidence-based inference. Evidence strength is deterministic: three or more supporting papers is strong, or two papers with explicit author-reported evidence; two supporting papers is moderate; one is limited. Each result includes the strength explanation and count of distinct supporting papers. These scores describe breadth of support in the selected workspace, not certainty or novelty.

Discovery runs are stored in `gap_discoveries`, scoped by owner/workspace, with selected paper IDs, candidate evidence, provider/model, source revision, status, and timestamps. Runs are removed when a referenced paper or workspace is deleted. The UI supports selecting papers, viewing saved runs, regenerating, reviewing structured cards and opening source PDFs. It warns that candidates require independent literature review. No systematic contradiction detection or novelty verification is included.


### Phase 5 verification

The backend suite passes 18 tests, including Phase 2B, 3, 4 regressions and Phase 5 tests for multi-paper/single-paper discovery, duplicate suppression, explicit author limitations, citation validation, persistence, caching, regeneration, provider/malformed-output failures, ownership, and deletion cleanup. The frontend production build passes. AI and embedding providers are mocked; live MongoDB, paid provider calls, and browser interaction are not verified. Gap deduplication is lexical and can miss semantically similar candidates with different wording; only indexed/retrieved passages are citation targets.

The next planned phase after Phase 5 was Phase 6 — Contradiction Detection.

## Phase 6 — Contradiction Detection

- `POST /api/v1/workspaces/{workspace_id}/contradiction-detections` compares all eligible papers or selected `paper_ids` (maximum 20); use `{"rerun": true}` to create a new saved run.
- `GET /api/v1/workspaces/{workspace_id}/contradiction-detections?limit=10` lists history.
- `GET /api/v1/workspaces/{workspace_id}/contradiction-detections/{detection_id}` retrieves one saved run.

The detector reuses Phase 4 semantic segments and embeddings, Phase 3 analysis fields, and an applicable saved Phase 4 synthesis. Claim statements are labeled as AI paraphrases; each source reference carries the exact excerpt, segment, paper, section/source type, and page number only when available. Invalid segment IDs or excerpts are rejected. A proposed direct conflict is downgraded to uncertain if cited claims do not have both supporting and opposing positions, or if comparability is low. Contextual differences and conditional agreements are preserved as distinct classifications.

Evidence strength is derived from distinct cited papers, distinct structured findings/results segments, and the model's comparability assessment: strong requires at least three papers, high comparability, and at least two structured finding/result segments; moderate requires at least two papers and high or moderate comparability; other candidates are limited. It is not statistical certainty. Runs are stored in `contradiction_detections` with workspace/owner, selected papers, source revision, status, candidates, provider/model, and timestamps. Records are removed when a referenced paper or workspace is deleted. The UI provides side-by-side claims, source excerpts, contextual differences, possible explanations, comparability, history, regeneration, and the requested researcher-verification disclaimer. No global literature coverage or scientific certainty is claimed.

### Phase 6 verification

The backend suite passes 20 tests, including Phase 2B–5 regressions and Phase 6 tests for multi-source and selected-paper comparisons, single-paper handling, contextual downgrading, conditional agreement, deduplication, citation validation, caching/history/regeneration, provider failures, isolation, and cleanup. `npm run build` passes. AI/embedding providers are mocked; live MongoDB, real API calls, and browser interaction are unverified. Claim wording, contextual explanations, and comparability depend on model interpretation and must be checked against the original papers.

## Phase 7 — Research Idea Generator

`POST /api/v1/workspaces/{workspace_id}/research-ideas` generates ideas from all eligible papers or selected `paper_ids` (maximum 20). Set `rerun` to true to force regeneration. `GET /api/v1/workspaces/{workspace_id}/research-ideas?limit=10` lists saved runs and `GET /api/v1/workspaces/{workspace_id}/research-ideas/{generation_id}` retrieves one. The endpoint requires authenticated workspace ownership and selected-paper membership.

The generator reuses Phase 3 analysis, Phase 4 semantic retrieval and the latest applicable synthesis, plus up to two applicable completed gap-discovery and contradiction-detection runs. Missing Phase 5/6 data is allowed and never fabricated. Each emitted idea requires a citation; the server resolves its paper/title/page/section/type and checks the quoted excerpt against a retrieved stored segment. Saved insight links must match applicable candidate IDs. Method, data, and metric suggestions carry `source_supported` or `ai_generated_suggestion` provenance. Runs store source revision, provider/model, related run IDs, status and ideas in `research_ideas`, with source-version cache reuse and cleanup on paper/workspace deletion.

The assessment rubric is exploratory: evidence coverage 30%, saved-gap alignment 20%, relevance 15%, feasibility 15%, contribution 10%, and scope clarity 10%. Without an applicable Phase 5 candidate, gap alignment is omitted and the remaining weights are renormalized. Coverage and gap scores are server-derived; the other criteria are subjective provider ratings. Scores do not establish originality, feasibility, or success. See [PROJECT_PLAN.md](PROJECT_PLAN.md) for verification status and limitations.

## Phase 8 — Autonomous Code Synthesis

`POST /api/v1/workspaces/{workspace_id}/code-syntheses` accepts `idea_generation_id`, `idea_id`, optional `framework` (`auto`, `none`, `numpy`, `pandas`, `scikit-learn`, `pytorch`, `tensorflow`, or `fastapi`), `implementation_scope`, optional `instructions`, and `rerun`. The selected idea must belong to a completed Phase 7 generation in the same owner/workspace scope. `GET /api/v1/workspaces/{workspace_id}/code-syntheses?limit=10` lists history; `GET /api/v1/workspaces/{workspace_id}/code-syntheses/{synthesis_id}` retrieves a saved run.

Synthesis first creates a structured, provenance-labeled implementation plan, then generates project files from that plan. It uses the selected idea, verifies its cited excerpts against stored indexed paper segments, and includes relevant Phase 3 analysis and linked Phase 4–6 context when saved. Artifacts are bounded text documents stored in MongoDB's `code_syntheses` collection and are never written to arbitrary filesystem paths. Validation rejects traversal/absolute/duplicate paths, missing planned files, incomplete artifacts, invalid evidence IDs, and excessive file counts or content size. Python drafts require Python source, `README.md`, and `requirements.txt`.

The Code Synthesis screen supports idea selection, Python framework preference, implementation instructions, plan and assumption review, a project file tree and viewer, clipboard copy, history, and the explicit unverified-code warning. No generated code, shell command, or dependency installation is run. Syntax/runtime checks and isolated execution belong to Phase 9.

Provider output and structural validation cannot establish code correctness, runtime behavior, security, scientific validity or reproducibility. Live MongoDB/provider/browser verification remains environment-dependent.

## Phase 9 — Code Verification and Safe Execution

`POST /api/v1/workspaces/{workspace_id}/code-syntheses/{synthesis_id}/verify` accepts only a fixed `profile`: `syntax_only` (default), `basic_python`, `unit_tests`, or `research_implementation`. There is no command or argument field. `GET /api/v1/workspaces/{workspace_id}/code-verifications?limit=10` lists reports; `GET /api/v1/workspaces/{workspace_id}/code-verifications/{verification_id}` retrieves one. Runs and logs are owner/workspace-scoped and are removed when their source paper, synthesis, or workspace is deleted.

Python syntax uses bounded, non-executing AST parsing. Requirements must use exact pinned `name==version` lines, and execution is rejected unless every dependency appears in the administrator allowlist. RAVEN never installs packages. The Docker executor requires `RAVEN_SANDBOX_ENABLED=true`, an explicit rootless local Unix socket (`RAVEN_SANDBOX_DOCKER_HOST=unix:///run/user/<uid>/docker.sock`), and a locally present SHA-256-pinned image (`RAVEN_SANDBOX_IMAGE`). It checks that the daemon reports rootless mode and uses `--pull=never`. The container has no network, a read-only root filesystem and artifact mount, non-root UID, dropped capabilities, no-new-privileges, Docker's default seccomp profile, and configured CPU, memory, PID, file-size, temporary storage, timeout, output and per-process concurrency limits. Only a temporary directory containing validated artifacts is mounted.

Sandbox execution is disabled by default. Limits are configured with `RAVEN_SANDBOX_TIMEOUT_SECONDS` (30s, max 120), `RAVEN_SANDBOX_MEMORY_MB` (256 MiB, max 1 GiB), `RAVEN_SANDBOX_CPU_LIMIT` (0.5, max 2 CPUs), `RAVEN_SANDBOX_PID_LIMIT` (64), `RAVEN_SANDBOX_OUTPUT_BYTES` (64 KiB combined), `RAVEN_SANDBOX_TMP_MB` (32 MiB), `RAVEN_SANDBOX_MAX_CONCURRENT` (2 per backend process), and exact pinned `RAVEN_SANDBOX_ALLOWED_PACKAGES` entries. See `.env.example` for the defaults. If Docker, the rootless check, or the pinned image is unavailable, the report records `sandbox_unavailable`; code is never run on the host.

The verification screen requires an explicit profile selection and confirmation before runtime execution, identifies the files available to each profile, and reports syntax, dependencies, logs, exit status, timeout, resource-limit status, sandbox configuration and limitations. Runtime CPU/peak-memory/process metrics are not sampled; configured limits are reported instead. Passing checks do not establish scientific correctness or complete security. This environment does not have Docker/Podman installed, so the real isolation controls and sandbox smoke test were not verified here; only mocked executor outcomes and the real executor's disabled/fail-closed behavior were tested.

Phase 9 verification: backend suite passed 24 tests, including Phases 2B–8 regressions and mocked Phase 9 executor/security-result cases. `npm run build` and `git diff --check` passed. No generated code ran on the test host. No real sandbox smoke test was performed because Docker/Podman is unavailable in this environment.

### Phase 10 — Reports, settings, and system integration

The authenticated application now includes a workspace Research Workflow view with actual saved-record counts, prerequisite states, recent history, and module links. Semantic search history is not shown because queries are not persisted. Settings persist per account in `user_settings`, and expose only provider names/configured booleans, safe sandbox status, public resource limits, and missing prerequisite names. The runtime-verification preference is enforced for runtime profiles; it cannot enable server sandbox execution or override Phase 9 server configuration.

Final Research Reports are assembled deterministically from saved workspace records, not from a new AI request. Drafts are reviewable, reports can be finalized and retrieved from history, and the user explicitly creates a new snapshot to regenerate from current source records. Unavailable sections are labeled; generated proposals, saved findings, source references, code artifacts and verification profile outcomes keep their provenance. Finalized reports export as Markdown and paginated PDF. PDF is emitted by a small dependency-free writer; DOCX is not offered.

Phase 10 endpoints: `GET /api/v1/workspaces/{workspace_id}/research-workflow`; `POST/GET /api/v1/workspaces/{workspace_id}/final-reports`; `GET /api/v1/workspaces/{workspace_id}/final-reports/{report_id}`; `POST /api/v1/workspaces/{workspace_id}/final-reports/{report_id}/finalize`; `GET /api/v1/workspaces/{workspace_id}/final-reports/{report_id}/export?format=markdown|pdf`; `GET/PUT /api/v1/settings`.

New MongoDB collections are `final_research_reports` (owner/workspace/created index) and `user_settings` (unique owner index). Workspace deletion removes report snapshots; deleting a paper removes reports that include its source ID. Preferences are user scoped and remain after workspace deletion. Semantic search remains an on-demand operation and has no fabricated activity event.

Phase 10 verification: full backend suite passed 25 tests (including Phase 2B–9 regression coverage, report lifecycle/export, settings persistence/validation, workflow state, and fail-closed runtime preference checks). `npm run build`, Python compile check, and `git diff --check` passed. The tests use mock database/provider/sandbox fixtures; they do not verify live MongoDB, external AI/embedding providers, browser rendering, or a real Docker sandbox. The configured sandbox remains disabled in this Windows environment.

The planned application phases are implemented. The next work is **Phase 11 — Deployment Readiness and Live End-to-End Validation**: configure a supported deployment, run live MongoDB and isolated rootless-Docker smoke checks, validate provider connectivity under operator control, and exercise the authenticated workflow in a browser. Avoid adding more research-generation modules until these operational checks are complete.

The session cookie is HTTP-only and signed, and its server-side session is revoked on logout. Workspace and paper queries always include the authenticated owner ID. Production use still needs a real MongoDB deployment, HTTPS, an operational rate limit for authentication endpoints, and an explicitly configured AI provider. Sandbox execution remains disabled until an operator configures and validates the required rootless Docker service and pinned image.

### Phase 11 — Deployment readiness and live validation

The authenticated **System Readiness** screen calls `GET /api/v1/system/readiness`. Checks are bounded and read-only: MongoDB ping, expected collections and named indexes, installed backend dependencies, GridFS initialization, frontend build presence, deployment configuration, and (when enabled) rootless Docker/image preflight. For the exact official OpenAI host, the backend makes a short read-only models-list request to check configured provider credentials; custom hosts are reported as configured without sending credentials. Responses omit secrets and connection strings. Sandbox preflight does not start a container.

This workspace has not been connected to a live MongoDB deployment, OpenAI credentials, rootless Docker service, or authenticated browser session. Automated readiness coverage uses a test-only Mongo-compatible fixture and mocked provider probe; it is not live end-to-end validation. Before public deployment, configure HTTPS and secure cookies, authentication rate limiting, centralized monitoring/alerts, data retention, backups and a tested restore procedure. Session expiration uses MongoDB TTL cleanup, but research-data retention and backup/recovery operations are not configured here. See [PROJECT_PLAN.md](PROJECT_PLAN.md) for the current Phase 11 checklist and verification record.
