# ClinBridge 2027 Baseline Audit

**Audit date:** 2026-12-15  
**Scope:** Phase 0 only. Source inspection and safe baseline checks; no application files, database contents, or environment secrets were changed or inspected.  
**Repository:** `PrasadGadge/clynora` (working checkout `main`, local `HEAD` = `c4e6c78`).

## Executive assessment

ClinBridge is a substantial local prototype, not a blank scaffold. It has a React SPA, FastAPI API, SQLite persistence, authenticated referral workflows, a server-side state machine, manual and AI-assisted intake, deterministic validation, template SBAR generation, privacy filtering before OpenRouter, heuristic source evidence, audit/version records, and a large backend test suite. The most recent commit added significant stabilization work.

It is **not ready for real patient data or production deployment**. The highest-priority issues are a mutation-before-authorization defect in approval, potentially ineffective loading of the configured signing secret, broad and inconsistent authorization boundaries, weak/heuristic de-identification, global duplicate matching, absent frontend field-evidence display, and live-provider dependence in the headline demo. The repository contains no FHIR/ABDM implementation or AI evaluation framework. The UI is functional and consistent, but it is still a multi-section marketing site plus prototype app rather than the requested focused welcome and role-aware clinical workspace.

No clinical validation, regulatory compliance, hospital integration, or ABDM integration is established by this audit.

## Repository and Git baseline

- Branch: `main`, tracking `origin/main`; local `HEAD` and remote `origin/main` both point to `c4e6c78`.
- Recent commits: `c4e6c78 Initial project upload`; `561b52a release: ClinBridge SIH 2026 final`.
- Initial and final working-tree status: clean. No uncommitted changes were present.
- The checkout includes an ignored `backend/.env` and `backend/clinbridge.db`. Their contents were deliberately not opened or changed. Tests used the suite's isolation fixtures; the local DB was not intentionally used as test data.
- `newreferral_diff.txt` is a 75 KB checked-in binary diff artifact with no runtime role found during the audit; confirm its provenance before removing it.
- No `AGENTS.md` file was found in the repository tree.

## Existing architecture

```mermaid
flowchart LR
  Browser[React 19 SPA\nReact Router + TanStack Query]
  API[FastAPI application]
  Auth[Bearer token auth\nPBKDF2 + HMAC token]
  Intake[Referral intake API]
  Privacy[Regex/rule sanitizer]
  Provider[OpenRouter provider\nexternal network]
  Rules[Deterministic validator\nquality score + conflicts]
  Evidence[Heuristic source evidence]
  SBAR[Template SBAR generator]
  DB[(SQLite\nnormalized + JSON compatibility snapshot)]
  Audit[(Referral events\nversion snapshots)]

  Browser -->|HTTP / Bearer token| API
  API --> Auth
  API --> Intake
  Intake --> Privacy --> Provider
  Intake --> Rules
  Intake --> Evidence
  Intake --> SBAR
  Intake --> DB
  Intake --> Audit
  API --> DB
  API --> Audit
```

**Observed implementation:** FastAPI routers are registered in `backend/app/main.py`; data access and SQLite schema initialization are concentrated in the large `backend/app/db.py`; feature logic is split among `services/`, `rules/`, and `api/`. The browser uses React Router and TanStack Query, with a shared Axios client in `frontend/src/lib/api.js`. Authentication state is duplicated in browser `localStorage`.

## Feature implementation inventory

