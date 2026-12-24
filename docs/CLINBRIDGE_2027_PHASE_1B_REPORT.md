# ClinBridge 2027 — Phase 1B Report

**Date:** 2026-12-15  
**Branch:** `codex/phase-1b-operational-dashboard`  
**Status:** Complete. Phase 1C has not started.

## Objective

Deliver a role-aware operational dashboard and referral register using only the authenticated user's visible referral records and the existing ClinBridge design system.

## Implementation

### Operational dashboard

- Added visible referral, created, awaiting acknowledgement, completed, and rejected counts. Each value derives from the existing workflow status fields in `GET /api/referrals`.
- Labeled all figures as referrals available to the account; did not imply organization-wide totals.
- Added a status distribution that displays each supported backend state, including zero counts, with an accessible text legend. Unrecognized statuses remain counted and visibly identified.
- Added role-specific workflow attention links for states where the current role has a supported workflow transition. The roles follow the existing transition matrix: admin, coordinator, referring clinician, and receiving clinician.
- Added recently created referral links and permission-gated new-referral actions. “Sent” is explicitly described as an internal workflow marker, not external delivery.
- Added loading skeletons, empty state, retryable service error, forbidden-access state, and a notice when cached data remains after a refresh failure.

### Referral register

- Added search over fields returned by the authorized response: referral ID, patient ID, reason, destination, creator, and assignee.
- Added status, created-date range, destination, and authorized-list assignee filters; active chips can be removed individually, and all filters can be cleared.
- Added a desktop table and a mobile referral-card layout. Rows link to the existing referral workspace; new-referral entry is only shown for admin and referring-clinician roles.
- Uses existing patient ID or documented age/sex context. It does not invent patient names, facility names, or updated timestamps.
- States that the API list is unpaginated and shows every returned record; no frontend pagination was fabricated.

### Shell correction discovered during visual review

Moved the Sonner toast region outside the application grid. Its section element had been participating in grid placement, which moved the sidebar and constrained the main content to the sidebar width. The corrected shell keeps the sidebar and content in their intended columns.

## API and backend

- Used the existing TanStack Query cache key `['referrals']` and `GET /api/referrals`, which applies server-side row visibility before returning data.
- No backend/API/schema/authorization or database code was changed. No dependencies were added.
- The displayed backend fields do not include source facility names or a general `updated_at` timestamp. The dashboard uses creation date for “Recently created.”
- The current referral API returns all authorized records without pagination. Large data volumes will need a separately designed and tested pagination/aggregation contract.

## Role-specific behavior

| Role | Dashboard attention states | New referral |
| --- | --- | --- |
| Admin | Created, reviewed, approved, sent, acknowledged | Shown |
| Coordinator | Created, approved, sent, acknowledged | Hidden |
| Referring clinician | Created, reviewed, approved | Shown |
| Receiving clinician | Sent, acknowledged | Hidden |

Frontend visibility is a usability aid; backend authorization remains authoritative.

## Verification

- Frontend: `npm test -- --watchAll=false` — **5 suites passed, 18 tests passed**.
- Production build: `npm run build` — **compiled successfully**. The existing Node `fs.F_OK` deprecation warning remains.
- Backend regression: `python -m pytest tests/test_auth_and_workflow.py tests/test_phase05_config.py tests/test_referral_search.py -q` — **56 passed**, with two existing AnyIO/Starlette deprecation warnings. No provider tests were run.
- `git diff --check` passed; Git emitted existing LF-to-CRLF working-tree notices.
- React review found no remaining actionable React-specific issues.
- Actual browser review: no console errors. Tested configured viewport sizes 1366 × 768, 1440 × 900, and 390 × 844. Desktop table and mobile cards/navigation were inspected. At each size, document width matched the browser content width, with no horizontal overflow.

### Screenshot evidence

Saved under [`docs/evidence/phase-1b`](/C:/Users/dell/OneDrive/Desktop/clynora-main/docs/evidence/phase-1b). The browser viewport was set to the sizes in the first column. The CUA screenshot capture returns the visible content surface, whose pixel dimensions can be smaller when browser scrollbars or capture scaling are present; each file name records both the configured viewport and the actual JPEG pixel dimensions.

| Screen | Configured viewport | Saved JPEG pixels |
| --- | ---: | ---: |
| Dashboard | 1366 × 768 | 1351 × 760 |
| Dashboard | 1440 × 900 | 1440 × 810 |
| Dashboard | 390 × 844 | 375 × 812 |
| Referral register | 1366 × 768 | 1366 × 768 |
| Referral register | 1440 × 900 | 1440 × 900 |
| Referral register | 390 × 844 | 375 × 812 |

The `viewport-…` segment names the configured CSS viewport; `capture-…` names the actual screenshot pixel dimensions. The capture API produced varying pixel sizes for dashboard captures despite the exact configured viewport, so this limitation is recorded rather than presenting the files as pixel-identical viewport images.

## Features removed or changed

- Removed unsupported dashboard claims/analytics from the dashboard surface: the hard-coded four-hour acknowledgement threshold, average documentation-quality statistic, missing-field frequency panel, and quality distribution. Existing referral validation data and workspace functionality remain intact.
- No routes or backend capabilities were deleted.

## Known limitations and remaining work

- The API is unpaginated and does not provide facility display names or general updated timestamps.
- A single visible account list is used for both the dashboard and register; large scopes may need server-side pagination/aggregates later.
- Referral delivery remains an internal workflow state; no hospital transmission is implemented.
- The bearer session remains in `localStorage`, as documented in the baseline security backlog; this phase does not change authentication.
- Phase 1C still covers the new-referral stepper and referral detail/intelligence workspace design.

Visual verification used an isolated temporary SQLite database and one deterministic synthetic demo scenario. The repository database was not reset or used for this browser demonstration. No commit or push occurred.
