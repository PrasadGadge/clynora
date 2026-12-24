# ClinBridge 2027 — Phase 1E Demonstration Runbook

Repeatable, isolated synthetic demonstration of the full referral lifecycle.
All patients, clinicians, and facilities are fictional seed data. No real
patient information is used. No external AI provider is required for the
deterministic demo path.

---

## 1. Prerequisites

- Python 3.11+ with the backend virtualenv (`backend/.venv`).
- Node.js with frontend dependencies installed (`frontend/node_modules`).
- No secrets are required for the deterministic demo. `CLINBRIDGE_DEMO_PASSWORD`
  defaults to the value in `backend/.env`; the accounts below use it.

## 2. Environment variables

Backend (`backend/`):

| Variable | Value for demo | Notes |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./demo_lifecycle.db` | Isolated demo DB — **not** `clinbridge.db` |
| `CLINBRIDGE_ENVIRONMENT` | `development` | Allows demo-account seeding |
| `CLINBRIDGE_DEMO_PASSWORD` | value from `backend/.env` | Shared password for all demo accounts |
| `ALLOWED_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` | Default is fine |
| `OPENROUTER_API_KEY` | optional | Only needed for live AI text extraction; the deterministic demo never calls it |

Frontend (`frontend/.env` already contains):

```
REACT_APP_BACKEND_URL=http://127.0.0.1:8000
```

## 3. Prepare the isolated demo database

From `backend/`:

```powershell
.\.venv\Scripts\python demo_seed_lifecycle.py --db demo_lifecycle.db
```

This creates `backend/demo_lifecycle.db` containing the Pune directory, the
four demo accounts, and six synthetic referrals at different lifecycle
stages. The script refuses to target `clinbridge.db` unless
`--allow-dev-db` is passed, and re-running it clears only `is_demo` referrals
owned by demo accounts before reseeding (idempotent, no duplicates).

Seeded referrals (all `is_demo`, author `dr.deshmukh`):

| Referral ID | Scenario | Status | Purpose |
|---|---|---|---|
| `DEMO-LC01-CLEAN-CARDIO` | Clean cardiology referral | `created` | Live walkthrough start |
| `DEMO-LC02-MISSING-INFO` | Missing information | `created` | Validation findings |
| `DEMO-LC03-MED-ALLERGY` | Medication/allergy conflict | `created` | Clinician-verification finding |
| `DEMO-LC04-DEMOGRAPHIC` | Demographic inconsistency | `rejected` | Rejection/reopen path |
| `DEMO-LC05-MESSY-SHORTH` | Clinical shorthand | `sent` (assigned `DOC-PUN-08`) | Acknowledgement demo |
| `DEMO-LC06-PUNE-SPECIAL` | Specialist routing | `acknowledged` (assigned `DOC-PUN-08`) | Closure demo |

## 4. Start the services

Terminal 1 — backend (isolated DB):

```powershell
cd backend
$env:DATABASE_URL = "sqlite:///./demo_lifecycle.db"
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Terminal 2 — frontend:

```powershell
cd frontend
npm start
```

Open `http://localhost:3000`.

## 5. Synthetic accounts

Password for all accounts: `CLINBRIDGE_DEMO_PASSWORD` (see `backend/.env`).

| Username | Role | Scope |
|---|---|---|
| `admin` | admin | System-wide |
| `dr.deshmukh` | referring_clinician | Authored referrals; clinician `DOC-PUN-01`, facility `CLN-PUN-01` |
| `dr.rao` | receiving_clinician | Assigned/facility `CLN-PUN-05`; clinician `DOC-PUN-08` |
| `coordinator1` | coordinator | System-wide coordination (cannot approve SBAR) |

## 6. Demonstration sequence — happy path

1. **Referring clinician login** — sign in as `dr.deshmukh`.
2. **Dashboard** (`/app`) — review attention items and status counts.
3. **New referral** (`/app/new`) — either:
   - *Manual intake*: fill the structured form → preview → review
     validation findings → confirm creation; or
   - *Demo scenario*: choose a deterministic scenario → preview → confirm.
   The created referral appears in the register with status `Created`.
4. **Clinical information review** — open the referral workspace
   (`/app/referrals/<id>`), review extracted fields, documentation-quality
   findings, and source evidence.
5. **SBAR review and approval** — as `dr.deshmukh`, approve the handover
   (status → `Approved`). SBAR remains a draft until this step.
6. **Coordinator assignment** — sign in as `coordinator1` (or use admin),
   open the referral in Tracking or Workspace, assign `DOC-PUN-08`
   (Dr. Vivek Rao, CLN-PUN-05) via the assignment dialog.
7. **Internal send** — as `dr.deshmukh`, "Mark sent internally"
   (status → `Sent`). Note the on-screen honesty notice: sent is an internal
   ClinBridge milestone, not external hospital delivery.
8. **Receiving clinician login** — sign in as `dr.rao`; the referral appears
   in My Work Queue under "Requires acknowledgement".
9. **Acknowledgement** — open the workspace and click "Acknowledge receipt"
   (confirm dialog) → status `Acknowledged`.
10. **Closure** — click "Close handover" → status `Closed`.
11. **Persisted history and versions** — in the workspace Activity and
    Versions tabs, show the full audit trail and snapshots.

## 7. Alternative path — rejection and reopening

Using `DEMO-LC04-DEMOGRAPHIC` (already `rejected`):

- As `dr.deshmukh` or `coordinator1`, open the workspace → "Reopen for
  revision" → status returns to `Created`, rejection reason cleared.
- Edit/re-review, approve, and continue the happy path.
- Any role permitted by policy may also reject from `created`/`reviewed`/
  `approved` with a mandatory reason (try it on `DEMO-LC02-MISSING-INFO`).

## 8. Expected visible results

- Every transition shows a success toast **and** persists — verify by
  refreshing the page or checking Activity/Versions tabs.
- Work Queue, Tracking, Register, and Dashboard all reflect the same
  persisted status (single backend source of truth).
- `dr.rao` never sees "Approve handover" or "Assign" actions; the backend
  returns 403 if attempted directly.
- `coordinator1` can coordinate and assign but cannot approve SBAR (403).

## 9. Cleanup

The demo database is fully isolated. To reset:

```powershell
cd backend
.\.venv\Scripts\python demo_seed_lifecycle.py --db demo_lifecycle.db --reset
```

To remove entirely: stop the backend, delete `backend/demo_lifecycle.db`.
The development database `backend/clinbridge.db` is never modified by this
procedure.

## 10. What this demo does NOT show

- No external hospital-to-hospital transmission ("sent" is internal only).
- No real AI extraction unless `OPENROUTER_API_KEY` is configured; the
  deterministic scenario path calls no external provider.
- No FHIR/ABDM integration.
- Synthetic data only — not clinical validation.
