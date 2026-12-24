# ClinBridge 2027 UX Blueprint

**Created:** 2026-12-15  
**Scope:** Full Phase 1 product experience blueprint; implementation in this iteration is limited to Phase 1A.  
**Source of truth:** Current React/FastAPI implementation and Phase 0.5 authorization policy in [the baseline audit](CLINBRIDGE_2027_BASELINE_AUDIT.md).

## Product and design direction

ClinBridge is an operational tool for organizing clinical referral information and coordinating review and handover. Its interface should be calm, precise, information-dense without being crowded, and explicit about what the system knows, what is missing, and what a clinician must verify. The memorable design detail is a consistent handover rail: referral identity and current workflow state remain visible as users move through review screens.

The product identity is **ClinBridge — Intelligent Clinical Handover & Referral Coordination**. AI is an optional documentation assistant; clinicians retain review and approval responsibility. Documentation completeness is not clinical risk, and a workflow “sent” state does not mean external hospital transmission.

## Target roles and access model

| Role | Primary work | UI navigation intent | Existing backend policy |
|---|---|---|---|
| Admin | System-wide oversight, referral operations, directories, user support | Overview, Referrals, New Referral, Handover Tracking, Directory, Audit & Activity, Settings (supported subset only) | Global referral/patient/appointment access; can create referrals, approve, assign and manage directories. |
| Coordinator | Operational coordination, assignment, acknowledgement and closure | Overview, Referrals, My Work Queue, Handover Tracking, Directory, Audit & Activity | System-wide in this prototype; can assign and coordinate. No facility tenancy boundary exists. |
| Referring clinician | Create and improve authored referrals, review and approve | Overview, Referrals, New Referral, My Work Queue, Handover Tracking, Directory | Referral visibility limited to authored records; may create and manage own referrals. |
| Receiving clinician | Review assigned or facility-scoped referrals, acknowledge and close | Overview, Referrals, My Work Queue, Handover Tracking, Directory | Visibility limited to active assignment or qualifying unassigned referral at configured clinic; approval and assignment are not permitted. |

Backend authorization remains authoritative. Navigation hiding and route guards communicate available work but do not grant access.

## Information architecture

```mermaid
flowchart TD
  Public[Welcome and sign in]
  Public -->|authenticated session| Shell[Authenticated application shell]
  Shell --> Workspace[Workspace]
  Workspace --> Overview[Overview]
  Workspace --> Register[Referrals]
  Workspace --> Create[New Referral]
  Coordination[Coordination] --> Queue[My Work Queue]
  Coordination --> Tracking[Handover Tracking]
  Governance[Governance] --> Audit[Audit and Activity]
  Governance --> Settings[Profile and Settings]
  Shell --> Directory[Directory]
  Register --> Detail[Referral Workspace]
  Queue --> Detail
  Tracking --> Detail
  Detail --> O[Overview tab]
  Detail --> C[Clinical Data tab]
  Detail --> I[Intelligence tab]
  Detail --> S[SBAR Handover tab]
  Detail --> A[Activity tab]
  Detail --> V[Versions tab]
```

### Navigation hierarchy

- **Workspace:** Overview, Referrals, New Referral.
- **Coordination:** My Work Queue, Handover Tracking, Directory.
- **Governance:** Audit & Activity, Settings.
- A global referral search belongs in the shell only after it can search authorized server results. Notifications, saved filters and profile editing are excluded until backed by real contracts.
- Each navigation destination must resolve to a working route. In Phase 1A, unimplemented later-phase destinations remain hidden rather than linked to placeholders.

## Primary journeys

### Referral creation

```mermaid
flowchart LR
  Entry[New Referral] --> Mode{Choose intake method}
  Mode -->|Manual| Patient[Patient and destination]
  Mode -->|Synthetic demo preset| Source[Select deterministic scenario]
  Patient --> Clinical[Referral and clinical information]
  Clinical --> Review[Review entered information]
  Source --> Privacy[Local privacy processing label]
  Privacy --> Structured[Deterministic structured output]
  Structured --> Validation[Missing fields and potential conflicts]
  Review --> Validation
  Validation --> Confirm[Review and submit]
  Confirm --> Persist[Backend creates referral, version and events]
  Persist --> Workspace[Referral Workspace]
```

