# ClinBridge 2027 — Phase 1D Report
**Handover Coordination, Role-Based Work Queues & Directory Transformation**

**Date:** 2026-12-16  
**Scope:** Phases 1D.1 – 1D.5 (Handover Tracking, Role-Based Work Queue, Assignment Coordination, Facility & Clinician Directory, Integration & Verification).  
**Branch:** `main` (preserved existing uncommitted Phase 0.5 / 1A / 1B / 1C1 / 1C2 changes per repository safety rules).

---

## 1. Handover Tracking (`frontend/src/pages/TrackingPage.jsx`)

- **Page header & scope:** Displays current user identity, role context, account-visible referral count, and links to `My Work Queue` and `New referral` (for authorized roles).
- **External delivery honesty:** An explicit notice states that `"Marked as sent in ClinBridge"` and internal acknowledgements track coordination inside this prototype only—no external hospital delivery connector or verified transmission receipt exists.
- **Status summary strip:** Interactive counts for all seven backend statuses (`created`, `reviewed`, `approved`, `sent`, `acknowledged`, `closed`, `rejected`), computed strictly from authorized records returned by `GET /api/referrals`.
- **Filtering & pagination note:** Supports search (referral ID, patient ID, destination, clinician, reason), status, destination, assigned clinician, and creation date range (`Created from` / `Created through`), with active filter chips, individual/all reset, and explicit empty/error states. Documents that `GET /api/referrals` is currently unpaginated.
- **Tracking list & detail panel:** Desktop table and mobile cards open a lazy-loaded **Tracking Detail Panel** (`GET /api/referrals/{id}/history` is fetched only when a referral is selected, avoiding N+1 requests on the list). Shows referral identity, origin/destination, facility ID, assigned clinician, SBAR review state (`Approved handover` vs `Draft — pending approval`), persisted workflow lifecycle stepper (`Created → Reviewed → Approved → Sent → Acknowledged → Closed`, plus `Rejected` / `Reopen`), role-gated workflow actions (`WorkflowActionControls`), and a direct link to the 6-tab Referral Workspace.

---

## 2. Role-Based Work Queue (`frontend/src/pages/WorkQueuePage.jsx`)

- **Navigation & routing:** Added `/app/work-queue` (`My Work Queue`) under the `Coordination` navigation group in `frontend/src/layout/navigation.js`, `frontend/src/App.js`, and `frontend/src/layout/AppLayout.jsx`.
- **Role-specific queues (`getRoleWorkQueues` in `referralOperations.js`):**
  - **Admin:** Intake review (`created`), Awaiting approval (`reviewed`), Requires assignment (unassigned active), Ready to mark sent (`approved`), Awaiting acknowledgement (`sent`), Awaiting closure (`acknowledged`), Rejected (`rejected`), Completed (`closed`).
  - **Coordinator:** Requires assignment, Assigned & active, Awaiting acknowledgement (`sent`), Awaiting closure (`acknowledged`), Rejected — coordination needed (`rejected`), Ready to mark sent (`approved`), Intake review (`created`). System-wide prototype scope.
  - **Referring clinician:** Needs review (`created`), Awaiting approval (`reviewed`), Ready to mark sent (`approved`), Rejected — revision needed (`rejected`), Internally sent & active (`sent`, `acknowledged`), Completed (`closed`). Scoped to authored referrals.
  - **Receiving clinician:** Requires acknowledgement (`sent`), Acknowledged — awaiting closure (`acknowledged`), Assigned incoming, Unassigned facility referrals, Rejected or closed. **Never** exposes `Approve handover` or `Assign` / `Reassign` actions.
- **Data honesty:** No invented due dates, SLA deadlines, priority predictions, escalation timers, completion estimates, or productivity scores. Every action checks role + state and waits for backend confirmation before updating TanStack Query caches.

---

## 3. Assignment & Coordination (`AssignmentModal.jsx` & Backend Validation)

- **Reusable `AssignmentModal` (`frontend/src/components/AssignmentModal.jsx`):** Integrated into `TrackingPage.jsx`, `WorkQueuePage.jsx`, and `ReferralWorkspacePage.jsx`.
  - Loads facilities (`GET /api/clinics`) and facility-scoped clinicians (`GET /api/doctors?clinic_id=...`) with client-side clinician search.
  - Displays persisted assignment history (`GET /api/referrals/{id}/assignments`).
  - Requires explicit confirmation when reassigning an already-assigned referral.
  - Invalidates `["referrals"]`, `["referral", id]`, `["referral-history", id]`, `["referral-versions", id]`, and `["referral-assignments", id]` on success.

### Backend changes (`backend/app/api/referrals.py`)

- **Added `GET /api/referrals/{referral_id}/assignments`:** Returns `list[ReferralAssignment]` ordered chronologically from `referral_assignments`, guarded by `_can_view_referral`.
- **Enhanced `POST /api/referrals/{referral_id}/assign`:**
  - Validates `assigned_clinician_id` against `db.get_doctor(...)` and active accounts in `db.get_user(...)`; rejects unknown/inactive clinicians with HTTP `422` before any mutation.
  - Enforces facility-clinician consistency when `target_clinic_id` resolves to a known clinic and the clinician has a `clinic_id` (rejects cross-facility mismatches with HTTP `422`).
  - Wraps referral update, `insert_referral_assignment`, `save_referral_version`, and `record_referral_event` in a single `with db.get_connection() as conn:` transaction.

---