| Capability | Observed status | Evidence and limits |
|---|---|---|
| Login and roles | Implemented; backend unit-tested | Four seeded roles and PBKDF2 password hashes. HMAC bearer tokens are stateless. Frontend route gate trusts `localStorage`; server remains the actual boundary. Signing-secret startup ordering needs correction/verification. |
| Referral workflow | Implemented; backend tested | Server transition rules, dedicated lifecycle endpoints, timestamps, rejection and reopen. “Sent” is an internal state marker; there is no delivery connector or receipt from an external hospital system. |
| Manual intake | Implemented; backend tested | `/api/referrals/manual` builds structured referral data and runs deterministic validation/SBAR. Input bounds, full field validation, and role/action authorization need tightening. |
| AI-assisted intake | Implemented with a single OpenRouter provider | Sanitizes then calls the provider; retries and schema validation exist. No local deterministic extraction provider is selected by default, so the headline demo depends on external configuration/network/model behavior. |
| Privacy sanitizer | Implemented; extensively unit-tested | Local regex/rule redaction for common labeled names, identifiers, phones, emails, and addresses. Explicitly heuristic; cannot establish comprehensive de-identification. |
| Deterministic validation | Implemented; unit-tested | Missing fields, selected format/range checks, age inconsistencies, medication/allergy terms, quality score and possible duplicates. Detection rules are narrow and not clinically validated. |
| Quality score | Implemented and explained | Arithmetic is exposed and disclaimed as documentation quality. No clinical risk claim observed. |
| SBAR | Implemented | Deterministic template from extracted data; missing values render “Not documented”. Clinician can edit the full draft and approval is intended to gate workflow. |
| Provenance/evidence | Partially implemented | Backend makes one heuristic evidence excerpt per field, with null evidence when unsupported/ambiguous. Model has only `field_name`, `value`, `source`; no source offsets, extraction method/model, field validation or clinician confirmation. The workspace currently displays source text separately but does not render `source_evidence` beside extracted fields. |
| Audit and version history | Implemented; backend tested; UI present | Persisted event and snapshot records with actor and summaries. Separate DB operations mean multi-step transitions and audit/version writes are not transactionally atomic. “Immutable” is an application convention, not tamper-evident storage. |
| Assignment/routing | Partial | Assignment history and API exist. Assignment endpoint permits any user who can view the referral; assigner role/relationship constraints are not consistently enforced. No mature queue/SLA management. |
| Directory, patient and appointment entities | Partial prototype | SQLite CRUD and UI exist. Clinic/doctor GET routes are public; patient/appointment routes require a token but have broad list visibility and weak object-level scoping. Appointment functionality is not core handover workflow. |
| Dashboard metrics | Implemented, backend-derived from loaded records | Counts and quality aggregates are computed from visible referral API results. No pagination/aggregation endpoint, so volume and latency scale poorly. Facility overview and actionable SLA queue are limited. |
| Synthetic scenarios | Implemented in UI | Six static scenarios fill the intake editor. Submitting an AI scenario still invokes OpenRouter. There is no deterministic extraction mode or complete resettable referral journey. |
| Demo reset | Not implemented | No reset endpoint or UI behavior was found. Seed is initialization behavior, not a safe per-demo reset workflow. |
| FHIR | Not implemented | No resource mapping, validation, export, conformance tests, or interoperability routes found. |
| ABDM | Not implemented | No ABDM integration or verified implementation guide workflow found. |
| File attachments | Not implemented | No secure upload/storage/processing path found; do not advertise attachment support. |
| AI evaluation | Not implemented | No expected-output corpus, reproducible metrics, or machine-readable evaluation report found. |
| Frontend tests | Not found | No frontend test/spec files were found under `frontend/src`. A test script exists in `package.json`, but meaningful frontend test coverage is absent. |

## Frontend UI/UX assessment

### Strengths

- Existing screens cover dashboard, referrals, new referral, referral workspace, tracking, and directory.
- UI primitives are reusable (Radix/shadcn-style components), and Tailwind tokens/classes provide a reasonably consistent visual language.
- Referral workspace includes clinical data, validation, SBAR, tracking, audit, and version tabs. It visibly distinguishes missing information from negative findings and labels the quality score as non-clinical.
- The new-referral page supports structured manual entry and synthetic scenario loading.
- Responsive sidebar/mobile navigation and loading/error patterns exist in several screens.

