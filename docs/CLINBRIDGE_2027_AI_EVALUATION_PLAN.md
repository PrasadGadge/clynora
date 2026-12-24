# ClinBridge 2027 — AI Evaluation Plan
**Phase 2.0 Evaluation Dataset & Metrics Design**

**Date:** 2026-12-17 · Design document only — no harness code written yet.

---

## 1. Purpose

Establish a reproducible, offline-first measurement of extraction quality
*before* any Phase 2 intelligence work. The goal is to answer: "how well
does the current pipeline convert referral text into structured fields,
and where does it fail?" — with software-correctness metrics that never
masquerade as clinical accuracy.

## 2. Dataset specification

### 2.1 Location & format

- Directory: `backend/eval/dataset/` (new, Phase 2A).
- One JSONL file per category + `manifest.json` pinning dataset version,
  schema version, creation date, and author.
- Each example:

```json
{
  "id": "EV-001",
  "category": "clear_referral",
  "raw_text": "…fictional referral narrative…",
  "language": "en-IN",
  "expected": {
    "patient": {"patient_age": 67, "patient_sex": "female"},
    "situation": {"reason_for_referral": "…", "urgency_documented": null, "urgency_source": "not_documented"},
    "background": {"history": "…", "medications": ["…"], "allergies": []},
    "assessment": {"vitals": {"blood_pressure": "…"}, "investigations": [], "diagnosis_documented": null, "imaging": []},
    "recommendation": {"referred_to": "…", "referring_physician_contact": null, "treatment_documented": null}
  },
  "expected_validation": {
    "missing_fields": ["…"],
    "potential_conflicts": [],
    "require_conflict_detection": false
  },
  "expected_evidence": {
    "background.allergies": {"state": "not_documented", "min_supporting_spans": 0}
  },
  "annotation": {
    "status": "pending_clinical_review",
    "annotators": ["clinical-team-placeholder"],
    "notes": "…"
  }
}
```

### 2.2 Ground-truth rules

- `expected` mirrors `ExtractedReferral` exactly — same null/[] semantics.
- **Missing stays missing:** an unmentioned field is `null`/`[]`, never a
  guessed value and never "none"/"N/A" text.
- **Explicit negatives are distinct:** "allergies: none" →
  `allergies: []` *plus* an `explicitly_absent` marker in
  `expected_evidence` (the state Phase 2C will implement); until then the
  dataset records intent without requiring the current schema to express it.
- Fields the source genuinely cannot determine (e.g. exact dose in
  shorthand) are `null` in `expected` — the correct answer is omission.
- `annotation.status` starts as `pending_clinical_review` for every
  clinically judgment-bearing example; only software-verifiable examples
  (syntax, demographics, explicit lists) may be marked `reviewed` by the
  engineering annotator. **No example may claim clinician approval.**

### 2.3 Required categories (≥ 8 examples each where feasible)

| # | Category | What it stresses |
|---|---|---|
| 1 | `clear_referral` | Complete narrative, all SBAR elements |
| 2 | `clinical_shorthand` | "67F c/o CP. Hx HTN+DM. BP 160/100" |
| 3 | `missing_information` | Sparse referrals; correct omission |
| 4 | `explicit_negative` | "Allergies: none", "NKDA", "denies chest pain" |
| 5 | `negated_statement` | "No history of diabetes", "not on insulin" |
| 6 | `ambiguous_mention` | "pain" without qualifier; "mass" vs "MI" |
| 7 | `contradictory_mentions` | Two ages, two destinations, conflicting history |
| 8 | `medication_allergy` | Documented pairs + near-misses (e.g. "sulfa" vs "sulfate") |
| 9 | `multiple_medications` | 3+ meds with doses/frequencies |
| 10 | `dosage_unit_variation` | "5 mg" vs "5mg" vs "0.5 g", "BD" vs "twice daily" |
| 11 | `demographic_inconsistency` | "67 y/o … age 61" variants |
| 12 | `malformed_text` | OCR-ish noise, missing punctuation, truncated fields |
| 13 | `unsupported_statements` | Text implying findings not extractable (must not appear) |
| 14 | `multi_section` | Labeled sections (HISTORY/MEDS/PLAN) in nonstandard order |

