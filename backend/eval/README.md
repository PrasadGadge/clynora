# ClinBridge AI Extraction Evaluation Framework (Phase 2A)

Offline-first, reproducible evaluation of the **existing** extraction
pipeline. This is a software measurement framework — it does not replace,
parallel, or tune the production extractor.

> **These metrics measure software pipeline correctness against a synthetic
> dataset. They are NOT clinical accuracy measures and must never be
> reported as such.**

## Architecture

```
raw_text (fictional)
  → app.services.extractor.extract_clinical_fields   (sanitize → provider)
  → app.rules.validator.validate_referral            (deterministic rules)
  → app.services.provenance.generate_source_evidence (heuristic matching)
  → eval.metrics.score_example / aggregate           (this framework)
  → eval/results/<run_id>.json                       (versioned report)
```

The runner reuses the production modules directly. The only production-code
change is an optional `provider` parameter on `extract_clinical_fields`
(dependency injection for offline fixtures; production path unchanged when
omitted).

## Dataset — `clinbridge-eval-v1.0`

- `dataset/<category>.jsonl` — 112 fictional examples, 14 categories × 8.
- `dataset/manifest.json` — version, per-category counts, SHA-256 per file,
  dataset hash, partition rule.
- `dataset/ANNOTATION_GUIDE.md` — annotation semantics.
- `dataset/examples_data.py` + `build_dataset.py` — source data and builder.
- `fixtures/clinbridge-eval-v1.0-fixtures.json` — recorded provider responses
  for offline mode (100 ideal + 12 deterministically perturbed).

All examples are `pending_clinical_review`. Partitions: `development` (~75%)
and `holdout` (~25%, ≥2 per category), assigned deterministically by example
id hash. The holdout must not be used to tune prompts or rules.

Rebuild dataset + fixtures:

```bash
cd backend && python -m eval.dataset.build_dataset
```

## Modes

### Offline (default) — regression only

```bash
cd backend && python -m eval.runner --mode offline
python -m eval.runner --mode offline --partition holdout
python -m eval.runner --mode offline --category medication_allergy
```

- No network, no API key, no OpenRouter calls.
- Uses `FixtureExtractionProvider`: recorded responses keyed by the
  **sanitized** text (exactly what a provider receives), parsed through the
  production `_parse_extraction` path.
- 12 fixtures carry planted errors (omission, wrong value, unsupported
  extra, malformed JSON, schema-invalid) so the metric pipeline provably
  detects them.
- Results are labeled `offline_fixture_regression`. They validate pipeline
  and evaluator correctness — **not** live model performance.

### Live — opt-in only

```bash
cd backend
RUN_OPENROUTER_EVAL=1 OPENROUTER_API_KEY=... python -m eval.runner --mode live
```

- Requires both `RUN_OPENROUTER_EVAL=1` and a real `OPENROUTER_API_KEY`.
- Uses the unmodified production path (sanitization → policy gate →
  OpenRouter provider → schema parse) with attempt/latency instrumentation.
- Synthetic dataset text only; the privacy boundary is enforced.
- Consumes provider credits — never run automatically.

## Metrics

All rates report counts + denominators; division-by-zero yields `null`.
Per-category and macro (unweighted mean) aggregates are always produced.

| Metric | Definition |
|---|---|
| field_precision / field_recall | normalized-match correctness over 19 leaf fields |
| exact_match_accuracy | raw Python equality, all 19 fields |
| normalized_match_accuracy | case/whitespace/trailing-punctuation only |
| omission_rate | expected non-empty predicted empty / expected non-empty |
| unsupported_extraction_rate | predicted value neither matching expected nor grounded in raw text or annotated spans |
| missing_detection | set P/R of validator `missing_fields` vs expected |
| negation_accuracy | guard fields staying empty on negative/negated examples |
| conflict_precision / recall | category-level set comparison |
| evidence_precision | predicted values findable in returned excerpt via production matcher |
| evidence_coverage | predicted non-empty provenance-mapped fields with a source |
| structured_output_valid / extraction_failure_rate | parse+schema success / raised errors |

## Results

`eval/results/<run_id>.json` — unique filename per run (never overwritten).
Contains run id, dataset version + manifest hash, partition, provider mode,
model id (live), prompt SHA-256, git commit + dirty flag, timestamp, totals,
latency, per-category + overall + macro metrics, and per-example records.
No secrets, tokens, or raw provider payloads are ever written.

## Privacy rules

- Evaluation text is fictional only; real patient content is prohibited.
- Provider-bound text is always the sanitized output of
  `sanitize_referral_text`; the OpenRouter boundary guard still applies.
- Known unresolved issue (Phase 2B): provenance excerpts are matched against
  **raw** (unsanitized) text and rendered verbatim — an excerpt can
  re-surface an identifier masked before external AI processing. Documented
  in the Phase 2.0 audit; do not treat evidence display as safe for real
  patient data until the redaction policy lands.

## Limitations

- Offline fixtures measure pipeline/evaluator correctness, not model quality.
- Ground truth is `pending_clinical_review` — not clinician-approved.
- Evidence coverage ~76% in the fixture baseline reflects the heuristic
  provenance matcher's limits (shorthand, paraphrase), not model error.
- Live evaluation has not been run in Phase 2A (opt-in, credits).