### Weaknesses and gaps

- `/` is a long marketing landing page with remote Pexels imagery, pricing navigation, multiple feature grids, and repetitive claims. `/login` is a separate compact form; there is no focused combined welcome/auth experience or real “Explore Demo” action.
- Internal navigation is static and identical for all roles. It exposes every route regardless of role, leaving backend authorization to reject actions later.
- No authentication bootstrap calls `/api/auth/me`; a stale role/token pair can render protected shell UI until a request fails. Tokens live in `localStorage`, making script injection/XSS a session theft path.
- The “Intelligence Workspace” is distributed among separate tabs. Field-level evidence from the API is not displayed, so the core traceability claim is not inspectable in the product.
- Referral input and original text are shown separately from extracted data, but not in the requested side-by-side evidence review layout. There is no per-field uncertainty/verifier workflow.
- Dashboard has counters and tables but lacks a mature pending-action queue, facility-level overview, robust filtering, pagination, referral ageing/SLA action handling, and visible role-aware task prioritization.
- Some screens still have small text and dense tables; accessibility and keyboard/screen-reader behavior have not been systematically audited.
- Demo statuses and scenario descriptions make the prototype boundary fairly clear, but frontend messages should continue to distinguish simulated internal states from actual sending/receipts.

## Backend assessment

### Strengths

- Authentication, a role table, per-request live user revalidation, password hashing, server state transitions, referral row filtering, request IDs, JSON logs, security response headers, and request-size checking for AI text intake exist.
- The backend is split into routes, services, schemas, rules, and persistence modules; deterministic SBAR avoids generating additional clinical claims.
- Referral history/version features and search have tests; schema initialization is designed to be idempotent and add columns without dropping data.

### Release blockers and design weaknesses

1. **Approval mutates SBAR before permission validation.** In `approve_referral`, an `edited_sbar` is written and versioned before `_apply_transition` verifies role and referral visibility. A receiving clinician assigned to a visible referral can submit an edit, receive 403 when approval is denied, yet the SBAR change has already persisted. The existing negative RBAC test sends no edit and misses this path. This is a confirmed authorization defect from source inspection.
2. **Approval and lifecycle persistence are not atomic.** SBAR edit, transition, event, version, and timestamps are written using separate connections. A later error can leave status/content/history inconsistent. Other assignment/manual-intake flows also split writes.
3. **Configured signing key may not load for documented startup.** `app.auth` reads `CLINBRIDGE_SECRET_KEY` at import time. `app.main` imports the auth router before the referral router loads `.env` via `load_dotenv()`. The README's direct `uvicorn app.main:app` command therefore appears to create a random process key before the dotenv load; setting the value in `.env` may not be honored, and restart invalidates sessions. Load configuration once before importing auth or use explicit settings/lifespan configuration.
4. **Authorization policy is inconsistent.** `/api/clinics` and `/api/doctors` GET endpoints have no auth dependency. Patients and appointments have token checks but list/get scope is broad. The generic referral assignment endpoint allows any viewer to assign. Several roles can create manual referrals. The policy needs explicit resource/action rules and tests for mutation-on-denial.
5. **Receiving-clinician visibility is permissive for unassigned referrals.** `_can_view_referral` grants all receiving clinicians access when `assigned_to is None`; this can expose any unassigned referral to every receiving user, regardless of clinic/facility/specialty.
6. **Global duplicate matching crosses referral scopes.** Intake compares against all referrals and serializes possible duplicate IDs in validation. This can reveal the existence/identifier of records outside the submitter's visibility scope. The matching key (age, sex, destination) is also weak and prone to false matches; it must never be treated as patient identity.
7. **Health endpoint is liveness only.** It returns OK without checking DB/provider readiness; that is appropriately minimal for liveness but does not support deployment readiness/monitoring.
8. **SQLite and hand-written schema evolution.** `init_db()` creates tables and conditionally adds columns but has no versioned migration ledger, forward/backward migration plan, or production rollback workflow. Single-file SQLite has limited concurrent write throughput and no documented encryption/backup/restore policy.
9. **Large unpaginated reads.** Referral list/dashboard pulls all authorized records into memory; assignments are queried per receiving-clinician record in access filtering, creating an N+1 pattern.
10. **Limited operational controls.** Rate limits are in-process and key off `X-Forwarded-For` when supplied; behind an untrusted proxy this is spoofable and multiple workers do not share counters. No configured request-size limit for manual input, distributed throttling, external delivery retry queue, or monitoring exporter was found.

