# ClinBridge 2027 — Phase 1C2 Report

**Date:** 2026-12-16  
**Scope:** Intelligent Referral Workspace & Clinical Information Review (Codex-to-Antigravity handoff continuation, verification, and completion).  
**Branch:** `codex/phase-1c1-referral-intake`

## 1. Workspace architecture

`frontend/src/pages/ReferralWorkspacePage.jsx` implements the persisted referral workspace at `/app/referrals/:id` using React 19, React Router (`useParams`, `useSearchParams`), TanStack Query (`useQuery`, `useMutation`, `useQueryClient`), and Tailwind CSS.

- **Persistent header (`data-testid="workspaceHeader"`):** Displays breadcrumb (`Workspace → Referrals → {referral_id}`), back navigation to `/app/referrals`, monospace referral ID, workflow `StatusBadge`, synthetic demo badge (`is_demo`), patient context, associated facility, destination, assigned clinician, created timestamp, creator username, current workflow state, next available action, and an internal-only notice when `status === "sent"`.
- **Direct-link tab navigation:** Reads and updates the `?tab=` query parameter (`overview`, `clinical`, `intelligence`, `sbar`, `activity`, `versions`), supporting direct linking and browser history navigation.
- **Responsive layout:** Desktop uses a multi-column header with an aligned action rail and horizontal six-tab bar; mobile (`390 × 844`) stacks header facts and actions vertically and provides a horizontally scrollable tab strip without page overflow.
- **Error & loading states:** Uses `LoadingState` skeletons while fetching and `UnavailableState` on 403/404/network errors without leaking protected referral details.

## 2. Six-tab implementation

1. **Overview (`overview`):** Summarizes the referral reason, patient context, destination, assigned clinician, outstanding documentation (`missing_fields`, `potential_conflicts`), recent activity highlights (last 3 events from `GET /api/referrals/{id}/history`), workflow progress stepper, `Documentation Quality Score` compact panel, and record metadata (`created_at`, `created_by`, `intake_source`, `ai_extraction_status`).
2. **Clinical data (`clinical`):** Groups persisted fields into **Patient information**, **Referral and routing**, **Clinical background**, and **Assessment and investigations**. Missing values render as `Not documented` with an explicit note that blank fields do not represent negative clinical findings and no units or values are inferred.
3. **Intelligence (`intelligence`):** Connects **Original referral source** (`raw_text`), **Structured information** (grouped selectable fields across `patient`, `situation`, `background`, `assessment`, `recommendation`), **Evidence review** (`source_evidence` excerpt labeled `Heuristic source excerpt — not verified source location` with no verified offsets or invented confidence), **Validation findings** (missing fields, potential conflicts, possible duplicates), and **Documentation Quality Score** breakdown (`Not a Clinical Risk Score`).
4. **SBAR handover (`sbar`):** Parses and renders Situation, Background, Assessment, and Recommendation from the persisted `sbar` text, distinguishes unapproved drafts from backend-confirmed `approved` (and downstream) states, shows a re-review notice for AI-backed referrals, and provides an SBAR editor only to authorized owners/admins prior to approval.
5. **Activity (`activity`):** Displays referral-scoped persisted events from `GET /api/referrals/{id}/history` with event label, timestamp, change summary, actor, role, and status transition, noting that the store is application history rather than a tamper-proof ledger.
6. **Versions (`versions`):** Lists stored snapshots from `GET /api/referrals/{id}/versions` and loads full snapshot details on selection via `GET /api/referrals/{id}/versions/{version_number}` without inferring field-level diffs.

## 3. Backend contracts used