Phase 1C1 provides a six-step in-memory intake journey for manual entry, optional text extraction, or one of the six server-provided synthetic scenarios. Authenticated preview APIs return the canonical structured fields, heuristic evidence, deterministic validation, score, and SBAR without writing records. Final confirmation uses the existing creation API and then opens the persisted referral workspace. There is no draft persistence, attachment storage, or autosave.

### Referral detail information architecture

```mermaid
flowchart TD
  Header[Persistent referral identity, origin/destination, status and authorized actions]
  Header --> Overview[Overview: summary, documentation score, findings, next workflow action]
  Header --> Clinical[Clinical Data: demographics, history, medicines, allergies, vitals, investigations]
  Header --> Intelligence[Intelligence: source text, extracted fields, evidence, gaps, conflicts, extraction status]
  Header --> SBAR[SBAR Handover: situation, background, assessment, recommendation, edit/review/approval]
  Header --> Activity[Activity: persisted events and timeline]
  Header --> Versions[Versions: persisted snapshots, actor and timestamp; comparison only if reliable]
```

### Role-specific workflows

```mermaid
flowchart LR
  subgraph Referrer[Referring clinician]
    R1[Create own referral] --> R2[Review validation and source]
    R2 --> R3[Edit SBAR and approve own referral]
    R3 --> R4[Track internal workflow]
  end
  subgraph Receiver[Receiving clinician]
    X1[Open assigned or facility-scoped referral] --> X2[Review clinical data and SBAR]
    X2 --> X3[Record acknowledgement]
    X3 --> X4[Close handover]
  end
  subgraph Coordinator[Coordinator]
    C1[Review visible referral] --> C2[Assign or reassign where supported]
    C2 --> C3[Monitor acknowledgement and state]
  end
  subgraph Admin[Admin]
    A1[Operational overview] --> A2[Manage referrals and directories]
    A2 --> A3[Inspect activity and versions]
  end
```

## Screen inventory and responsibility

| Screen | Responsibility | Phase 1 target | Existing support / boundary |
|---|---|---|---|
| Welcome and authentication | Product entry, sign-in, deterministic synthetic demo entry, clear privacy/clinician-control statement | Replace marketing landing as `/`; login embedded or directly reachable | `POST /api/auth/login`, `GET /api/auth/me`, deterministic demo scenario endpoints exist. Demo-only status/authorization must be respected. |
| Overview | Role-relevant counts and next actions derived from authorized referrals | Dashboard with loading/empty/error states and honest labels | `GET /api/referrals` supports visible records. No aggregate dashboard endpoint; client-derived metrics are valid only for the returned visible set and must be labeled accordingly. |
| Referral register | Searchable, filterable list of visible referrals | Table, status/search filters and clear reset | `GET /api/referrals` returns all referrals visible to user; search client-side. No pagination/date/origin filter parameters. Large-volume paging is future backend work. |
| New Referral | Manual, optional extraction, or deterministic synthetic intake; structured review before creation | Six-stage form, validation/SBAR preview, explicit clinician confirmation | `POST /api/referrals/manual/preview`, `POST /api/referrals/preview`, `GET /api/demo/scenarios/{id}/preview`, then existing create/run APIs. No draft persistence, attachments or autosave. Text extraction runs again on submit, so the persisted response is authoritative and must be reviewed. |
| Referral Workspace | One referral’s complete review and workflow context | Persistent identity/status header and six logical tabs | Referral, history, versions, approve, transition, assign and patient-link contracts exist. Evidence quality is heuristic where not explicitly source-offset based. |
| Handover Tracking | Internal status and acknowledgement coordination | Clear workflow state, assignee, event history, simulation label | Referral list and per-referral history support status/timeline. No external delivery receipt, reassignment history or SLA endpoint. `sent` is internal workflow only. |
| Directory | Browse authorized clinics/practitioners and supported facilities | Authenticated directory with clear entity grouping | Clinic and doctor list/detail APIs exist. Departments are represented in referral/assignment data but no standalone department API was found. Appointment booking exists but is not core referral directory work and must be reviewed before retaining. |
| Audit & Activity | Inspect persisted referral events | Referral-scoped timeline and version context; global audit only if backend supports it | Per-referral history exists. No separately authorized global audit query API was found. Do not expose a fake global audit page. |
| Profile and Settings | Account context and supported preferences | Phase 1A shell profile label/sign out; later account details only if supported | `/api/auth/me` returns identity/role; no profile update, notification preferences, facility switch, or general settings APIs found. |