## 4. Facility & Clinician Directory (`frontend/src/pages/DirectoryPage.jsx`)

- **Facility directory:** Search by name, ID, locality, address, or speciality; filter by locality and speciality; inspect facility details and associated clinicians; and launch `"Start referral"` (`/app/new?clinicId=...`) for authorized roles (`admin`, `referring_clinician`).
- **Clinician directory:** Search by name, ID, specialization, qualification, or facility; filter by facility and specialization; displays only actual backend fields (`name`, `id`, `specialization`, `qualification`, `clinic_name`, `clinic_locality`, `phone`, `email`, `availability`).
- **Removed from primary directory UI:** Removed the non-core appointment booking modal, `listAppointments` / `createAppointment` calls, and `"Appointments in Database"` counter from `DirectoryPage.jsx`. Backend `backend/app/api/appointments.py`, `backend/app/api/patients.py`, and `frontend/src/lib/api.js` exports are preserved intact.

---

## 5. Authorization Matrix (Verified Against `backend/app/rules/workflow.py`)

| Action / Endpoint | Admin | Coordinator | Referring Clinician | Receiving Clinician |
|---|---|---|---|---|
| View referral & assignment history | All | All | Authored (`created_by`) | Assigned or facility-scoped unassigned |
| Assign / Reassign (`POST /assign`) | Yes | Yes | Own referrals only | **Denied (403)** |
| Mark reviewed (`created → reviewed`) | Yes | Yes | Own referrals | **Denied (403)** |
| Approve SBAR (`created/reviewed → approved`) | Yes | **Denied (403)** | Own referrals | **Denied (403)** |
| Mark sent internally (`approved → sent`) | Yes | Yes | Own referrals | **Denied (403)** |
| Acknowledge (`sent → acknowledged`) | Yes | Yes | **Denied (403)** | Yes |
| Close (`acknowledged → closed`) | Yes | Yes | **Denied (403)** | Yes |
| Reject (`created/reviewed/approved → rejected`) | Yes | Yes | Own referrals | Yes |
| Reopen (`rejected → created`) | Yes | Yes | Own referrals | **Denied (403)** |

---

## 6. Test & Build Verification

- **Backend tests (`cd backend; .\.venv\Scripts\python.exe -m pytest --ignore=tests/test_clinbridge_api.py -q`):**
  - **158 passed, 2 skipped, 0 failed** (plus 2 existing Starlette/AnyIO deprecation warnings).
  - Includes 3 new tests in `backend/tests/test_phase_d_coordination.py` verifying assignment history, reassignment superseding, invalid clinician rejection (`422`), cross-facility rejection (`422`), no-mutation-on-denial, and receiving clinician `403` enforcement.
  - Note: `tests/test_clinbridge_api.py` remains excluded in offline regression runs because it requires a live external server and OpenRouter calls.
- **Frontend tests (`cd frontend; npm test -- --watchAll=false`):**
  - **8 suites passed, 37 tests passed, 0 failed, 0 skipped.**
  - Includes 6 new tests in `frontend/src/pages/phase1dCoordination.test.jsx` and updated `frontend/src/layout/navigation.test.js`.
- **Production build (`cd frontend; npm run build`):**
  - **Compiled successfully** (`main.b725a5bb.js` 156.92 kB gzipped, `main.28716e5e.css` 21.35 kB gzipped; existing Node `DEP0176` `fs.F_OK` deprecation warning).

---

## 7. Browser Visual Verification (`docs/evidence/phase-1d/`)

Verified against the built production frontend + FastAPI backend backed by an isolated temporary SQLite database seeded with synthetic referrals. All 11 captures reported **0 console errors** and **`no_overflow=True`** (`scrollWidth <= innerWidth`):

| Screenshot | Dimensions | View |
|---|---|---|
| `01-handover-tracking-1440x900.png` | 1440 × 900 | Handover Tracking desktop with detail panel open |
| `02-handover-tracking-1366x768.png` | 1366 × 768 | Handover Tracking compact desktop |
| `03-handover-tracking-mobile-390x844.png` | 390 × 844 | Handover Tracking mobile layout |
| `04-coordinator-work-queue-1440x900.png` | 1440 × 900 | Coordinator Work Queue |
| `05-referring-work-queue-1440x900.png` | 1440 × 900 | Referring Clinician Work Queue |
| `06-receiving-work-queue-1440x900.png` | 1440 × 900 | Receiving Clinician Work Queue |
| `07-facility-directory-1440x900.png` | 1440 × 900 | Facility Directory with detail panel |
| `08-clinician-directory-1440x900.png` | 1440 × 900 | Clinician Directory |
| `09-assignment-modal-1440x900.png` | 1440 × 900 | Assignment Modal with persisted history |
| `10-tracking-empty-filter-1440x900.png` | 1440 × 900 | Handover Tracking empty filter state |
| `11-admin-work-queue-1440x900.png` | 1440 × 900 | Admin Work Queue |

---

## 8. Implemented vs. Future Capabilities & Remaining Gaps

- **Implemented:** Internal handover tracking, role-based work queues, clinician/facility assignment with persisted assignment history and server-side validation, and Facility & Clinician Directory.
- **Future / Out of scope for Phase 1D:** External hospital-to-hospital transmission (FHIR/ABDM), delivery receipts, SLA/aging contracts, server-side pagination for `GET /api/referrals`, and `HttpOnly` cookie session migration (bearer tokens remain in `localStorage` as documented in the Baseline Audit).