- `GET /api/referrals/{id}` — authoritative persisted referral record.
- `GET /api/referrals/{id}/history` — referral-scoped activity timeline.
- `GET /api/referrals/{id}/versions` and `GET /api/referrals/{id}/versions/{version_number}` — stored version list and snapshot content.
- `POST /api/referrals/{id}/approve` — clinician approval and optional `edited_sbar` persistence (creates version snapshot and audit events atomically).
- `PATCH /api/referrals/{id}/status` — state-machine-enforced workflow transitions (`reviewed`, `sent`, `acknowledged`, `closed`, `created`).
- `POST /api/referrals/{id}/reject` — rejection with required reason.
- `GET /api/patients/{id}`, `GET /api/clinics/{id}`, `GET /api/doctors/{id}` — optional directory enrichment when linked IDs exist.

## 4. Extraction consistency investigation and outcome

- **Decision preserved:** Temporary server-side storage for AI preview reuse was **not** introduced because the current SQLite/prototype architecture lacks a dedicated secure retention and atomic single-use consumption boundary across workers/restarts.
- **UI & workflow mitigation:** Both the **Intelligence** and **SBAR handover** tabs display an explicit notice when `intake_source === "ai"` stating that the persisted extraction is authoritative, may differ from the earlier preview because extraction runs again at submission, and must be re-reviewed before approval. Client-submitted extracted fields are never trusted as authoritative.

## 5. Role-specific behavior

Workspace action visibility mirrors `backend/app/rules/workflow.py`, while backend enforcement remains authoritative:

- **Admin:** Full visibility and workflow/approval actions.
- **Referring clinician:** Sees and can review, edit/approve SBAR, send internally, reject, or reopen own referrals (`created_by === user.username`).
- **Coordinator:** Can review, send internally, acknowledge, close, reject, or reopen visible referrals; cannot approve SBAR.
- **Receiving clinician:** Can inspect clinical data, intelligence, SBAR, activity, and versions for assigned or facility-scoped referrals; can `acknowledge` (`sent` → `acknowledged`), `close` (`acknowledged` → `closed`), or `reject` (`created`/`reviewed`/`approved` → `rejected`), and **cannot** edit or approve SBAR.

## 6. Components created and modified

- **Refactored / completed:** `frontend/src/pages/ReferralWorkspacePage.jsx` (self-contained workspace shell, persistent header, workflow action rail, and six-tab views).
- **Test suite:** `frontend/src/pages/ReferralWorkspacePage.test.jsx` (fixed `updateReferralStatus` mock parameter order `(_id, status)` and added clinical data and failed approval regression tests).

## 7. Files changed in this handoff continuation

- `frontend/src/pages/ReferralWorkspacePage.test.jsx` — fixed `updateReferralStatus` mock signature and added 2 regression tests.
- `docs/evidence/phase-1c2/04-evidence-and-findings-1440x900.png` — recaptured without fixed-header overlap.
- `docs/evidence/phase-1c2/07-version-history-1440x900.png` — recaptured with Version 1 selected and snapshot content visible.
- `docs/CLINBRIDGE_2027_UX_BLUEPRINT.md` — added Phase 1C2 status summary.
- `docs/CLINBRIDGE_2027_PHASE_1C2_REPORT.md` — created this completion report.

## 8. Workflow actions implemented

- `Mark reviewed` (`created` → `reviewed`)
- `Approve handover` / `Save edits and approve` via SBAR tab (`created`/`reviewed` → `approved`)
- `Mark sent internally` (`approved` → `sent`, labeled as internal workflow only)
- `Acknowledge receipt` (`sent` → `acknowledged`)
- `Close handover` (`acknowledged` → `closed`)
- `Reject referral` (`created`/`reviewed`/`approved` → `rejected`, with required reason)
- `Reopen for revision` (`rejected` → `created`)

All successful mutations update/invalidate `["referral", id]`, `["referral-history", id]`, `["referral-versions", id]`, and `["referrals"]`. Failed mutations display an error toast and leave persisted state unchanged.

## 9. Tests added

In `frontend/src/pages/ReferralWorkspacePage.test.jsx` (9 tests total):