### Feature deprecation decisions

- The extensive marketing landing page and pricing route should leave primary application navigation. The public entry becomes the focused sign-in/welcome experience. Retain accurate product information as a compact optional page only if useful.
- Remove static pricing and unsupported product claims from app navigation. Do not delete underlying pages or components until dependencies and tests are checked.
- Do not expose placeholders for Work Queue, Audit & Activity, Settings, notifications, saved filters, or patient management before their necessary contracts exist.
- The current directory page includes appointment booking and patient demographics. Review its product purpose and backend scopes in Phase 1D before removing or reshaping it; this blueprint does not authorize data deletion.

## Component and design system

Use the current React 19, React Router, TanStack Query, Tailwind, Lucide and existing Radix/shadcn-style components. Do not add a framework or UI dependency for this phase.

- **Tokens:** ink, muted text, warm neutral canvas, white surfaces, forest-green primary, restrained teal/blue information, amber review, red errors; semantic tokens for focus, border, surface and status.
- **Typography:** Inter for interface and data; Instrument Serif reserved for product identity or rare editorial emphasis, not dense workflow labels.
- **Spacing/layout:** 4 px base scale; constrained readable content; dense tables at 44 px minimum row height; responsive sidebar becomes an accessible mobile drawer/menu.
- **Primitives:** Button, TextField, PasswordField, Alert, StatusBadge, PageHeader, Breadcrumbs, AppSidebar, AppHeader, LoadingState, EmptyState, ErrorState, ConfirmAction.
- **Application shell:** persistent product identity, route breadcrumb, authorized global search only when implemented, facility context only when available from session, user role and sign out.
- **Forms:** explicit labels, help text, inline errors, keyboard focus, pending and success states; no color-only status cues.
- **Motion:** short transitions for navigation and disclosure only; honor reduced-motion preference.

### Responsive behavior

- Desktop (>= 1024 px): fixed-width/collapsible sidebar, compact global header, content canvas.
- Tablet (768–1023 px): collapsible navigation, preserve table key fields and allow horizontal scroll only where necessary.
- Mobile (< 768 px): compact header with menu button and accessible nav drawer, single-column forms, stacked actions, tab list scroll/overflow with clear active state, table rows transformed to readable summaries where practical.
- At all sizes: avoid clipped controls and horizontal page overflow; keep status and next action visible; support keyboard-only navigation and visible focus.

## API dependencies and availability

Existing contracts in `frontend/src/lib/api.js` include login/me, referral list/create/manual/get, approval/transitions/history/versions, clinic/doctor/patient/appointment APIs, assignment/patient linking, and deterministic demo scenario/reset calls. The Phase 0.5 audit documents backend authorization boundaries.

No backend changes are required for Phase 1A. `/api/auth/me` is sufficient to validate the persisted bearer token and obtain current username, role and display name. Global search, aggregate metrics, paginated referral list, global audit feed, directory departments, persistent user preferences, and user/facility settings are not currently supported and are deferred.

## Phase 1A scope and acceptance criteria

1. Add a cohesive semantic token layer and shared primitives without replacing the stack.
2. Replace the public opening with a focused welcome/login experience. Login still uses the existing auth contract and exposes actionable errors/loading state.
3. Bootstrap persisted sessions through `/api/auth/me`; pending validation shows a neutral loading state, invalid sessions clear and return to welcome, and role/username derive from the verified response.
4. Protect internal routes after bootstrap. Backend authorization remains authoritative.
5. Provide a responsive shell with grouped, role-aware links only for implemented routes. Later-phase placeholders are not navigable.
6. Preserve current referral workflows and existing Phase 0.5 demo/reset behavior.
7. Update the blueprint where implementation decisions differ from this plan.

## Testing strategy

