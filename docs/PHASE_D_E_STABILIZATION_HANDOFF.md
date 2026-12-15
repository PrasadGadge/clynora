# ClinBridge Phase D/E Stabilization Handoff

## Verified Checkpoint State

- Repository root: `C:/Users/dell/OneDrive/Desktop/clynora-main`
- Branch: `main`
- No commit or push was performed during this checkpoint.
- This checkpoint created this handoff document only.
- `GET /api/health` was verified with a temporary local backend process and returned HTTP 200 with `{"status":"ok","service":"ClinBridge"}`.

## Phase Status

Earlier reported status:

- Phase C: manual clinical intake, patient linking, routing, assignments, RBAC, workflow, audit, and versioning implemented.
- Phase D.0: privacy audit completed.
- Phase D.1/D.1.1: conservative pre-provider sanitization and verification implemented.
- Phase D.2: privacy boundary hardening implemented.
- Phase D.3-Lite: centralized outbound provider boundary and guard implemented.
- Phase D.4: extraction provider abstraction implemented.
- Phase E: deterministic local source traceability implemented.
- Phase E.1: conservative negation, uncertainty, and list-evidence handling implemented.
- Phase E.1.1: conflicting source mention detection implemented.

Verified in this checkpoint:

- Targeted privacy/provenance tests passed.
- Non-live backend suite passed with live API tests excluded.
- Live `tests/test_clinbridge_api.py` was not run because it exercises live API creation paths that can trigger real OpenRouter extraction calls.

## Provider Architecture

Verified source boundary:

- `extract_clinical_fields()` sanitizes raw referral text with `sanitize_referral_text(raw_text)` before obtaining and calling the provider.
- The application path calls `provider.extract(sanitization.sanitized_text)`, so provider implementations receive sanitized text.
- `get_extraction_provider()` currently selects `OpenRouterExtractionProvider`.
- `OpenRouterExtractionProvider._request_extraction()` calls `_assert_safe_for_external_llm(sanitized_text)` before constructing the OpenRouter request.
- The one real OpenRouter extraction call site is `backend/app/services/extraction_providers.py`, at `client.chat.completions.create(...)`.

Provider-call search used:

```powershell
rg -n "OpenAI\(|chat\.completions\.create|openrouter\.ai|generate_source_evidence|get_extraction_provider" backend\app backend\tests
```

Result: exactly one real application call site was found in `backend/app/services/extraction_providers.py`; other hits were constants, provider selection, provenance calls, or mocked test calls.

## Privacy Boundary

Verified behavior:

- Sanitization occurs before provider access in the application extraction path.
- The OpenRouter provider runs a deterministic boundary guard before the external request.
- External LLM disabled mode is covered by tests and prevents provider construction/call.
- Provider retry/error logging records attempt counts, model, timeout, elapsed time, and exception type; inspected logs do not include raw clinical text, response bodies, API keys, or authorization headers.
- Tests verify sanitized-only outbound provider payload behavior through mocked OpenRouter clients.

Limitations:

- The sanitizer is conservative and regex/rule based; it cannot guarantee removal of every possible identifier wording.
- The boundary guard checks deterministic sanitizer invariants, not semantic privacy risk.
- Live API tests were intentionally not executed in this checkpoint to avoid new real external extraction requests.

## Provenance Behavior

Verified behavior:

- Provenance generation is deterministic and local.
- Provenance does not call an external LLM.
- Evidence is copied from local source spans only.
- Unmatched fields retain null evidence.
- Common negation and uncertainty patterns cause evidence to remain null for positive extracted claims.
- Multi-item list evidence is attached only when every item is independently supported by the same exact source span; otherwise the field evidence remains null.
- Conflicting positive/negative mentions of the same candidate return null because the current `SourceEvidence` model cannot represent both spans safely.
- Existing validator, quality score, SBAR, and workflow behavior are covered by regression tests and were not modified in this checkpoint.

Limitations:

- Provenance matching is heuristic, not comprehensive clinical NLP.
- Ambiguous wording may produce null evidence even when a clinician could interpret it.
- The current evidence model has one `source` string per field and does not support item-level or conflict-aware provenance.

## Test Commands And Results

Targeted deterministic tests:

```powershell
cd C:\Users\dell\OneDrive\Desktop\clynora-main\backend
.\.venv\Scripts\python.exe -m pytest tests\test_privacy_boundary.py tests\test_provenance.py -v
```

Result:

- Collected: 54
- Passed: 54
- Skipped: 0
- Failed: 0
- Errors: 0

Non-live backend suite:

```powershell
cd C:\Users\dell\OneDrive\Desktop\clynora-main\backend
.\.venv\Scripts\python.exe -m pytest tests\ --ignore=tests\test_clinbridge_api.py -v
```

Result:

- Collected: 98
- Passed: 96
- Skipped: 2
- Failed: 0
- Errors: 0
- Warnings: 2 Starlette/TestClient deprecation warnings

Health check:

```powershell
cd C:\Users\dell\OneDrive\Desktop\clynora-main\backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
Invoke-WebRequest -Uri http://127.0.0.1:8000/api/health -UseBasicParsing -TimeoutSec 10
```

Result: HTTP 200. The temporary server was stopped after the check.

## Tests Not Run

- `tests/test_clinbridge_api.py` was not run in this checkpoint because its live API create-referral tests call `/api/referrals`, which invokes AI extraction and can trigger real OpenRouter requests.
- Gated OpenRouter integration tests were not enabled.
- No frontend tests were run; frontend work was outside this checkpoint scope.

## Current Working Tree Warning

The working tree already contains dirty and untracked files. Do not reset, clean, stash, revert, overwrite, or delete them without explicit owner approval.

Tracked modified files reported by `git status --short`:

- `backend/app/api/referrals.py`
- `backend/app/auth.py`
- `backend/app/db.py`
- `backend/app/schemas/entities.py`
- `backend/app/schemas/referral.py`
- `backend/app/services/extractor.py`
- `frontend/public/index.html`
- `frontend/src/lib/api.js`
- `frontend/src/pages/NewReferralPage.jsx`

Untracked files reported by `git status --short`:

- `backend/app/services/extraction_providers.py`
- `backend/app/services/privacy.py`
- `backend/app/services/provenance.py`
- `backend/tests/test_data_model_evolution.py`
- `backend/tests/test_phase_c_intake.py`
- `backend/tests/test_privacy_boundary.py`
- `backend/tests/test_provenance.py`
- `newreferral_diff.txt`

This checkpoint adds:

- `docs/PHASE_D_E_STABILIZATION_HANDOFF.md`

## Recommended Phase F Starting Scope

Start Phase F with operational observability only:

- Structured backend logging.
- Request correlation IDs.
- Safe operational error visibility.
- No clinical payloads in logs.
- No secrets, API keys, authorization headers, raw provider response bodies, or raw referral text in logs.

Do not begin Phase F from this checkpoint. This document is only a handoff.