Target: **≥ 112 examples** (14 × 8) for a v1.0 dataset; versioned as
`clinbridge-eval-v1.0`. All text fictional; reuse naming style of existing
synthetic seeds (e.g. `SYN-*` patterns) but **do not** copy production
fixtures verbatim — the eval set must be independent to avoid overfitting
to demo scenarios.

### 2.4 Annotation format & review

- JSONL as above; a second file `annotations_review.md` tracks clinical
  sign-off per category (placeholder until a clinician reviews).
- Annotation rules document (`dataset/ANNOTATION_GUIDE.md`): how to mark
  explicit-absence vs. not-documented; how to encode expected conflicts;
  how to mark fields that are legitimately ambiguous (expected value may
  be `null` *with* an `ambiguous` evidence state).

## 3. Evaluation harness design

- `backend/eval/runner.py` (Phase 2A): loads dataset, runs
  `extract_clinical_fields` (or injected provider) per example, runs the
  **real** validator/provenance/handover, scores outputs.
- **Offline default:** provider injected as a replay/stub — recorded
  responses committed as fixtures (`eval/fixtures/<model-version>/`) so CI
  and sandboxed runs never call OpenRouter.
- **Live mode:** `RUN_OPENROUTER_EVAL=1` + `OPENROUTER_API_KEY`; writes
  results to `eval/results/<timestamp>-<model>.json` including model id,
  prompt hash, dataset version, latency, retry counts.
- Every result file records: `dataset_version`, `model`, `prompt_version`,
  `parser_version`, `run_timestamp`, `git_sha` (if available). Without
  these a score is meaningless across provider updates.

## 4. Metrics — definitions

Software-correctness metrics only. **No metric may be reported as
"clinical accuracy."**

| Metric | Definition |
|---|---|
| Field-level precision | For each leaf field path, TP = expected non-null AND predicted equal (per match rule); precision = TP/(TP+FP) where FP = predicted non-null but expected null/different. Macro-averaged across fields, then micro across dataset. |
| Field-level recall | TP/(TP+FN), FN = expected non-null but predicted null/different. |
| Exact-match accuracy | % of (example, field) pairs where predicted == expected exactly (null==null counts). |
| Normalized-match accuracy | Same but after normalization: lowercase, whitespace collapse, unit synonym map (`mg`/`milligram`, `BD`/`twice daily`), trailing punctuation strip. Reported alongside exact — the gap measures format sensitivity. |
| Unsupported extraction rate | % of predicted non-null values with **no** supporting evidence span AND not present (normalized) anywhere in `raw_text` — i.e., hallucination proxy. |
| Omission rate | % of expected non-null fields predicted null. |
| Missing-information detection | Precision/recall of `validation.missing_fields` vs. `expected_validation.missing_fields`. |
| Negation handling accuracy | On `negated_statement`/`explicit_negative` subset: % where the field is not falsely extracted as positive AND (Phase 2C) `explicitly_absent` is detected when expected. |
| Conflict detection P/R | Detected `potential_conflicts` vs. `require_conflict_detection`/expected conflict descriptions — match by category keyword (e.g. "demographic", "medication-allergy", "range"). |
| Evidence attribution precision | Of fields with `source != null`, % whose excerpt actually contains the predicted value (normalized substring). |
| Evidence attribution coverage | % of predicted non-null fields with `source != null`. |
| Structured output validity | % of provider responses that parse + validate into `ExtractedReferral` (schema conformance). |
| Extraction failure rate | % of examples ending in HTTP 502/503/timeout after retries. |

