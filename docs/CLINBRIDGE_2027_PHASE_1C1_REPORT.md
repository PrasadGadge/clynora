# ClinBridge 2027 — Phase 1C1 Report

**Date:** 2026-12-16  
**Scope:** Advanced new referral workflow and clinical intake experience.  
**Branch:** `codex/phase-1c1-referral-intake`

## Outcome

Implemented a six-step, role-aware referral intake journey: choose intake method, patient and destination, clinical information, structure information, validation review, and final confirmation. The flow uses in-memory state only and creates a referral only after explicit confirmation and a successful response from the existing backend.

## Workflow and API contracts

- **Manual intake:** existing `GET /api/patients`, `/api/clinics`, `/api/doctors`; new non-persistent `POST /api/referrals/manual/preview`; existing manual create endpoint on final confirmation.
- **Unstructured intake:** new non-persistent `POST /api/referrals/preview`; it reuses the configured extractor, privacy gateway, validation, provenance, and SBAR services. External processing remains optional and provider failures remain visible.
- **Synthetic demo:** existing authorized `GET /api/demo/scenarios` catalog and new non-persistent `GET /api/demo/scenarios/{scenario_id}/preview`; the preview reuses the six server-side deterministic fixtures and does not call an AI provider. Final submission uses the existing demo scenario run contract.
- Preview routes do not persist referrals, versions, or audit events. The final confirmation blocks repeated submissions, preserves form data on failure, and routes to the persisted referral workspace only after a successful create response.

## Implemented experience

- Method cards distinguish manual, optional provider-backed text extraction, and authorized synthetic deterministic scenarios.
- Patient, facility, clinician, and clinical information fields follow existing request/response schemas. Directory selections use existing lookup contracts; unsupported patient identifiers, departments, attachment upload, and persistence were not introduced.
- Missing medication and allergy data stay undocumented. Urgency is blank unless supplied. The flow does not claim drafts or autosave.
- Validation review shows the backend documentation-quality calculation and labels it “Not a Clinical Risk Score.” Missing fields, validator-returned conflicts, structured values, heuristic source excerpts, and SBAR are shown without invented confidence or source offsets.
- Mobile progress now uses a compact step label and accessible progress bar; desktop retains clickable completed steps. Conflict messages use the validator’s explanation without an added duplicate warning.
- Text extraction is repeated by the existing create API at final submission because no server-held preview token/draft contract exists. The persisted result is authoritative and is identified as such in the flow.

## Components and files

The workflow is implemented in `frontend/src/pages/NewReferralPage.jsx`, with focused tests in `frontend/src/pages/NewReferralPage.test.jsx`. Backend preview contracts and shared analysis logic live in `backend/app/api/referrals.py`, `backend/app/api/demo.py`, `backend/app/schemas/referral.py`, and `backend/app/services/demo_scenarios.py`. API client methods are in `frontend/src/lib/api.js`. Frontend tests mock API boundaries; backend tests exercise preview authorization, determinism, non-persistence, and mocked extraction.

No database schema or authentication model changes were made.

## Verification

- Frontend test suite: **22 passed across 6 suites**, including the intake workflow tests and mobile progress accessibility assertion.
- Backend regression suite: **66 passed**, 1 existing Starlette/AnyIO deprecation warning. No external AI provider tests or calls were used.
- Production frontend build: **successful** after the final UI adjustment (CRA reports an existing Node `fs.F_OK` deprecation warning).
- Genuine browser evidence is stored under `docs/evidence/phase-1c1/`. Captures use the running localhost application and an isolated temporary SQLite database seeded with synthetic demo data; no referral creation mutation or external AI call was made during screenshot capture. Desktop 1366 × 768, desktop 1440 × 900, and mobile 390 × 844 were inspected; mobile document width matched the viewport (390 px). The mobile intake screenshot was refreshed after the compact progress indicator change.

| Evidence | Viewport | Stage |
|---|---:|---|
| `01-intake-method-1366x768.png` | 1366 × 768 | Intake method |
| `02-patient-destination-1440x900.png` | 1440 × 900 | Patient and destination |
| `03-clinical-information-1440x900.png` | 1440 × 900 | Clinical information |
| `04-structure-information-1440x900.png` | 1440 × 900 | Processing state |
| `05-validation-review-1440x900.png` | 1440 × 900 | Validation review |
| `06-final-review-1440x900.png` | 1440 × 900 | Final confirmation |
| `07-intake-method-390x844.png` | 390 × 844 | Mobile intake method |
| `08-clinical-information-390x844.png` | 390 × 844 | Mobile clinical information |
| `09-validation-review-390x844.png` | 390 × 844 | Mobile validation |
| `10-demo-conflict-review-1440x900.png` | 1440 × 900 | Synthetic conflict scenario |

## Limitations and next work

- Validation currently does not expose a comprehensive critical/optional field policy or a distinct ambiguous-field list; the UI does not invent those categories.
- Provenance excerpts are heuristic and do not carry verified source offsets. Provider/model identity is not currently returned by the API.
- Text preview and create can produce different extraction outputs because extraction runs twice. A short-lived server-held analysis token would be needed to guarantee identical results.
- There is no draft persistence, autosave, attachment storage, or patient record creation in this workflow.
- The demo scenario runner creates a referral only on explicit final confirmation and is limited to authorized synthetic demo accounts. External hospital delivery remains outside this scope.
- Phase 1C2 remains referral workspace redesign and evidence/detail presentation.

## Repository safety

No database reset, commit, or push occurred. Browser verification used a temporary isolated database outside the repository. Existing user changes were preserved.