## AI extraction assessment

- Pipeline order is locally sanitize raw input, choose `OpenRouterExtractionProvider`, call external model with sanitized text, parse JSON, validate against Pydantic, generate local evidence, run deterministic validation, then generate template SBAR.
- Provider has a five-second configured client timeout, three attempts with backoff, privacy-safe error summaries, structured JSON parsing, and a boundary guard. Provider/model is a module-level environment selection rather than persisted on the referral.
- Provider retry catches a broad exception tuple and applies retries even to non-transient model/JSON validation errors. Backoff is synchronous in a request handler and retry policy is not status-aware. No circuit breaker or fallback provider is configured.
- Extraction failure is returned as an error; it is not silently converted into fabricated data. Manual intake exists as the explicit alternative.
- Regex sanitizer and its second-pass guard only establish that supported patterns were removed. Names in narrative, indirect identifiers, rare combinations, and non-English or unusual formats can remain. It must be called a **limited local identifier-masking step**, not comprehensive de-identification.
- Heuristic evidence matching is local and additive, but absence of evidence is not a calibrated confidence estimate. Source offsets, multi-span evidence, model ID, extraction status per field, clinician verification, and audit of field-level correction are not modeled.
- There is no evaluation corpus or measured precision/recall/unsupported extraction/evidence attribution performance. No accuracy claim is justified.
- The six demo cases submit to the external provider by default; model availability and output variability can derail the demonstration. A deterministic, synthetic-only local provider/scenario runner is required for a predictable hackathon demo.

## Privacy and security assessment

### Existing controls

- Bearer authentication and server-side role/state enforcement for referral transitions.
- PBKDF2 password hashes; HMAC signed tokens with expiry; user active/role revalidation on requests.
- CORS allowlist and common response security headers.
- In-memory throttling on login and extraction; structured logs avoid request bodies and sanitize access logs.
- Sanitization before provider call and a second-pass boundary guard; test cases cover several common identifiers and privacy canaries.
- Synthetic scenarios are embedded in the frontend and labeled as synthetic.

### Gaps requiring resolution before any real data

- Fix the approval unauthorized-edit bug and define/retest object/action authorization for all entities and transitions.
- Correct configuration loading and fail startup in non-development mode when a strong signing key is missing; don't silently generate an ephemeral key in production.
- Move from browser-readable persistent token storage toward an appropriately protected session model; add CSP and an XSS review. Avoid trusting client-stored role claims for UX decisions.
- Require auth for internal directory APIs and scope patient/appointment data to authorized facility/referral relationships.
- Make duplicate detection operate only on authorized records or return an opaque review signal without cross-scope IDs.
- Treat regex masking as defense-in-depth only. Evaluate a stronger PII detector and clinician-controlled external-processing policy; fail closed when the configured privacy policy cannot be satisfied.
- Review data minimization, retention/deletion, backup protection, encryption at rest, access/audit retention, breach response, and vendor processor terms. No such operational controls are demonstrated in this repository.
- Audit summaries can include user-supplied rejection reasons/notes; confirm these are bounded and do not become sensitive log or export channels.
- Audit/version tables are not tamper-evident, and multiple related writes are not committed atomically.
- Before any Indian legal or healthcare compliance claim, obtain current legal/privacy review for applicable Indian data protection requirements and healthcare guidance. This audit makes no compliance determination.