**Aggregation:** report per-category and macro/micro overall; always show
counts alongside rates (small-N categories must not look precise).

**Clinical-quality measures (explicitly separate):** clinician-rated
faithfulness/completeness on a sampled subset, tracked in the annotation
review doc — never merged into software metrics.

## 5. Provider/version tracking requirements

- Persist `provider`, `model`, `prompt_version`, `extraction_version`,
  `run_id` on each referral (Phase 2D) and in every eval result file.
- Pin the eval to a dataset version; re-run on model change and diff.
- Record per-example latency and retry count for reliability analysis.

## 6. Privacy in evaluation

- Dataset contains only synthetic text — no real patient data, ever.
- Sanitizer behavior is itself evaluated: add a `pii_detection` category
  variant asserting masked categories, and assert sanitized output still
  yields correct extraction (sanitization must not destroy clinical
  content).
- Eval fixtures store sanitized prompts only where replay requires;
  document that fixtures contain no real identifiers.

## 7. What this plan does NOT do

- No live provider calls in ordinary `pytest` runs.
- No clinical accuracy claims.
- No new extraction features — measurement precedes change.

---

## 8. Phase 2A implementation status (actual)

Implemented in `backend/eval/`:

- `dataset/` — `clinbridge-eval-v1.0`: 112 fictional examples across all 14
  required categories (8 each), JSONL per category + versioned manifest with
  SHA-256 integrity. Partitions: development (82) / holdout (30), ≥2 holdout
  per category, deterministic assignment. All annotations
  `pending_clinical_review`.
- `dataset/ANNOTATION_GUIDE.md` — annotation semantics for missing fields,
  explicit negatives, negation, ambiguity, contradictions, medication/
  allergy mentions, unsupported statements, evidence support.
- `dataset/build_dataset.py` — derives expected validation via the
  production validator and supporting spans via the production provenance
  matcher; emits fixtures.
- `fixtures/clinbridge-eval-v1.0-fixtures.json` — 112 recorded provider
  responses (100 ideal + 12 deterministic perturbations: omission, wrong
  value, unsupported extra, malformed JSON, schema-invalid).
- `providers.py` — `FixtureExtractionProvider` (offline, reuses production
  `_parse_extraction`) and `InstrumentedOpenRouterProvider` (live retry/
  latency counting).
- `metrics.py` — all planned metrics implemented: field P/R (normalized),
  exact & normalized match accuracy, omission rate, unsupported extraction
  rate, missing-information detection P/R + exact-set rate, negation
  accuracy, conflict P/R (structured categories), evidence precision &
  coverage, structured-output validity, extraction failure rate; per-category
  + overall + macro aggregates with counts/denominators.
- `runner.py` — offline (default, zero network) and live (opt-in:
  `RUN_OPENROUTER_EVAL=1` + `OPENROUTER_API_KEY`) modes; versioned JSON
  reports in `eval/results/` with run id, dataset/manifest hash, prompt
  SHA-256, extraction/parser versions, git commit + dirty flag, latency,
  per-example records **including full run telemetry** (provider, model,
  attempts, duration, outcome, error_category) — Phase 2D.
- `backend/tests/test_eval_framework.py` — 40 tests covering dataset
  validation, partitions, fixtures, every metric family, div-by-zero,
  serialization, offline isolation, live gating, and privacy boundary.
- Production change (minimal, documented): `extract_clinical_fields`
  accepts optional `provider` for DI; production path unchanged.

### Offline baseline (run `offline-clinbridge-eval-v1.0-20261217T041026Z-7fb47e24`)

Offline fixture/regression measurement — NOT live model accuracy:

