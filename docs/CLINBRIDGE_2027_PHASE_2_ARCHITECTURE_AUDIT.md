# ClinBridge 2027 — Phase 2.0 Architecture Audit
**Advanced Intelligence Pipeline, Provenance, Uncertainty & Provider Reliability**

**Date:** 2026-12-17 · **Type:** Audit only — no application code, schema, or
API contract was modified. · **Repo state:** `main`, working tree dirty with
all Phase 0–1E work uncommitted (preserved; see §12).

---

## 1. Existing AI architecture

ClinBridge has **one** extraction architecture (deliberately — Phase 2.0
does not introduce a second):

- **Intake paths:**
  - `POST /api/referrals` — AI-assisted intake (`raw_text` → extract →
    validate → SBAR → persist). Roles: `admin`, `referring_clinician`.
  - `POST /api/referrals/preview` — same pipeline, **non-persistent**.
  - `POST /api/referrals/manual` + `/manual/preview` — fully deterministic
    structured intake; **never calls a provider**.
  - `POST /api/demo/scenarios/{id}/run|preview` — deterministic synthetic
    scenarios; **never calls a provider**.
- **Extraction boundary:** `app/services/extractor.py::extract_clinical_fields`
  is the single application boundary. It sanitizes locally, then delegates
  sanitized text only to `get_extraction_provider()`.
- **Provider:** `OpenRouterExtractionProvider` (the only implementation).
  System prompt enforces extract-only/no-inference rules; output is parsed
  as JSON and validated into `ExtractedReferral` (Pydantic).
- **Post-extraction (deterministic, no LLM):**
  `rules/validator.py::validate_referral` → `services/provenance.py::
  generate_source_evidence` → `services/handover.py::generate_handover`.
- **Persistence:** `ReferralRecord` (normalized columns + JSON dual-write),
  `referral_events` audit trail, `referral_versions` snapshots.

```mermaid
flowchart TD
    subgraph Intake
        A["POST /api/referrals<br/>(raw_text)"] --> B["extract_clinical_fields()"]
        P1["POST /api/referrals/preview"] --> B
        M["POST /api/referrals/manual"] --> D["_build_manual_preview()"]
        DM["POST /api/demo/scenarios/{id}/run"] --> D2["demo_scenarios.py<br/>(deterministic)"]
    end

    subgraph Extraction["AI extraction boundary"]
        B --> S["privacy.sanitize_referral_text()<br/>regex PII masking"]
        S --> G{"enable_external_llm?"}
        G -- no --> E503["HTTP 503 disabled"]
        G -- yes --> PR["OpenRouterExtractionProvider.extract()"]
        PR --> SB["_assert_safe_for_external_llm()<br/>boundary re-check"]
        SB --> API["OpenRouter chat.completions<br/>model=minimax/minimax-m3"]
        API --> PARSE["JSON parse +<br/>ExtractedReferral validation"]
    end

    subgraph Deterministic["Deterministic post-processing (no LLM)"]
        PARSE --> V["validator.validate_referral()<br/>missing/conflicts/score/duplicates"]
        D --> V
        D2 --> V
        V --> PV["provenance.generate_source_evidence()<br/>heuristic span matching"]
        V --> HB["handover.generate_handover()<br/>SBAR template fill"]
    end

    subgraph Persist
        PV --> R["ReferralRecord<br/>status=created"]
        HB --> R
        R --> DB[("SQLite: referrals,<br/>referral_events,<br/>referral_versions,<br/>referral_assignments")]
    end

    R --> FE["Frontend workspace:<br/>Overview / Clinical data /<br/>Intelligence / SBAR /<br/>Activity / Versions"]
```

## 2. Current extraction data flow (call-path detail)

1. `referrals.py::create_referral` / `preview_referral` →
   `_analyze_raw_referral(raw_text, user, intake_source)`.
2. `extract_clinical_fields` loads settings; raises `ValueError` when
   `ENABLE_EXTERNAL_LLM=false` → mapped to **503**; all other provider
   failures → **502**. No partial referral is persisted on failure.
3. `sanitize_referral_text` masks emails, phones, labeled MRN/UHID/Aadhaar/
   patient-ID, labeled patient names (with clinician-name guards), labeled
   addresses → `SanitizationResult`.