## Database assessment

- SQLite, single file (`backend/clinbridge.db`), with normalized referral columns plus a `data` JSON compatibility snapshot; users, clinics, doctors, departments, patients, appointments, assignments, referral events, and referral versions are persisted.
- `PRAGMA foreign_keys = ON` is set for each connection. Idempotent `CREATE TABLE`/`ALTER TABLE` helpers and backfill code exist.
- No formal migration versioning, schema rollback scripts, Postgres adapter, repository abstraction, or migration testing across production copies is present. The current SQL/database layer is coupled directly to SQLite.
- Dual-write JSON compatibility increases consistency burden. Multiple operations across tables are often separate transactions.
- Operational data protection (encryption, backup, retention, restore testing) is not evidenced. The local database was not inspected as part of this audit.
- Index/query plans, contention behavior, and realistic-volume performance were not measured. Current API list behavior is unpaginated.

## Test and build baseline

Executed from the existing backend virtual environment:

```text
cd backend
.\.venv\Scripts\python.exe -m pytest tests/ --ignore=tests/test_clinbridge_api.py -v
132 collected; 130 passed; 2 skipped; 0 failed; 2 Starlette deprecation warnings; 45.71 s
```

The skipped cases are the provider-dependent extraction tests. `tests/test_clinbridge_api.py` was excluded because create-referral tests can invoke live OpenRouter extraction; it was not safe to run without confirming provider isolation. Frontend tests were not run: no frontend test/spec files were found. Production build:

```text
cd frontend
npm run build
Compiled successfully; gzip JS 140.45 kB; gzip CSS 14.21 kB
```

These results establish a local baseline only; they do not verify browser behavior, all roles, live provider behavior, production deployment, or external integration. The build emitted a Node `fs.F_OK` deprecation warning.

## Technical debt and unnecessary/overstated product surface

- `backend/app/db.py` is a large persistence module that mixes schema creation, migration/backfill, seeding, mapping, and CRUD; transaction boundaries are not explicit at the workflow level.
- API response/request schemas use a mixture of explicit Pydantic types and `dict`; list endpoints have no pagination.
- Backend code has legacy JSON and normalized columns in active dual-write, and frontend API types are manually mirrored rather than generated/versioned.
- Frontend has static marketing, pricing, and app pages beyond a focused operational workflow. `/pricing` is not an operational capability and should leave primary navigation; About/Product Information can remain optional.
- Static demo cards imply an AI workflow but depend on an external LLM at submit time. Market this as prototype AI-assisted intake and offer a distinct deterministic demo path.
- `TrackingPage` and workspace Tracking tab overlap. Keep one canonical timeline/tracking experience or define clear roles for each before removing anything.
- Directory/appointment/booking behavior is adjacent prototype surface; preserve until usage and route/test dependencies are checked, then decide if it belongs in this product's first demo.
- `newreferral_diff.txt` and potentially unused packages/components need ownership/dependency checks before removal; do not delete based only on naming or apparent age.
- Do not remove authentication, role enforcement, referral lifecycle, audit/version history, validator, sanitizer, or manual intake.

## Feature removal and deprecation report

