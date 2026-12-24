# ClinBridge 2027 — Phase 2D Report
## AI Provider Telemetry & Extraction Reliability

**Status:** Implemented and verified (offline). Branch
`devin/phase-2d-provider-reliability` (created from the verified Phase 2B
working tree; checkpoint `phase-2d-20261217-170704` taken outside the repo
before edits).
**Scope:** Provider/model metadata, request-time model configuration,
extraction telemetry, retry/error classification, failed-attempt records,
preview→create consistency (analysis tokens), evaluation integration,
additive persistence.
**Not in scope (unchanged):** Phase 2C typed clinical information states,
clinical negation rules, SBAR evidence anchoring (2E remainder), new
providers, OCR/voice/FHIR/ABDM, documentation-quality formula.

---

## 1. What changed and why

The Phase 2.0 audit (§6) found the extraction pipeline was a black box:
the model was bound at import time, provider/model/version were never
persisted, all errors retried identically, failure states were dead enum
values, and preview/create each re-called the provider independently.
Phase 2D makes the existing pipeline measurable, reproducible and
resilient — observability only, no clinical-semantics change.

## 2. Provider & model metadata (Workstream A)

`ExtractionTelemetry` (new schema, `app/schemas/referral.py`) records per
run:

- `run_id` (UUID hex, minted at the extraction boundary),
- `extraction_method` (`provider_llm | manual_entry | demo_scenario |
  eval_fixture | test_stub`),
- `provider`, `model`, `prompt_version` (`system-prompt-v1`),
  `prompt_sha256` (SHA-256 of the exact `SYSTEM_PROMPT` text — changes
  iff the prompt changes),
- `extraction_version` (`extraction-v1`), `parser_version`
  (`schema-parser-v1`),
- `attempts`, `duration_ms` (monotonic clock), `outcome`,
  `error_category`, `started_at`/`completed_at`.

- Successful provider runs persist truthful metadata on
  `ReferralRecord.extraction_telemetry` (additive optional field inside
  the existing `data` JSON — no migration, old records read with
  `None`).
- Manual intake and deterministic demo scenarios persist telemetry with
  `provider=None`, `model=None`, `outcome="not_used"` and the true method
  label — nothing claims an LLM was involved.
- `FieldEvidence.provider/model/extraction_version` (Phase 2B nullable
  fields) are now populated from the same telemetry at analysis time.
- Nothing is fabricated: injected/eval providers report their real class
  name and leave model/prompt fields null.

## 3. Request-time model configuration (Workstream B)

`OpenRouterExtractionProvider.extract()` now resolves
`settings.openrouter_model` **once per call** from validated settings and
passes it explicitly through `_request_extraction(sanitized_text,
settings=…, model=…)`. The import-time `MODEL` global is gone; one run
uses one consistent provider/model/prompt configuration end-to-end.
Environment changes take effect on the next request without restart.
Test-injected providers are unaffected (they never read settings).

## 4. Extraction telemetry (Workstream C)

- `extract_clinical_fields_with_telemetry(raw_text, provider=None,
  *, extraction_method=…)` → `(ExtractedReferral, ExtractionTelemetry)`.
  `extract_clinical_fields` remains as a backward-compatible wrapper
  (eval/tests unchanged).
- Duration uses `time.monotonic()`; timestamps are UTC ISO.
- The provider attaches `last_run` telemetry to every outcome — success
  and failure — including attempt count and final category.
- Telemetry contains **metadata only**: no raw referral text, no provider
  payloads, no keys/tokens. Verified by test (synthetic email/phone
  canaries never appear in persisted attempt rows).

## 5. Retry & error classification (Workstream D)

`extraction_providers.py` now classifies every failure into a stable
category before deciding:

| Category | Retryable? |
|---|---|
| `timeout`, `provider_unavailable` (conn/5xx-transport), `rate_limited` (429), `provider_server_error` (5xx) | yes — bounded `MAX_RETRIES=3`, exponential backoff `0.8·1.5^(n-1)`, bounded `Retry-After` honored (≤5 s) |
| `provider_auth_error` (401/403), `provider_config_error` (missing key, empty provider response), `provider_request_error` (other 4xx), `malformed_output`, `schema_validation_failure`, `privacy_boundary`, `unexpected_internal` | **no** — permanent on first failure |

Consequences:

- Malformed JSON and schema-validation failures are **not** retried as
  transport errors (previously all exceptions burned 3 attempts).
- Arbitrary exceptions default to `unexpected_internal` — permanent.
- The final failure category is reported on telemetry and in the
  structured `provider_extraction_failed` log event
  (`error_category`, `attempts` — both added to the observability
  allowlist; still no payloads/messages).
- Client-facing messages remain the privacy-safe whitelist; provider
  exception details never reach API responses.

## 6. Failure states & attempt records (Workstream E)

Two distinct concepts, per the spec:

1. **Persisted referrals** carry `extraction_telemetry` describing the
   extraction that produced them (`outcome="success"` today — a failed
   extraction never creates a record, by design; no partial referrals).
2. **`extraction_attempts` table** (new, additive) stores metadata-only
   telemetry for extractions that fail *before* referral creation:
   attempt id (= run_id), actor, method/provider/model/versions,
   attempts, duration, outcome, error_category, correlation id.
   Written from `_record_failed_attempt` on the 502/503 paths; failures
   to write telemetry never mask the original error.

`ai_extraction_status` mapping: success→`success`; malformed/schema→
`malformed`; provider/disabled failures→`unavailable`/`failed` per
category. Dead enum values are now reachable where a real record exists.