- Unit/component tests: welcome copy and semantic labels; login success/failure/loading; session bootstrap success, expiry/401 and network failure; protected route behavior; role-specific shell navigation; keyboard focus/menu behavior at mobile layout.
- Existing API/auth expectations: use mocked HTTP boundaries for frontend tests; never call a live provider. Backend auth/config/referral tests remain unchanged and are run as regression coverage.
- Build: `npm run build`.
- Visual verification: run the actual app with the existing backend or isolated test fixture where available; inspect desktop and mobile layouts in a browser and save actual screenshots. Do not treat generated mockups as evidence.
- Phase 1A does not test dashboard aggregates, referral filtering, workspace tabs or coordination views; those belong to later subphases.

## Phase 1A implementation status — 2026-12-15

**Status: implemented.** The detailed Phase 1 screen designs above remain the product blueprint; only the Phase 1A foundation was implemented.

- Replaced `/` and `/login` with a focused welcome/sign-in screen, including a real authentication form, actionable loading/error states, clinician-control language, workflow illustration, and a demo-entry affordance that reveals instructions without prefilling credentials.
- Added shared semantic design tokens, brand mark, action button, form styles, accessible focus treatment, reduced-motion handling, and responsive layout rules.
- Added `GET /api/auth/me` session verification on startup. Protected routes wait for verification, distinguish an unavailable server from a rejected session, and offer retry or return-to-sign-in behavior.
- Replaced the previous flat navigation with Workspace and Coordination groups. New Referral is visible only to admin/referring clinician; unsupported My Work Queue, global Audit & Activity, notifications, and Settings are not shown as links.
- Kept `/pricing` as a redirect to the focused public entry. The previous marketing and pricing components remain in the source tree pending later dependency/deprecation review; the existing Product Information page remains reachable inside the authenticated shell but is not a primary navigation item.
- No backend or database changes were made in Phase 1A. Existing Phase 0.5 API contracts are used.
- Frontend verification: **6 tests passed** across the AuthContext and navigation-policy suites; optimized production build succeeded.
- Backend regression: **41 tests passed, 0 failed**, across authentication/workflow and Phase 0.5 configuration tests; one existing Starlette/AnyIO deprecation warning.
- Actual browser visual check: see Phase 1A.1 evidence below.
- React code review found no other critical/high React-specific issues. It reaffirmed the existing bearer token in `localStorage` as a critical security limitation already recorded in the baseline; cookie-based session migration is outside Phase 1A and remains required before real-patient or production use.

### Phase 1A acceptance status

- [x] Design tokens and reusable shell primitives.
- [x] Focused public welcome/authentication experience.
- [x] `/api/auth/me` session bootstrap and protected route state.
- [x] Role-aware navigation for existing routes only.
- [x] Preserve deterministic synthetic demo entry and Phase 0.5 workflows.
- [x] Frontend auth/navigation tests and production build.
- [x] Mobile welcome screenshot captured and visually inspected in the browser session.
- [ ] Desktop browser visual inspection and persistent screenshot artifact.

At the Phase 1A handoff, Phase 1B had not started.

## Phase 1B operational screens — 2026-12-15

**Status: implementation complete; visual verification and regression reporting recorded in `docs/CLINBRIDGE_2027_PHASE_1B_REPORT.md`.**

- Dashboard and referral register read the authenticated `GET /api/referrals` response only. The server's row-level authorization remains authoritative; all aggregates and filters operate on the returned visible set.
- Dashboard counts use the backend workflow statuses (`created`, `reviewed`, `approved`, `sent`, `acknowledged`, `closed`, `rejected`). It calls the scope “referrals available to your account.” Distribution includes zeros and flags unrecognized values. It omits unsupported facility, SLA, outcome, productivity, and quality analytics.
- Role attention summaries reflect only existing workflow states with actions supported for each role. The “sent” state is described as internal workflow and not external hospital delivery.
- The register filters returned records by status, created date, destination, assignee, and search over supported ID, patient ID, reason, destination, creator, and assignee values. It offers active filter chips and individual/all reset.
- The response does not return patient names, source facility names, or a general `updated_at` value. The screens omit those columns; the register uses available patient identifier/demographic context and creation date. API pagination does not exist, so all returned records are shown and the limitation is explicit.
- No backend, API, schema, authorization, or database changes were made in Phase 1B. No additional dependencies were introduced.

