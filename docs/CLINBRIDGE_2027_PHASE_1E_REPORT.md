# ClinBridge 2027 — Phase 1E Report
**End-to-End Product Integration, Lifecycle Verification & Demo Readiness**

**Date:** 2026-12-17
**Scope:** Workstreams A–G (lifecycle, cross-page consistency, API test
reliability, failure recovery, synthetic demo data, demo readiness,
visual/responsive verification).
**Branch:** `main`. All prior-phase work remains uncommitted and untouched;
no commit or push was performed.

---

## 1. Executive summary

Phase 1E was an integration and reliability checkpoint. The audit confirmed
that the Phase 1C1/1C2/1D implementation is fundamentally sound: the backend
state machine, role authorization, transactional audit/version writes, and
frontend query invalidation all behave correctly under end-to-end testing.

The single real defect found was **test infrastructure**, not product code:
`backend/tests/test_clinbridge_api.py` required a live server at
`127.0.0.1:8000` *and* a working OpenRouter key, producing 7 environment
dependencies errors in every offline run. It has been rewritten to run
in-process against an isolated temporary database with a deterministic
extraction stub, and the real-provider path is preserved as an explicitly
labelled, opt-in integration test.

New deliverables: a 16-test lifecycle/authorization/failure suite, an
isolated repeatable demo seeder (`demo_seed_lifecycle.py`), a demo runbook,
and 30 browser evidence captures at the three required viewports.

**No production application code required changes.** Every product defect
candidate investigated (cache staleness, queue membership, authorization
gaps, transaction partial-writes) verified as already correct.

## 2. Pre-existing repository condition (pre-flight audit)

- Branch `main`; HEAD `c4e6c78 Initial project upload` (+1 older commit).
- Working tree was already dirty with all Phase 0.5–1D work uncommitted
  (28 modified files, ~30 untracked files including prior phase reports and
  `docs/evidence/`). All preserved; nothing was reverted.
- Backend: FastAPI + SQLite (`app/db.py` lazy `DATABASE_URL` resolution),
  stdlib-auth (PBKDF2 + HMAC tokens), `app/rules/workflow.py` state machine.
- Frontend: React CRA/craco + TanStack Query; pages consume a single
  `GET /api/referrals` list (row-level filtered server-side).
- Prior claims verified: Phase 1D reported "158 passed, 2 skipped" backend
  and "37 passed / 8 suites" frontend — **both reproduced exactly** before
  changes, plus the same 7 `test_clinbridge_api.py` environment errors.

## 3. Architecture inspected

- `backend/app/api/referrals.py` — all referral endpoints; `_can_view_referral`
  row-level ACL; `_apply_transition` revalidates state + role inside one DB
  transaction with audit event; approve performs atomic created→reviewed→
  approved with upfront role checks (no partial mutation on 403).
- `backend/app/rules/workflow.py` — `ALLOWED_TRANSITIONS` +
  `TRANSITION_ROLES` matrices (coordinator excluded from SBAR approval;
  receiving clinician excluded from approve/assign/reopen).
- `backend/app/db.py` — normalized columns canonical, JSON dual-write,
  `referral_events` + `referral_versions` immutable history, assignment
  superseding, lazy per-call `DATABASE_URL`.
- `backend/app/api/demo.py` + `services/demo_scenarios.py` — deterministic
  offline demo contract (6 scenarios, no provider calls).
- Frontend: `lib/api.js` axios client + 401 interceptor; mutations invalidate
  `["referrals"]`, `["referral", id]`, `["referral-history", id]`,
  `["referral-versions", id]` only after backend confirmation;
  `referralOperations.js` mirrors (but never replaces) server-side policy.

## 4. Implemented changes

| File | Change |
|---|---|
| `backend/tests/test_clinbridge_api.py` | Rewritten: live-server `requests` suite → in-process `TestClient` + temp SQLite DB + deterministic extraction stub. Added preview non-persistence, manual intake, and unauthenticated-access tests. Real OpenRouter path kept as opt-in `test_live_provider_extraction`. |
| `backend/tests/test_phase_1e_lifecycle.py` | **New.** 16 tests covering the full lifecycle across all four roles, rejection/reopen, authorization negatives, invalid/terminal transitions, failure atomicity, and cross-page (API-level) consistency. |
| `backend/demo_seed_lifecycle.py` | **New.** Isolated demo seeder: refuses `clinbridge.db` unless `--allow-dev-db`; idempotent (clears only `is_demo` rows of demo accounts); seeds 6 referrals at created/rejected/sent/acknowledged stages with consistent events, versions, timestamps, and assignments. |
| `docs/CLINBRIDGE_2027_PHASE_1E_DEMO_RUNBOOK.md` | **New.** Repeatable demo procedure (env vars, startup, accounts, sequence, cleanup). |
| `docs/evidence/phase-1e/` | **New.** 30 PNG captures + `capture_phase1e.mjs`, `live_transition.mjs`, `responsive_check.mjs` driver scripts. |
| `docs/CLINBRIDGE_2027_PHASE_1E_REPORT.md` | This report. |
| `docs/CLINBRIDGE_2027_UX_BLUEPRINT.md` | Appended Phase 1E section. |