## 7. Preview→create consistency (Workstream F) — implemented

Phase 1C1's known limitation (preview and create each re-called the
provider, so results could differ) is resolved with a **server-held
analysis token**:

- `POST /api/referrals/preview` runs the normal analysis, then stores
  the full analysis payload server-side in `analysis_tokens` and returns
  only an opaque token (`secrets.token_urlsafe(32)`; only its SHA-256 is
  persisted).
- `POST /api/referrals` accepts optional `analysis_token`. When present,
  `consume_analysis_token` verifies hash + **owner binding** + expiry
  (15 min TTL) + single-use and marks it consumed **in the same
  transaction** as the referral write — atomic, replay-safe, and safe
  across workers/restarts (SQLite-backed, not in-memory).
- The persisted referral is built **only** from the server-held payload
  (`_record_from_analysis_payload`) — browser-submitted clinical fields
  are never trusted; the provider is not re-called.
- No token (older clients, direct API use) → unchanged re-extraction
  path. Expired/foreign/replayed tokens → 409 with a clear message.
- Clinical content never enters browser storage; the token itself is
  opaque and useless without the server row.
- Frontend: `createReferral(rawText, analysisToken)` sends the token
  held in React state only.

## 8. Evaluation integration (Workstream G)

- `eval/runner.py` uses `extract_clinical_fields_with_telemetry`;
  per-example records now carry `telemetry` (run_id, provider, model,
  attempts, duration, outcome, error_category), `latency_ms`,
  `provider_attempts`, `error_category`.
- Result files record `prompt_sha256`, `extraction_version`,
  `parser_version`, provider/model mode, dataset version + manifest
  hash, run_id, git revision/dirty flag — alongside the existing fields.
- `InstrumentedOpenRouterProvider` delegates `name`/`model`/`last_run`
  so live runs report real provider identity.
- New offline run `offline-clinbridge-eval-v1.0-20261217T115440Z-…json`
  written alongside (never overwriting) prior results; still labelled
  `offline_fixture_regression` — **not** live model accuracy. Live mode
  remains opt-in (`RUN_OPENROUTER_EVAL=1` + key).

## 9. Privacy & security (Workstream H)

- Sanitized-only boundary unchanged (`_assert_safe_for_external_llm`
  still enforced immediately before the wire).
- Telemetry/attempt rows contain no raw text or provider payloads —
  regression-tested with email/phone canaries.
- API keys read from validated settings per request; never logged,
  never returned.
- Evidence V2 hashes/offsets unaffected; all Phase 2B tests still pass.

## 10. Database & API compatibility

- `extraction_attempts` + `analysis_tokens` are new `CREATE TABLE IF NOT
  EXISTS` — additive, no migration, no destructive change.
- `extraction_telemetry` lives inside the existing `data` JSON;
  `_row_to_referral_record` validates it defensively (invalid telemetry
  → `None`, never breaks reads).
- `NewReferralRequest.analysis_token` is optional → old clients
  unaffected; `ReferralPreview.analysis_token`/`extraction_telemetry`
  and `ReferralRecord.extraction_telemetry` are additive response fields.

## 11. Tests

`tests/test_phase_2d_telemetry.py` — **20 tests**, all offline/mocked:

- Request-time model resolution (model change between calls), prompt
  hash stability, run_id, duration, success metadata.
- Retryable: timeout, 429 (+Retry-After), 5xx, connection error.
- Permanent: auth, bad-request, malformed JSON, schema failure — each
  asserted to run **exactly once**.
- Bounded max retries (3) on persistent timeout.
- Disabled external LLM → `disabled` outcome, 0 attempts.
- Failed preview → 502, **no referral created**, metadata-only attempt
  row (canary check).
- Token: preview→create consistency (provider called once), replay 409,
  cross-user 409, unknown token 409, expiry 409, hash-only storage,
  atomic single-consume.
- Manual + demo telemetry truthful-null provider.
- Telemetry DB round-trip; offline eval serialization.

Updated for the new contract (same intent, not weakened):
`test_observability.py` provider-failure test (permanent config error,
1 attempt, `error_category` in structured log), extraction monkeypatch
sites in `test_clinbridge_api.py`, `test_phase_c_intake.py`,
`test_auth_and_workflow.py`, `test_referral_search.py` (now stub
`extract_clinical_fields_with_telemetry` → `(extracted, telemetry)`).

**Results:** backend **263 passed, 3 skipped**; frontend **37 passed**;
`craco build` compiled successfully.

## 12. Known limitations

- Retries still use blocking `time.sleep` inside the sync endpoint —
  acceptable at demo scale (carried over from before; noted in audit §6.3).
- A new `OpenAI` client is still constructed per attempt — minor overhead,
  no connection reuse (unchanged).
- No circuit breaker / provider-health dashboard; telemetry is persisted
  but no alerting exists yet.
- `extraction_attempts`/`analysis_tokens` have no retention job —
  tokens self-purge on write; attempts accumulate (small, metadata-only).
- Live-mode eval instrumentation is implemented but unexercised (opt-in,
  costs provider credits).
- Analysis tokens store the full analysis payload (same sensitivity as a
  persisted referral) server-side for ≤15 min — justified vs. the
  alternative (re-extraction inconsistency); documented here for review.

## 13. Remaining Phase 2 work

- **2C** — typed clinical information states (`explicitly_absent`,
  ambiguous, clinician-confirmed) — gated on clinician review.
- **2E remainder** — evidence-anchored SBAR.