## Phase 1A.1 welcome refinement — 2026-12-15

**Status: implemented and visually inspected.** This refinement preserves Phase 0.5 and Phase 1A authentication, session, and deterministic demo contracts.

- Rebalanced the welcome screen around the actual workflow: referral intake → structured information → clinician review → handover coordination. Replaced marketing style copy with operational purpose, optional AI assistance, and clinician oversight.
- Refined authentication hierarchy, field spacing, focus/error/loading states, browser autofill styling, and the synthetic demo explainer. Demo access now reveals instructions and leaves credentials blank; it does not imply an automatic sign-in.
- Distinguished invalid `/auth/login` credentials from failed `/auth/me` session verification. Session verification errors no longer claim the credentials were incorrect. Existing service-unavailable and generic service error feedback remain distinct.
- Evidence screenshots are saved under `docs/evidence/phase-1a-1/`: before and after at 1366 × 768, 1440 × 900, and 390 × 844, plus a mobile demo-entry interaction. Browser layout checks found no desktop document overflow or mobile horizontal overflow. Keyboard focus was visibly checked; autofill CSS and reduced-motion behavior were inspected. A saved-password autofill session was not used, so native browser autofill appearance was not independently exercised.
- Focused frontend tests and production build are recorded in the Phase 1A.1 completion report. No backend, API contract, authorization, database, or session-storage model changes were made.
- The bearer token in `localStorage` remains a security limitation from the baseline audit and security backlog. Cookie-session migration remains out of scope for this visual refinement.

Phase 1B has since been implemented; see the Phase 1B section above.

## Phase 1C1 new referral intake — 2026-12-16

- Implemented a role-aware, six-step intake flow for manual, unstructured-text, and authorized deterministic synthetic scenario methods.
- Manual intake uses existing patient, clinic, and doctor directory contracts and supported manual referral fields. Urgency remains undocumented unless explicitly recorded; blank medication and allergy fields remain undocumented.
- Added non-persistent preview contracts returning the existing structured referral model fields, deterministic validation, documentation score, source evidence, and SBAR. Manual preview shares the same builder as manual creation. Text preview reuses configured extraction, validation, provenance, and handover services. Synthetic preview reuses existing scenario fixtures and does not call the provider.
- Final confirmation uses existing create/run APIs. The server-created record is cached and the user is routed to the workspace only after successful creation. Preview failures preserve form state and do not create referrals.
- Evidence excerpts are heuristic and labeled accordingly. Current validation contracts do not classify every field as critical or optional and do not expose a separate ambiguous-field list; the UI only displays findings the backend returns. Mobile progress is presented as an accessible compact step counter and progress bar; desktop keeps completed-step navigation.
- Text extraction runs again during final submission. Preview output is advisory; the persisted response is authoritative and must be reviewed in the workspace. A future server-held short-lived analysis token would be needed to guarantee the exact previewed extraction is the one persisted.
- Saved drafts, attachment storage, patient record creation, and autosave were not added.

## Phase 1C2 intelligent referral workspace — 2026-12-16

**Status: implemented and visually verified; recorded in `docs/CLINBRIDGE_2027_PHASE_1C2_REPORT.md`.**

- Replaced the previous workspace view in `frontend/src/pages/ReferralWorkspacePage.jsx` with a persistent referral identity/status header, breadcrumb (`Workspace → Referrals → Referral ID`), role- and state-scoped workflow actions, and a six-tab review architecture (`Overview`, `Clinical data`, `Intelligence`, `SBAR handover`, `Activity`, `Versions`) with `?tab=` URL query synchronization.
- Built all tabs directly from persisted backend records (`GET /api/referrals/{id}`, `history`, `versions`, `versions/{n}`, plus optional linked `patient`, `clinic`, and `doctor` lookups). Missing fields remain explicitly labeled `Not documented` without inferring negative findings or units.
- **Extraction consistency decision:** Preserved the Phase 1C1 decision not to introduce temporary server-side preview storage for AI extraction reuse because the current single-worker/SQLite prototype lacks an appropriate secure retention and atomic-consumption boundary. For `intake_source === "ai"`, the Intelligence and SBAR tabs explicitly state that the persisted extraction is authoritative and must be re-reviewed before approval.
- **Evidence & quality disclaimers:** Heuristic excerpts are labeled `Heuristic source excerpt — not verified source location` with no fabricated offsets or confidence percentages; the documentation score is labeled `Not a Clinical Risk Score`.
- **Authoritative backend workflow:** Workflow transitions, SBAR editing/approval, and rejection respect the Phase 0.5 role matrix (`app/rules/workflow.py`). Receiving clinicians can inspect SBAR and perform `acknowledged` / `closed` / `rejected` transitions where permitted, but cannot edit or approve SBAR. Successful mutations invalidate and refresh `referral`, `referral-history`, `referral-versions`, and `referrals` query caches; failed mutations leave persisted UI state unchanged.