4. `OpenRouterExtractionProvider.extract` retries up to **3×** with backoff
   `0.8 × 1.5^(n-1)` s, per-attempt timeout **5 s**, then re-sanitizes the
   payload (`_assert_safe_for_external_llm`) before the HTTP call.
5. OpenAI SDK client (`base_url=https://openrouter.ai/api/v1`,
   `max_tokens=4000`, system+user messages) → `chat.completions.create`.
6. `_parse_extraction`: strips markdown fences, `json.loads`,
   `ExtractedReferral.model_validate` — any failure raises `ValueError`
   (retried like a transport error).
7. Back in `_analyze_raw_referral`: `validate_referral(raw_text, extracted,
   existing_referrals=visible)` → `generate_source_evidence(raw_text,
   extracted)` → `generate_handover(extracted, validation)`.
8. `POST /api/referrals` persists record + version + events in **one**
   `db.get_connection()` transaction.

**Normalization points:** Pydantic schema coercion only. There is **no**
post-extraction normalization layer (no unit canonicalization, no
medication name normalization, no age reconciliation) — values are stored
as the model returned them.

**Omission/inference points:** the system prompt forbids inference; the
schema defaults everything to `None`/`[]`; the validator treats
`None`/`[]`/`""` as missing. `intake_source="ai_fallback"` exists in the
schema but **is never produced** by any code path (dead enum value, like
`ai_extraction_status` ∈ {failed, unavailable, malformed}).

## 3. Provenance audit (`services/provenance.py`)

> **Phase 2B update:** `generate_evidence_v2` now implements items 1, 2, 5
> below (offsets/hashes, multi-span support+conflict, item-level lists,
> explicit unavailable reasons) against the sanitized representation.
> Limitations 3, 4 (display side), 6, 7 still apply — matching is still
> heuristic substring + context-window negation, and derived values still
> carry no evidence. Legacy `generate_source_evidence` is retained for
> dataset annotation and historical reads.

**How it works today:**

- `_source_spans` splits `raw_text` into sentence-like spans (line split,
  then split after `.!?;`).
- For each of the 18 mapped field paths, `_find_source` literal-matches the
  extracted value (case-insensitive substring with word boundaries; special
  `67F/67M` sex shorthand handling) against each span.
- `_has_conflicting_context` rejects a span when a negation/uncertainty
  regex (`no`, `not`, `denies`, `without`, `possible`, `?`, …) appears in a
  ±60/−25-char window around the match → field gets `source=None`.
- List fields: **all** items must each find a span, and all must resolve to
  the **same** span, else `source=None`.

**Actual limitations (verified in code):**

1. **No offsets.** `SourceEvidence = {field_name, value, source}` — `source`
   is a free-text excerpt string; no start/end, no page, no document ID.
2. **Single span per field.** Multiple supporting mentions collapse to the
   first match; multiple *conflicting* mentions silently yield `None`
   (indistinguishable from "no evidence").
3. **Heuristic, not clinical NLP.** Substring matching cannot distinguish
   "allergy: penicillin" from "no allergy to penicillin" except via the
   crude context window; cannot resolve coreference, abbreviations, or
   section semantics.
4. **Raw vs. sanitized mismatch.** The provider extracts from
   *sanitized* text, but evidence is matched against *raw* text — masked
   identifiers can shift content, and evidence excerpts can re-expose raw
   identifiers the sanitizer removed (the excerpt is shown verbatim in the
   UI). This is a **privacy-relevant finding** worth flagging: heuristic
   excerpts bypass the sanitization boundary for display.
5. **List-field all-or-nothing.** One unmatched medication voids evidence
   for the entire medications field.
6. **No evidence for derived/computed values** (quality score, SBAR text,
   duplicate flags) — only the 18 extracted leaf paths.
7. Matching a phrase does **not** prove clinical interpretation — the UI
   already labels excerpts "Heuristic source excerpt — not verified source
   location", which is honest and must be preserved.

**Proposed future schema (design only, not implemented):**