| Candidate | Recommendation | Dependency/route/API check | Decision |
|---|---|---|---|
| Pricing page and link | Remove from primary public navigation; retain only if a real pricing/product strategy exists | `/pricing` route and `PricingPage.jsx`; no backend dependency found | Safe candidate for a later UI phase, not removed in Phase 0 |
| Long marketing landing sections | Replace with the requested focused entry screen; retain brief product/about information | `/` route and `LandingPage.jsx`; links/anchor navigation are internal | Redesign, not blind deletion |
| Duplicate tracking surfaces | Consolidate after mapping user tasks | `/app/tracking`, workspace Tracking tab, APIs shared | Defer; first define the canonical flow |
| Directory/appointments | Decide whether demo-critical | Separate routes and entity APIs; Directory includes booking behavior | Defer pending product scope; protect APIs now |
| Remote Pexels hero image | Replace with local/product illustration or remove | Used only by public landing page; external runtime request | Remove external dependency during entry redesign |
| `newreferral_diff.txt` | Confirm provenance, then remove if no consumer | No runtime import/route/test reference found by search | Candidate only; do not remove during audit |
| Unused dependencies/UI components | Run dependency/import analysis before removal | package manifest and component tree are substantial | Not yet verified; no removals proposed |

No feature was removed in Phase 0.

## Proposed architecture

Keep the current FastAPI/React stack for the next phases. Avoid introducing PostgreSQL, Redis, queues, or object storage before requirements and measured bottlenecks justify them. Refactor incrementally around the existing system:

1. **Configuration/security boundary:** one validated settings object loaded before app/router imports; environment-specific startup checks; explicit trusted proxy settings; centralized auth/session dependency.
2. **Application services:** route handlers validate transport, then call transaction-scoped referral use cases for intake, approval, assignment, transition, and closure. Enforce object/action authorization before any mutation.
3. **Persistence:** keep SQLite for synthetic/local demo. Introduce a migration ledger and transaction API before schema growth. Preserve data during any future PostgreSQL transition; create and test rollback plans before migration.
4. **Intelligence pipeline:** `Sanitizer -> Provider interface -> schema validation -> evidence attachment -> deterministic validator -> SBAR`. Persist provider/model and per-field status/evidence metadata. Add deterministic local scenario extraction for demo. External provider stays opt-in and fail-closed under policy.
5. **Workflow/event records:** transactionally persist referral state plus append-only event/version snapshots. Add explicit delivery adapter boundary and mark it simulated until an external connector is actually implemented.
6. **Frontend:** authenticated app shell bootstrapped from `/me`; role-aware navigation as usability only; evidence-linked workspace backed by existing APIs; operational queue/dashboard endpoints with pagination/aggregations when needed.
7. **Interoperability foundation:** after core contracts stabilize, add a separately versioned FHIR mapping/export module with source preservation and conformance validation. Research the target ABDM profile/implementation guide before claiming compatibility.

## Prioritized implementation backlog

### P0 — before any patient-like data or public demo deployment

1. Fix authorization-before-mutation in approval; add regression test for unauthorized SBAR edits and assert no DB/version/event change.
2. Load and validate configuration before importing auth; prove configured signing key is honored and production startup fails safely when missing.
3. Define resource/action authorization matrix; secure clinic/doctor APIs; scope patient/appointment access; constrain assignment/receiving access; add cross-role tests.
4. Remove cross-scope duplicate IDs and evaluate false-match risks.
5. Establish safe deterministic demo mode and reset synthetic referral state without touching user database records.
6. Add security baseline checks for XSS/CSP, trusted proxy headers, input bounds, and sensitive data handling.

### P1 — requested product transformation

1. Focused welcome/sign-in screen with genuine authenticated synthetic demo entry; simplify public pages.
2. Design tokens/components and role-aware navigation; consistent loading, error, and empty states.
3. Evidence-linked workspace: show original source and field values/evidence/status side by side; clearly mark heuristic evidence and clinician verification.
4. Operational dashboard and referral queue with backend-backed filters, ageing, acknowledgement and useful role actions.
5. Improve manual intake validation/review and expose AI extraction status and safe failure path.
6. Add frontend unit/component and browser-level workflow tests; cover role-based entry and complete referral lifecycle.

### P2 — reliability, interoperability, and scale