## Phase 1D handover coordination, work queues & directory — 2026-12-16

**Status: implemented and visually verified; recorded in `docs/CLINBRIDGE_2027_PHASE_1D_REPORT.md`.**

- **Handover Tracking (`/app/tracking`):** Replaced the Kanban-only board with a structured operational tracking workspace featuring account-scoped status summary cards (`created`, `reviewed`, `approved`, `sent`, `acknowledged`, `closed`, `rejected`), multi-field filters with active chips and empty states, desktop table + mobile cards, and a lazy-loaded tracking detail panel (`GET /api/referrals/{id}/history` fetched only on selection). Explicitly labels `"Marked as sent in ClinBridge"` as an internal workflow milestone with no external hospital delivery or receipt.
- **Role-Based Work Queue (`/app/work-queue`):** Added `My Work Queue` under Coordination navigation for all four roles (`admin`, `coordinator`, `referring_clinician`, `receiving_clinician`). Queues derive strictly from authorized `GET /api/referrals` records and `workflow.py` role/state rules, without invented SLAs, due dates, priority predictions, or productivity scores.
- **Assignment & Reassignment (`AssignmentModal`):** Added a reusable assignment modal integrated into Handover Tracking, Work Queue, and Referral Workspace. Added `GET /api/referrals/{id}/assignments` and server-side clinician/facility validation in `POST /api/referrals/{id}/assign` (rejecting unknown clinicians and cross-facility mismatches with 422 before mutation).
- **Directory Transformation (`/app/directory`):** Removed non-core appointment booking UI from `DirectoryPage.jsx` (preserving backend `appointments.py` and `api.js` exports) and rebuilt the screen into a focused **Facility & Clinician Directory** with search, locality/speciality/facility/specialization filters, facility detail inspection, and authorized `"Start referral"` links to `/app/new`.



## Phase 1E integration verification & demo readiness — 2026-12-17

**Status: verified; recorded in `docs/CLINBRIDGE_2027_PHASE_1E_REPORT.md`.**

- **No UI changes were required.** Phase 1E verified the integrated product end-to-end: the full `created → reviewed → approved → sent → acknowledged → closed` lifecycle plus rejection/reopen across all four roles, using the existing screens unchanged.
- **Single source of truth confirmed:** Dashboard, Referral Register, New Referral, Workspace, My Work Queue, Handover Tracking, and Directory all read the same row-level-filtered `GET /api/referrals` payload; queue groups are intentionally overlapping operational views (documented), not exclusive buckets.
- **Cache discipline verified:** mutations update TanStack Query caches only after backend-confirmed responses; per-referral history/version keys are invalidated alongside the list.
- **Test infrastructure fix:** `tests/test_clinbridge_api.py` no longer requires a live server or OpenRouter key — it runs in-process with a deterministic extraction stub; the real provider path is an opt-in labelled integration test. New `tests/test_phase_1e_lifecycle.py` (16 tests) locks in lifecycle, authorization, and failure-atomicity behavior.
- **Isolated demo environment:** `backend/demo_seed_lifecycle.py` seeds six deterministic lifecycle-stage referrals into a separate SQLite file (refuses `clinbridge.db`); procedure documented in `docs/CLINBRIDGE_2027_PHASE_1E_DEMO_RUNBOOK.md`.
- **Responsive/a11y spot-check:** no page-level horizontal overflow at 1440×900, 1366×768, or 390×844; workspace tabs scroll internally on mobile by design; filter inputs are label-associated.