```python
class EvidenceSpan(BaseModel):
    source_id: str            # e.g. "raw_text" | "attachment:<id>"
    source_hash: str          # sha256 of the stable source representation
    start: int | None         # char offsets into that representation
    end: int | None           # None when unreliable — never fabricated
    page: int | None          # only when a real paginated source exists
    excerpt: str              # verbatim span text (post-sanitization policy TBD)
    match_method: Literal["exact", "normalized", "fuzzy", "model_citation", "none"]

class FieldEvidence(BaseModel):
    field_path: str                     # "background.medications[0]"
    extracted_value: Any
    supporting: list[EvidenceSpan]      # 0..n
    conflicting: list[EvidenceSpan]     # 0..n — negated/contradictory mentions
    unavailable_reason: str | None      # "no_match" | "conflicting" | "sanitized_away" | ...
    extraction_method: Literal["llm", "manual", "deterministic", "demo"]
    provider: str | None                # e.g. "openrouter/minimax-m3@2026-12"
    extraction_version: str             # prompt+parser version stamp
    validation_state: str               # untouched | flagged | verified
    clinician_state: Literal["unreviewed", "confirmed", "corrected", "rejected"]
```

Offsets must reference a **named, hashed source representation** (e.g. the
exact `raw_text` string or a stored attachment), never "the document".
No page numbers unless a paginated artifact exists.

## 4. Uncertainty and information-state audit

**States that exist today:**

| Concept | Backend | Frontend |
|---|---|---|
| Not documented | `None`/`[]` → `missing_fields` | "Not documented" text + info icon |
| Explicitly absent | **Does not exist** as a state | n/a |
| Ambiguous | **Does not exist** | n/a |
| Conflicting mention | `potential_conflicts: list[str]` (prose strings) + evidence `source=None` | warning text "clinician verification required" |
| Extracted | non-null field | "Structured value stored" |
| Requires verification | implied by conflicts/duplicates | descriptive text only |
| Clinician confirmed | **Does not exist** (approval is referral-level, not field-level) | n/a |
| Extraction failure | `ai_extraction_status` enum has failed/unavailable/malformed — **never written**; failures are HTTP errors, no record | shows "Not returned" |

**Typed state today:** only `situation.urgency_source ∈
{document, not_documented}` and the status/band enums. Everything else is
implicit.

**Critical correctness property (verified):** blank allergies →
`allergies=[]` → reported *missing*, never rendered as "No known
allergies" (SBAR prints "Not documented"; demo seed allergy "None
documented" is a *documented statement*, correctly distinct).

**Proposed typed model (design only):**

```python
InformationState = Literal[
    "documented",        # value present in source
    "explicitly_absent", # source says "none"/"denies" — distinct from blank!
    "not_documented",    # field empty; says nothing about reality
    "ambiguous",         # multiple plausible readings
    "conflicting",       # contradictory mentions detected
    "extracted_unverified",  # model output, awaiting clinician check
    "clinician_confirmed",
    "clinician_corrected",
]
```

Key rule to encode: **`explicitly_absent` must be produced only by
deterministic evidence of a negative statement** — never inferred from a
blank field, and never from model output alone without a supporting span.

## 5. Validation and SBAR audit (`rules/validator.py`, `services/handover.py`)

**Validation rules (all deterministic, all tested):**

- Missing critical (5): `patient_age`, `patient_sex`, `reason_for_referral`,
  `referred_to`, `referring_physician_contact` — weight 10 each.
- Missing optional: `history`, `medications`, `allergies`, `investigations`,
  `vitals` (all-four-empty) — weight 5 each.
- Range/format: age 0–120; SpO2 digits → 0–100; BP must contain `/`.
- Medication-allergy conflicts: 4 allergen groups (penicillin/PCN, sulfa,
  aspirin/ASA) × substring med matching → "clinician verification required"
  prose. **Deliberately narrow** — not a drug database.
- Demographic: multiple distinct ages across `N-year-old`, `NM/NF`,
  `aged N`/`age N` patterns → conflict.
- Duplicates: same age+sex+destination within 72 h → `possible_duplicates`
  (review flag, never auto-action).