1. Build synthetic golden dataset and reproducible extraction/evidence evaluation; publish actual metrics, not claims.
2. Formalize schema migrations, transaction boundaries, backup/restore, retention and data protection plan.
3. Define the FHIR version/profile and implement tested resource mapping/export; investigate ABDM guide requirements separately.
4. Add deployable readiness/metrics/error reporting, distributed limits only if multi-worker deployment requires them, and load/performance testing.
5. Add delivery adapter, receipts, retry/failure states, reassignment history and SLA behavior only with explicit prototype-vs-live semantics.

## Phase 1 implementation checklist

- [ ] Resolve P0 authorization and configuration defects before using any non-synthetic data.
- [ ] Create accessible shared primitives/tokens for colors, type, spacing, focus states, forms, status badges, alerts, tables, and responsive layout.
- [ ] Replace the large public marketing page with a focused welcome screen: product identity, clinical-control/privacy statement, sign-in, and synthetic demo entry.
- [ ] Confirm demo entry uses synthetic data, backend-enforced authorization, a deterministic local path, and a documented/resettable state.
- [ ] Remove pricing from primary navigation; retain an optional About/Product Information route if it remains accurate.
- [ ] Ensure no internal referral data/API-backed functionality is exposed before successful authentication; public examples stay clearly synthetic.
- [ ] Verify keyboard navigation, labels, contrast, mobile layout, loading/error states, and session bootstrap.
- [ ] Add frontend tests for public entry, login feedback, protected-route bootstrap, and demo authorization before changing wider workflows.
- [ ] Capture before/after screenshots when the redesign is implemented; no screenshot is applicable to this audit-only phase.

## Phase 0 reporting

- **Objective:** establish a verified repository, implementation, security, and test baseline.
- **Implementation summary:** source audit only; this report is the sole repository change.
- **File changed:** `docs/CLINBRIDGE_2027_BASELINE_AUDIT.md`.
- **Features added/improved/removed:** none.
- **Backend/frontend/database changes:** none.
- **Tests/build:** 130 passed, 2 skipped, 2 warnings (backend non-live suite); frontend production build succeeded.
- **Known limitations:** live OpenRouter and excluded API tests not run; no frontend tests available; no visual/browser audit or real integration performed.
- **Remaining work:** P0 security/configuration fixes, then Phase 1. No screenshot applies to a documentation-only audit.

## Phase 0.5 remediation status — 2026-12-15

**Status: implemented and verified — 2026-12-15.** Original Phase 0 findings above are preserved as the pre-remediation baseline.

### Authorization policy now implemented

| Resource/action | Policy |
|---|---|
| Login | Public credential exchange with rate limit. |
| Health | Public liveness endpoint; exposes no database or secret state. |
| OpenAPI/Swagger | Remains available from FastAPI defaults; it exposes route schemas only, not referral records. Disable or protect for production deployments if the deployment policy requires it. |
| Clinics/doctors | Synthetic directory reads require authentication for all roles. Create/delete remain admin-only. |
| Patients | Admin/coordinator can read all. Clinicians can read a patient only when linked to a referral they can access. Create is admin/coordinator-only. |
| Appointments | Admin/coordinator can read and manage globally. Clinicians are restricted to their configured clinic for list/get/create/status updates. |
| Referrals | Admin/coordinator are system-wide operational roles in the current single-system prototype. Referring clinicians see authored referrals. Receiving clinicians see active assignments to their username/clinician ID or unassigned referrals at their configured facility. Legacy unowned referrals are not visible to clinicians. |
| Intake | AI and manual creation are admin/referring-clinician only. |
| Approval | Admin or the owning referring clinician, after referral visibility and transition checks. SBAR edit, approval status, version, and events persist atomically. |
| Assignment and patient linking | Admin/coordinator or owning referring clinician; read access alone does not grant mutation rights. Related referral/version/event writes are transactional. |
| Review/send/reject/reopen/acknowledge/close | State-machine role permission plus referral visibility is enforced on the backend. Transition status/timestamps/events are committed together. Receiving actions require the assigned/facility-scoped receiving view. |
| Audit/version history | Same object visibility as the referral. |
| Demo | Only `is_demo` users can list/run/reset. Scenario execution is available to demo admin/referring roles. Reset deletes only the caller's `is_demo` referrals plus their assignment/event/version rows; it does not touch user or patient rows. |