**No changes to `backend/app/**` or `frontend/src/**` were necessary.**

## 5. Files changed and why

- `test_clinbridge_api.py` — eliminates the 7 environment-dependent errors;
  preserves every original assertion (health, list, missing-info creation,
  medication-allergy conflict, demographic conflict, shorthand extraction,
  approve/status flow) through the real HTTP surface.
- `test_phase_1e_lifecycle.py` — converts the Phase 1E lifecycle mandate into
  repeatable regression coverage so future changes can't silently break
  role scoping or transition integrity.
- `demo_seed_lifecycle.py` — satisfies the "repeatable synthetic demo in an
  isolated database" requirement without touching the dev DB or duplicating
  uncontrolled seeds.

## 6. Backend test results

```
cd backend && .venv/Scripts/python -m pytest tests -q
184 passed, 3 skipped, 0 failed  (70.7s, pytest-xdist -n 2 loadscope)
```

- Previous baseline reproduced first: 158 passed, 2 skipped, **7 errors**
  (all `test_clinbridge_api.py` connection failures — confirmed root cause:
  `requests` to `REACT_APP_BACKEND_URL`/`127.0.0.1:8000` with no server).
- After refactor: the 7 errors are gone; the file contributes 10 passed +
  1 skipped; the new lifecycle file contributes 16 passed.
- Skips (3): two pre-existing `requires_api_key` OpenRouter integration
  tests in `test_pipeline.py`/`test_auth_and_workflow.py`, plus the new
  opt-in `test_live_provider_extraction`. All require
  `RUN_OPENROUTER_INTEGRATION_TESTS=1` + a real `OPENROUTER_API_KEY` and are
  labelled environment-dependent — ordinary regression runs make **zero**
  external calls (extraction is monkeypatched at the
  `app.api.referrals.extract_clinical_fields` boundary).

## 7. Frontend test results

```
cd frontend && CI=true npm test -- --watchAll=false
Test Suites: 8 passed, 8 total
Tests:       37 passed, 37 total
```

## 8. Production build result

```
cd frontend && CI=true npm run build
Compiled successfully.
156.92 kB main.js (gzip) / 21.35 kB main.css (gzip)
```

## 9. Role-by-role workflow verification

Verified end-to-end via `test_phase_1e_lifecycle.py` (real HTTP, isolated
DB) **and** a live browser-driven transition:

| Role | Verified |
|---|---|
| Admin | Views all records; performed/allowed every transition class in tests; history + versions readable. |
| Coordinator | Review (`created→reviewed`), assign/reassign with 422 validation, send/ack/close permitted; **approve → 403 with zero mutation** (asserted status, events, versions unchanged). |
| Referring clinician (`dr.deshmukh`) | Manual intake creation, review, SBAR approve (incl. atomic created→reviewed→approved), send, reject/reopen own referrals; cannot acknowledge/close (403). |
| Receiving clinician (`dr.rao`) | Facility-scoped visibility (assigned + unassigned-facility triage), acknowledge, close; approve/assign/reopen all 403; cross-facility isolation verified (CLN-PUN-01 assignment invisible to CLN-PUN-05 clinician). |

Full happy path `created→reviewed→approved→assigned→sent→acknowledged→
closed` asserted at every step for status, persisted re-read, audit event
type/order, version snapshots, and per-role list membership. Rejection
(with mandatory reason) → reopen → re-approval verified. Terminal `closed`
has no outgoing transitions (all attempts 400/409).

**Live UI proof:** as `dr.rao` in the real browser, "Acknowledge receipt" →
confirm dialog → backend persisted `status=acknowledged,
acknowledged_by=dr.rao` (screenshots
`1440x900-receiver-workspace-{before,after}-ack.png`).

## 10. Cross-page synchronization verification

All pages consume the same row-level-filtered `GET /api/referrals`; there
is no second data path to drift. Verified:

- After each lifecycle stage, per-role list membership and status match the
  detail endpoint exactly (asserted in `test_queue_relevant_visibility_…`
  and `test_full_lifecycle_all_roles`).