- Score: `100 − 10·crit − 15·conflict − 5·opt`, floor 0; bands
  ≥85 ready / ≥60 needs_info / else requires_attention. **Formula frozen —
  not altered.** Score is labeled "documentation quality, not clinical
  risk" in validator text, SBAR footer, and UI.

**SBAR generation:** pure template fill — every absent field renders
"Not documented". **Unsupported-statement risk is low by construction**;
residual risks:

- `_list_or_flag` joins items with ", " — "Metformin, Amlodipine" is
  ambiguous vs. a single combined string; no per-item grounding.
- `urgency_source` rendered verbatim (`document`/`not_documented`) —
  readable but jargon-y.
- Quality score + calculation embedded in SBAR footer — correct, but a
  consumer could mistake the number for clinical acuity (mitigated by
  adjacent disclaimer).
- ~~No SBAR field carries evidence links — the handover is not
  evidence-anchored even though `source_evidence` exists on the record.~~
  **RESOLVED in Phase 2E:** `SbarEvidenceSet` anchors link each SBAR claim
  to `source_evidence` entries (`field_key`/`item_index`) with explicit
  states; the generator text itself is unchanged.

## 6. AI provider reliability assessment

**Strengths (verified):** 5 s timeout; 3 attempts with backoff; JSON+schema
validation; privacy boundary re-check immediately before the wire; error
details whitelisted (no payload/secret leakage); per-IP rate limit
(20 req/min) on extraction endpoints; login limiter 10/min; no raw text or
response bodies logged; provider receives sanitized text only.

**Weaknesses:**

1. `MODEL = load_settings().openrouter_model` is bound **at import time** —
   env changes require process restart; more importantly the model used is
   **not recorded on the persisted referral** (`provider_used` exists only
   on `ReferralPreview`, never written to `ReferralRecord`). Reproducibility
   gap for Phase 2 evaluation.
2. `except (OpenAIError, ValueError, Exception)` — `Exception` swallows the
   specificity of the first two; retryable vs. permanent errors are not
   distinguished (schema-validation failures burn all 3 retries).
3. `time.sleep` backoff blocks the worker thread (sync endpoint under
   uvicorn sync workers — acceptable at demo scale, noted for scale).
4. A new `OpenAI` client is constructed per attempt — minor overhead, no
   connection reuse.
5. No circuit breaker / provider-health signal; repeated 502s surface only
   as generic errors.
6. Preview and create each call the provider independently — non-determinism
   means previewed extraction can differ from persisted extraction
   (already disclosed in UI; Phase 2 should consider a short-lived
   server-held analysis token — flagged in Phase 1C1 report too).
7. `ai_extraction_status` failure enum values are dead code — failures
   never reach a persisted record, so post-hoc extraction-quality analysis
   has no data source.

**Phase 2D resolution (implemented — see
`CLINBRIDGE_2027_PHASE_2D_REPORT.md`):**

- ~~Weakness 1~~ — model resolved from validated settings **per request**;
  `ExtractionTelemetry` (provider/model/prompt_version/prompt_sha256/
  extraction_version/parser_version/run_id/attempts/duration/outcome)
  persisted on `ReferralRecord.extraction_telemetry` and returned on
  previews; manual/demo record truthful null-provider telemetry.
- ~~Weakness 2~~ — errors classified into stable categories; only
  timeout/unavailable/429/5xx retry (bounded, `Retry-After`-aware);
  malformed output and schema failures are permanent after one attempt.
- ~~Weakness 6~~ — `analysis_tokens` table + `analysis_token` on
  preview/create: owner-bound, 15-min expiry, hash-only storage,
  atomic single-consume in the creation transaction; provider is not
  re-called when a token is presented.
- ~~Weakness 7~~ — failed pre-creation extractions persist metadata-only
  rows to `extraction_attempts` (no raw text/payloads); populated
  `ai_extraction_status` values now reflect real outcomes.
- Weaknesses 3–5 (blocking backoff, per-attempt client construction, no
  circuit breaker) remain — acceptable at demo scale, tracked as
  limitations.

## 7. Privacy considerations

- Sanitizer is conservative regex-based: emails, IN/US-format phones,
  labeled identifiers/names/addresses. **Cannot guarantee** removal of
  unlabeled names, DOBs, rare ID formats, or contextual identifiers — the
  code and docs already state this; Phase 2 must not overclaim.