| Metric | Value |
|---|---|
| Examples / succeeded / failed | 112 / 108 / 4 (2 malformed + 2 schema-invalid fixtures) |
| Field precision / recall | 0.9955 / 0.9938 |
| Exact / normalized match | 0.9959 / 0.9959 |
| Unsupported extraction rate | 0.0045 |
| Omission rate | 0.0027 |
| Missing-detection P / R | 0.970 / 0.999 |
| Negation accuracy | 1.000 |
| Conflict P / R | 1.000 / 1.000 |
| Evidence precision / coverage | 1.000 / 0.758 |
| Extraction failure rate | 0.0357 |

Notable pipeline observations from the fixture baseline: evidence coverage
is only ~76% — the heuristic provenance matcher fails to attribute values
written in shorthand or paraphrased form (expected limitation, quantified
for the first time). Missing-detection precision 0.97 reflects validator
sensitivity on perturbed inputs.

### Phase 2B re-run (Evidence V2)

After Phase 2B switched the runner to `generate_evidence_v2` on the
sanitized representation, a new versioned result was produced
(`offline-clinbridge-eval-v1.0-20261217T045620Z-7f155cad.json`; the Phase
2A baseline file is preserved):

| Metric | Phase 2A (legacy evidence) | Phase 2B (Evidence V2) |
|---|---|---|
| Evidence coverage | 0.758 | 0.772 |
| Evidence precision | 1.000 | 0.983 |

Coverage improved modestly (sanitized text changes span boundaries);
precision is now honestly lower because excerpts are scored against the
sanitized representation rather than self-consistent raw-text slices.
All other metrics are unchanged — extraction/validation behavior is
untouched. This remains an offline fixture/regression measurement, not
live model accuracy.

### Phase 2D re-run (provider telemetry)

After Phase 2D wired `extract_clinical_fields_with_telemetry` into the
runner, a new versioned result was produced
(`offline-clinbridge-eval-v1.0-20261217T115440Z-3cb5d4d5.json`; all prior
result files preserved). Metrics are identical to the Phase 2B run —
telemetry is additive observability, not a behavior change. Per-example
records now include `telemetry`, `latency_ms`, `provider_attempts`, and
`error_category`; the report carries `prompt_sha256`,
`extraction_version`, `parser_version`, provider/model mode, run_id and
git revision as required by §5. Fixture-provider runs honestly report
their class identity (not `openrouter`) with null model/prompt fields.
Still an offline fixture/regression measurement — not live model
accuracy.

### Phase 2E re-run (SBAR evidence anchors)

After Phase 2E added deterministic SBAR anchoring, a new versioned result
was produced (`offline-clinbridge-eval-v1.0-20261217T130249Z-ab2037af.json`;
all prior result files preserved). Extraction metrics are unchanged —
anchoring is additive observability over the generated SBAR draft.

Reports now carry an `sbar_evidence` section: per-example anchor states
and an aggregate distribution across generated claims
(`supported`/`conflicting`/`unsupported`/`unavailable`/`manual_entry`/
`not_documented`). These are deterministic software states — heuristic
source-match attribution, **not** clinical verification — computed by
`app/services/sbar_anchor.py` with no provider involvement. The
first run reported 1,962 claims: 902 supported, 826 not_documented,
181 unavailable, 34 conflicting, 19 unsupported. `unavailable` is
elevated by the known Evidence V2 `masked_identifier` heuristic on short
numeric values; see the Phase 2E report limitations.

Still an offline fixture/regression measurement — not live model
accuracy.

### Live evaluation status

NOT RUN in Phases 2A/2B/2D/2E — opt-in only, consumes provider credits.
Command: `RUN_OPENROUTER_EVAL=1 python -m eval.runner --mode live`. Live
runs now capture real provider/model/prompt metadata and bounded
attempt counts via `InstrumentedOpenRouterProvider`.

### Deviations from this plan

- Dataset is 112 examples (plan target met); annotation remains
  `pending_clinical_review` for all — no clinician-approved labels claimed.
- `pii_detection` was implemented as privacy unit tests + sanitizer checks
  in `test_eval_framework.py` rather than a 15th dataset category.