- Reassignment supersedes the prior assignment row; the previous assignee
  loses visibility and the new assignee gains it (`test_reassignment_…`).
- TanStack Query invalidation inspected: every mutation invalidates
  `["referrals"]` + per-referral history/versions keys only **after**
  backend confirmation; `setQueryData` uses the server-returned record.
  No stale-cache or false-success path found.
- **Queue overlap (documented, intentional):** role work queues are
  operational views, not exclusive buckets — e.g. admin "Requires
  assignment" overlaps status buckets; receiving "Assigned incoming"
  overlaps "Requires acknowledgement". This matches different
  responsibilities, not a defect.

## 11. Failure and transaction testing

Covered by new + existing tests:

- Invalid transitions → 409; unknown status → 400; closed is terminal.
- Reject without/blank reason → 400/422; approve with whitespace
  `edited_sbar` → 422 **before** mutation; malformed JSON → 422.
- Unknown clinician assignment → 422 with referral, versions, events, and
  assignment rows all unchanged (atomicity asserted).
- Coordinator approve denial → 403 with zero mutation (upfront role check).
- 401 for unauthenticated access to list/detail/history/transitions.
- 404 for unknown referral IDs; 404 for unknown `patient_id` on manual
  intake; manual preview verified non-persistent.
- Frontend: submit buttons disable while mutations are pending; reject
  requires a reason; error toasts use `getErrorMessage` (no false success).
- **Duplicate submission:** prevented in UI (pending-disable + explicit
  clinician-confirmation checkbox). Backend has no idempotency key — a
  retried POST creates a second referral. Documented as a limitation,
  not silently "fixed" (non-idempotent operation; speculative retry logic
  was correctly not added).

## 12. Synthetic scenario coverage

`demo_seed_lifecycle.py --db <isolated>` produces, deterministically:

| Requirement | Coverage |
|---|---|
| Complete referral | `DEMO-LC01-CLEAN-CARDIO` (created) + `DEMO-LC06-PUNE-SPECIAL` (acknowledged) |
| Missing clinical info | `DEMO-LC02-MISSING-INFO` (created) |
| Medication-allergy inconsistency | `DEMO-LC03-MED-ALLERGY` (created) |
| Unstructured/extraction review | `DEMO-LC05-MESSY-SHORTH` (sent; terse shorthand scenario) |
| Rejected → revision | `DEMO-LC04-DEMOGRAPHIC` (rejected, reason persisted) |
| Assigned awaiting acknowledgement | `DEMO-LC05-MESSY-SHORTH` (sent, `DOC-PUN-08`/`CLN-PUN-05`) |

All `is_demo=1`, fictional data only, consistent events/versions/timestamps.
The pre-existing `/api/demo/scenarios` catalog (6 deterministic scenarios,
no provider calls) is reused unchanged. The seeder refuses the dev DB and
is idempotent.

## 13. Browser evidence inventory

`docs/evidence/phase-1e/` — 30 PNGs + 3 driver scripts:

- Referring clinician (`dr.deshmukh`): dashboard, register, new-referral,
  workspace, work-queue, tracking, directory × {1440×900, 1366×768,
  390×844} = 21 captures.
- Receiving clinician (`dr.rao`): work-queue, tracking, workspace ×
  {1440×900, 390×844} = 6 captures.
- Live transition: `1440x900-receiver-workspace-{before,after}-ack.png`.
- `responsive_check.mjs` results (all pages × 3 viewports): **zero
  page-level horizontal overflow**; the workspace tab strip scrolls
  internally via `overflow-x-auto` on mobile (intentional); filter inputs
  use `<label>`/`sr-only` association (initial automated flag was a
  checker limitation — verified by code inspection).
- Console errors: **0**; failed requests: **0** across all captures.

## 14. Remaining limitations

- No backend idempotency keys for create/transition POSTs (UI-level
  duplicate prevention only).
- `GET /api/referrals` is unpaginated (documented on Tracking page).
- Live OpenRouter extraction quality is only covered by opt-in
  integration tests; deterministic stub covers wiring/validation.
- "Sent" is internal-only by design; no external delivery connector.

## 15. Deferred work

- Phase 2 advanced intelligence — explicitly out of scope.
- Backend pagination, idempotency keys, real provider CI job — candidates
  for a future hardening phase.

## 16. Final engineering assessment

Phase 1E acceptance criteria are met: the full authorized lifecycle is
tested for all four roles, persisted data is consistent across every
consumer of the single backend source, failure paths produce no false
state, test results are real and reproducible offline, the demo is
repeatable and isolated, and browser evidence exists at all required
viewports. The product boundary (clinician-in-the-loop, no autonomous
clinical claims) is preserved — no production code changes were needed.