- Boundary invariant (`_assert_safe_for_external_llm`) ensures only
  sanitized text crosses the provider boundary — verified.
- ~~**New finding:** provenance excerpts are matched against *raw* text and
  rendered verbatim — an excerpt can re-surface an identifier the sanitizer
  masked for the provider.~~ **RESOLVED in Phase 2B:** Evidence V2 generates
  excerpts only against the sanitized representation
  (`sanitized_referral_v1`), records source hash + char offsets, re-checks
  every excerpt fail-closed against the sanitizer, and reports
  `masked_identifier` instead of ever returning raw text. Legacy
  `SourceEvidence` records remain readable via the additive union on
  `source_evidence`. See `CLINBRIDGE_2027_PHASE_2B_REPORT.md`.
- Logging: extraction logs event names/durations/error types only — no
  clinical text. Confirmed clean.

## 8. Testing requirements (for Phase 2 work)

- Evaluation harness must run **offline by default**: recorded provider
  responses (fixtures) or a stub provider; live OpenRouter only under
  `RUN_OPENROUTER_INTEGRATION_TESTS=1` + key, matching existing convention.
- Every new evidence/uncertainty field needs schema + migration tests;
  dual-write compatibility must be preserved (`referrals.data` JSON).
- Provenance changes need adversarial tests: negated mentions, list fields,
  conflicting spans, sanitized-away identifiers.
- No test may assert clinical correctness — only software correctness
  (extraction fidelity vs. ground truth, evidence attribution accuracy).

## 9. Migration compatibility

- `referrals.data` JSON dual-write means new fields can be added to
  `ReferralRecord`/`SourceEvidence` without breaking legacy reads —
  `_row_to_referral_record` already falls back to JSON for absent
  normalized columns. New evidence/uncertainty structures should follow
  the same additive pattern (new JSON column or embedded object), never a
  destructive migration.
- `source_evidence` is stored inside the record JSON — enriching
  `SourceEvidence` is backward-compatible if new keys are optional.

## 10. Prioritized Phase 2 work packages (summary — detail in roadmap doc)

1. **2A — Evaluation baseline:** versioned synthetic dataset + offline
   harness + metrics (no provider changes).
2. **2B — Evidence schema v2:** typed spans/offsets/conflicts behind the
   existing `source_evidence` contract (additive).
3. **2C — Uncertainty state model:** typed `information_state` per field,
   `explicitly_absent` detection rules, UI surfacing.
4. **2D — Provider telemetry:** persist `provider`/`model`/`extraction_version`
   on the record; fix dead `ai_extraction_status` states; distinguish
   retryable errors. **DONE (Phase 2D report).**
5. ~~**2E — Preview/create consistency:** short-lived analysis token so the
   confirmed creation reuses the previewed extraction.~~ **DONE in Phase
   2D** (`analysis_tokens`). ~~Evidence-anchored SBAR~~ **DONE in Phase 2E**
   (`sbar_evidence` anchors referencing `source_evidence` by
   field_key/item_index; deterministic `sbar_anchor` service; `sbar_sha256`
   drift detection; see `CLINBRIDGE_2027_PHASE_2E_REPORT.md`).

## 11. Risks & required clinical review

- Any new clinical rule (drug-allergy pairs, negation detection, "explicitly
  absent" inference) requires **clinical safety review** before shipping —
  substring matching is not a clinical vocabulary.
- Evidence excerpts must never be presented as verified offsets or clinical
  proof — UI disclaimers must be preserved verbatim.
- Documentation-quality score must remain visibly separate from any risk
  concept; no clinical-risk model may be implied.

## 12. Repository state & recovery point

- Branch `main`; ~30 modified + ~30 untracked files (all prior phases
  uncommitted — the established workflow for this repo).
- **Checkpoint recommendation:** before Phase 2A code changes, create a
  local git checkpoint (e.g. `git add -A && git stash create`/branch or a
  tagged WIP commit *only with explicit user authorization* — per rules, no
  commit was made). Alternative safe checkpoint: `git diff >
  phase-1e-backup.patch` + copy of untracked files. Awaiting user decision.