Coordinator access is intentionally system-wide because this prototype has no tenant/facility partition and its seeded coordinator has no facility assignment. This decision is explicit; facility-scoped coordinator access must be introduced before deploying to multiple organizations or storing real patient information.

### Remediation recorded

- Approval now authorizes the referral and requested transition before parsing/validating the SBAR body; unauthorized requests make no referral, version, event, timestamp, or metadata changes.
- SBAR edits, approval, transition events, and version snapshots share a SQLite transaction. Transition timestamps/events, manual intake, assignment, and patient-link changes also use transaction-scoped connections.
- Central validated settings load dotenv without overriding process environment. Auth, database, CORS, demo seeding, and provider configuration consume this shared loader. Staging/production require a signing key of at least 32 bytes; only development/test may use a process-stable generated key. Demo accounts are not seeded in staging/production.
- Clinic/doctor reads now require authentication. Patient and appointment reads are scoped. Assignment and patient-link writes have explicit role rules. Receiving access to unassigned referrals is facility-scoped and historical assignments do not grant active access.
- Duplicate matching during intake only compares records visible to the caller. It remains a weak age/sex/destination similarity heuristic and must be interpreted as review-required, never as patient identity or a confirmed duplicate.
- Six fixed synthetic scenarios now run through a deterministic local backend contract, invoke no model/provider, expose local masking metadata, and create tagged demo referrals. Reset is scoped to the current demo user. The existing scenario selection in the frontend calls this deterministic path; editing a preset switches back to optional external AI extraction.
- Frontend hides new-intake and approval/transition controls for roles that cannot perform those actions. Backend checks remain authoritative.

### Remaining security limits

- The current role model still treats coordinators as system-wide, as documented above. There is no tenant/facility-level authorization model for coordinators.
- Browser bearer tokens remain in `localStorage`; an XSS review, CSP, and a more protected session design remain necessary.
- The identifier masker is heuristic and not comprehensive de-identification. External processing remains optional and requires separate privacy governance before real patient use.
- Rate limits remain in-process; forwarded-IP trust must be explicitly configured at a production proxy. SQLite encryption, retention, backups, recovery tests, audit tamper evidence, and formal migrations are still open.
- Demo reset has no retention grace period; it is restricted to synthetic referrals explicitly marked `is_demo=1` and owned by the demo account.

### Phase 0.5 verification

- Backend non-live suite: **151 passed, 2 skipped, 0 failed** in 56.62 seconds. Two Starlette/AnyIO deprecation warnings were emitted.
- The 2 skipped cases are provider integration tests gated on explicit OpenRouter opt-in. No live provider tests were run.
- `tests/test_clinbridge_api.py` was excluded from execution because it includes provider-dependent API scenarios. A collect-only run found **7 tests not run** in that file.
- Frontend production build: **succeeded** (`npm run build`). CRA emitted the existing Node `fs.F_OK` deprecation warning.
- `git diff --check`: **passed** (Git printed line-ending normalization warnings only).
- Before/after: Phase 0 recorded 130 passed and 2 skipped; Phase 0.5 records 151 passed and 2 skipped, a net increase of 21 passing tests.
- Code review: backend reviewer found no critical approval/config/demo defect; recommendations to use Pydantic `default_factory` for request lists and correct the access-policy docstring were applied. Frontend reviewer reported no critical/high findings.
- No database reset, commit, or push was performed. Tests used isolated temporary databases.

Remaining security and product limitations are listed above; Phase 0.5 does not claim production readiness, comprehensive de-identification, clinical validation, or external hospital delivery. Phase 1 remains pending.
