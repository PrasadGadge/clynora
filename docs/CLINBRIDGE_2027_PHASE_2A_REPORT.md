# ClinBridge 2027 — Phase 2A Report
## Advanced AI Extraction Evaluation Framework

**Status: COMPLETE** — offline-first evaluation framework implemented,
baselined, and fully tested. No live provider evaluation was run (opt-in).

---

## 1. Executive summary

Phase 2A delivers a reproducible, versioned, privacy-conscious evaluation
framework around the **existing** extraction pipeline — no parallel
architecture, no model changes, no prompt tuning. It answers the ten Phase
2A questions with machine-readable, per-category metrics and establishes
the first quantitative baseline: even under ideal simulated extraction,
the heuristic provenance layer only achieves ~76% evidence coverage, and
the deterministic validator shows measurable (small) disagreement on
perturbed inputs. Live model performance remains unmeasured by design.

## 2. Repository state & recovery checkpoint

- Branch: `devin/phase-2a-ai-evaluation` (created from `main` working tree).
- Pre-existing state: ~30 modified + ~30 untracked files from Phases 0–1E,
  all preserved untouched.
- **Checkpoint:** `C:\Users\dell\clinbridge-backups\phase-2a-20261217-092701\`
  containing `git-diff-head.patch` (8,446 lines), `git-status.txt`,
  `untracked-files.txt`, `manifest-sha256.txt` (111 hashes), and a full copy
  of all 111 untracked files under `untracked/`. Verified readable.
- No commits, no pushes.

## 3. What was built

| Component | Path | Purpose |
|---|---|---|
| Dataset source | `backend/eval/dataset/examples_data.py` | 112 authored fictional examples |
| Builder | `backend/eval/dataset/build_dataset.py` | Validation, expected-validation derivation, span derivation, partitioning, JSONL+manifest+fixture emission |
| Loader | `backend/eval/dataset/dataset.py` | Manifest verification (SHA-256), record validation, partition/category filters |
| Annotation guide | `backend/eval/dataset/ANNOTATION_GUIDE.md` | Annotation semantics (required deliverable) |
| Dataset artifacts | `backend/eval/dataset/*.jsonl`, `manifest.json` | `clinbridge-eval-v1.0` |
| Fixture provider | `backend/eval/providers.py` | Offline recorded responses via production parser; live attempt instrumentation |
| Fixtures | `backend/eval/fixtures/clinbridge-eval-v1.0-fixtures.json` | 112 responses (100 ideal + 12 planted errors) |
| Metrics | `backend/eval/metrics.py` | All 13 required metric families + aggregation |
| Runner | `backend/eval/runner.py` | Offline/live modes, versioned JSON reports |
| Eval docs | `backend/eval/README.md` | Architecture, commands, metric definitions, privacy rules |
| Tests | `backend/tests/test_eval_framework.py` | 40 tests |

### Minimal production change (documented per scope rules)

`backend/app/services/extractor.py`: `extract_clinical_fields` gained an
optional `provider` parameter. When omitted, behavior is **identical** to
before (ENABLE_EXTERNAL_LLM gate → `get_extraction_provider()` → sanitized
text → provider). The parameter exists solely so the eval harness can
inject the fixture provider; injected providers receive sanitized text
through the same boundary. No other production file was modified.

## 4. Dataset

- **112 unique examples**, 14 categories × 8, all fictional.
- Independent of the six demo scenarios and seed fixtures (fresh texts).
- Annotation status: **100% `pending_clinical_review`** — no clinician-
  approved labels claimed. Engineering-verifiable structure (schema,
  syntax, deterministic validator output) is auto-verified at build time.
- Partitions: development 82 / holdout 30; every category has ≥2 holdout;
  deterministic sha1-based assignment recorded in the manifest.
- Integrity: manifest carries per-file SHA-256; loader refuses tampered
  datasets (`verify_manifest`).

## 5. Offline baseline results

Run: `offline-clinbridge-eval-v1.0-20261217T041026Z-7fb47e24`
(dataset `clinbridge-eval-v1.0`, manifest `1cc41fd8…`, prompt `3eff37f4…`,
git `c4e6c78`, working tree dirty). **Offline fixture/regression
measurement — NOT live model extraction accuracy.**

| Metric | Overall | Macro (per-category mean) |
|---|---|---|
| Examples / succeeded / failed | 112 / 108 / 4 | — |
| Field precision | 0.9955 | 0.995 |
| Field recall | 0.9938 | 0.994 |
| Exact-match accuracy | 0.9959 | 0.996 |
| Normalized-match accuracy | 0.9959 | 0.996 |
| Omission rate | 0.0027 | 0.003 |
| Unsupported extraction rate | 0.0045 | 0.005 |
| Missing-detection P / R | 0.970 / 0.999 | — |
| Negation accuracy | 1.000 | 1.000 |
| Conflict P / R | 1.000 / 1.000 | 1.000 / 1.000 |
| Evidence precision / coverage | 1.000 / **0.758** | 1.000 / 0.756 |
| Extraction failure rate | 0.0357 | 0.036 |

The 4 failures are the planted `malformed_json` (2) and `schema_invalid`
(2) fixtures — proof the harness detects provider-side failures. The
non-100% field metrics come from the 10 planted perturbations
(omissions, wrong values, unsupported extras) — proof the metrics detect
them.

### Key pipeline observations (fixture baseline)

1. **Evidence coverage ~76%** — the heuristic provenance matcher fails to
   attribute shorthand ("67F", "c/o") and paraphrased values. Quantified
   for the first time; motivates Phase 2B evidence work.
2. **Missing-detection precision 0.97** — small validator sensitivity on
   perturbed inputs; worth reviewing which field drove the FP.
3. **Conflict detection perfect on fixtures** — but only because fixture
   outputs mirror ground truth; live-model conflict fidelity is unknown.
4. Per-category evidence coverage ranges 0.65–0.88 — shorthand and
   multi-section categories are weakest.

## 6. Live evaluation status

**Not run.** Requires `RUN_OPENROUTER_EVAL=1` + `OPENROUTER_API_KEY`;
consumes provider credits; synthetic text only. Command documented in
`backend/eval/README.md`. No live accuracy claims are made anywhere.

## 7. Test results

- `tests/test_eval_framework.py`: **40 passed** — dataset load/validation,
  duplicate detection, version check, partition reproducibility/filtering,
  fixture provider (ideal/malformed/schema-invalid/missing), every metric
  family incl. div-by-zero, negation, conflict mapping, evidence scoring,
  aggregation, result serialization, offline reproducibility, live gating
  (disabled by default, requires opt-in + key), no-env offline run,
  sanitizer masking, provider-receives-only-sanitized-text, no-PII-in-
  expected-output.
- **Full backend suite: 224 passed, 3 skipped, 0 failed** (was 184+3;
  +40 new). Skips remain the opt-in OpenRouter integration tests.
- Frontend: no files modified; Phase 1E build result stands.

## 8. Privacy findings

- Verified: providers receive only `sanitize_referral_text` output;
  fixture provider keyed on sanitized text; sanitizer masks synthetic
  email/phone/MRN/name/address while preserving clinical content
  ("Metformin 500mg", "120/80" survive).
- **Unresolved (carried to Phase 2B):** provenance excerpts match against
  RAW text and render verbatim — an excerpt can re-surface identifiers the
  sanitizer masked pre-transmission. Display-layer issue only; documented,
  not fixed (schema work is Phase 2B scope).
- Sanitizer limitation observed: patient-name masking requires the name
  at end-of-line/comma boundary (conservative by design); mid-sentence
  "Patient Name: X." is not masked. Documented, not changed.

## 9. Files created / modified

**Created:** `backend/eval/` package (10 files), `backend/eval/dataset/`
(14 JSONL + manifest + ANNOTATION_GUIDE + examples_data + build_dataset),
`backend/eval/fixtures/`, `backend/eval/results/` (2 baseline reports),
`backend/tests/test_eval_framework.py`, this report,
`docs/CLINBRIDGE_2027_PHASE_2A_REPORT.md`; appended §8 to
`docs/CLINBRIDGE_2027_AI_EVALUATION_PLAN.md`.

**Modified:** `backend/app/services/extractor.py` (optional provider DI
only), `docs/CLINBRIDGE_2027_AI_EVALUATION_PLAN.md` (status section).

**Not modified:** database schema, API schemas, workflow, validator,
provenance, SBAR, frontend, seeds, demo contracts.

## 10. Limitations & outstanding items

- Ground truth is `pending_clinical_review` — metrics measure agreement
  with engineering annotations, not clinical truth.
- Offline metrics characterize the harness + deterministic components;
  live model precision/recall is unmeasured until an opt-in live run.
- `evidence_precision` uses the production matcher itself — it measures
  self-consistency, not independent evidence correctness.
- Retry count is instrumented for live mode only (offline fixtures don't
  retry); provider-internal retry visibility in production remains a
  Phase 2D item.
- Holdout has not been "used" — first unbiased live measurement should
  run against it.

## 11. Proposed Phase 2B work

1. Clinician review pass on a sample of `pending_clinical_review`
   annotations (prioritize medication_allergy, contradictory_mentions,
   unsupported_statements).
2. First opt-in live evaluation run; diff live vs fixture metrics; record
   model/prompt versions.
3. Evidence redaction policy for provenance excerpts (the Phase 2.0
   privacy finding).
4. Evidence schema v2 design (spans/offsets/conflicts) per Phase 2.0 audit.