1. Persisted referral header and overview metrics loading.
2. Direct-linked Intelligence tab: original source, persisted extraction caveat, heuristic evidence, and unavailable evidence state.
3. Receiving clinician SBAR read-only inspection (no editor or approve action).
4. Receiving clinician acknowledgement transition on `sent` referral and cache refresh (fixed mock signature `(_id, status)`).
5. Authorized owner SBAR edit + approval and cache refresh.
6. Activity timeline and stored version snapshot loading from referral-scoped APIs.
7. Failed referral retrieval (`403`) showing unavailable state without leaking protected details.
8. Clinical data tab separating documented values from `Not documented` fields.
9. Failed approval (`403`) leaving persisted SBAR and `created` status unchanged.

## 10. Test results

- **Frontend test suite (`cd frontend; npm test -- --watchAll=false`):** **7 suites passed, 31 tests passed, 0 failed, 0 skipped.**
- **Backend regression suite (`cd backend; .\.venv\Scripts\python.exe -m pytest --ignore=tests/test_clinbridge_api.py`):** **155 passed, 0 failed, 2 skipped** (plus 2 Starlette/AnyIO deprecation warnings; no external OpenRouter calls).
- **Full backend pytest discovery (`cd backend; .\.venv\Scripts\python.exe -m pytest`):** **155 passed, 2 skipped, 7 errors** — all 7 errors are in `tests/test_clinbridge_api.py`, which is a live-server `requests` integration module requiring a running external server and blocked in the sandbox (`Direct IP access is not allowed`).
- **Startup investigation:** Both `backend` (`uvicorn server:app`) and `frontend` (`npm start` / `craco start`) start cleanly when invoked with `backend\.venv\Scripts\python.exe` and `HTTP_PROXY` bypassed for `127.0.0.1` in the local sandbox.

## 11. Production build

- **`cd frontend; npm run build`:** Succeeded (`Compiled successfully`, `main.625fd4f9.js` 147.92 kB gzipped, `main.b8b8fc68.css` 21.21 kB gzipped; existing Node `DEP0176` `fs.F_OK` deprecation warning).

## 12. Actual screenshot evidence

Captured against the running application backed by an isolated temporary SQLite database seeded with synthetic demo scenario `med-allergy`. Verified pixel dimensions:

| Evidence | Pixel Dimensions | View |
|---|---|---|
| `docs/evidence/phase-1c2/01-overview-1366x768.png` | 1366 × 768 | Overview tab & persistent header |
| `docs/evidence/phase-1c2/02-clinical-data-1440x900.png` | 1440 × 900 | Clinical data tab |
| `docs/evidence/phase-1c2/03-intelligence-source-1440x900.png` | 1440 × 900 | Intelligence source & structured fields |
| `docs/evidence/phase-1c2/04-evidence-and-findings-1440x900.png` | 1440 × 900 | Evidence review, validation findings & quality score (recaptured below fixed header) |
| `docs/evidence/phase-1c2/05-sbar-handover-1440x900.png` | 1440 × 900 | SBAR handover tab |
| `docs/evidence/phase-1c2/06-activity-timeline-1440x900.png` | 1440 × 900 | Activity timeline tab |
| `docs/evidence/phase-1c2/07-version-history-1440x900.png` | 1440 × 900 | Versions tab with Version 1 snapshot opened (recaptured) |
| `docs/evidence/phase-1c2/08-mobile-workspace-390x844.png` | 390 × 844 | Mobile workspace layout |

## 13. Remaining limitations

- AI text extraction still runs on preview and again on final submission; a short-lived server-held analysis token is deferred until a multi-worker-safe store is introduced.
- Provenance excerpts remain heuristic local text matches without verified character offsets.
- Version history displays stored snapshots as recorded and does not compute synthetic field-level diffs.
- `tests/test_clinbridge_api.py` requires an externally reachable running server and cannot run in the network-isolated sandbox.

## 14. Next development recommendations

- Proceed to **Phase 1D** (Handover Tracking & Directory review/refinement) once authorized.
- Keep `localStorage` bearer-token migration to `HttpOnly` cookies on the pre-production security roadmap.
