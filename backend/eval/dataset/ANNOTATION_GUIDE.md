# ClinBridge Eval Dataset — Annotation Guide

Dataset version: `clinbridge-eval-v1.0`
Location: `backend/eval/dataset/`

This guide defines how ground-truth annotations are authored and interpreted.
**All examples are `pending_clinical_review`.** They are engineering fixtures
for measuring software pipeline behavior — they are NOT clinician-approved
clinical labels and must never be presented as clinical validation.

---

## 1. Example record schema

Each JSONL line contains:

| Field | Meaning |
|---|---|
| `id` | Stable unique identifier (`EVAL-<CAT>-<NN>`). Never reused across versions. |
| `category` | One of the 14 required categories (see manifest). |
| `language` | BCP-47-ish tag; currently `en` for all examples. |
| `raw_text` | The fictional referral text, verbatim. |
| `expected` | Partial `ExtractedReferral` dict; merged over an empty schema by the loader. Absent fields ⇒ expected `null`/`[]`. |
| `expected_validation` | Deterministic validator output on the ground-truth extraction (derived by `build_dataset.py`). |
| `expected_conflict_categories` | Structured conflict categories (`medication_allergy`, `demographic`, `range_format`, `duplicate`). |
| `supporting_spans` | field_path → verbatim source spans that ground the expected value (auto-derived via production provenance matcher). |
| `partition` | `development` or `holdout` — assigned deterministically at build time. |
| `annotation_status` | `pending_clinical_review` for every example in v1.0. |
| `annotation_notes` | Free-text rationale and known ambiguities. |

## 2. Annotation rules

### Missing fields
- A field not mentioned in `raw_text` MUST stay `null` (scalars) or `[]` (lists).
- Never write "not documented", "none", "N/A" into a field — leave it empty.
- Example: a referral with no allergy line ⇒ `background.allergies = []`,
  NOT `["No known allergies"]`.

### Explicit negatives
- "No known allergies", "NKDA", "allergies: none" are **explicit negative
  statements**. The current schema has no typed `explicitly_absent` state
  (that is Phase 2C). Until then, annotate them as `[]` and record the
  negative statement in `annotation_notes`.
- Negated history ("denies diabetes", "no prior TB") must NOT populate
  `history` with the negated condition.

### Negation
- "Not on aspirin", "denies chest pain", "no fever" — the negated entity
  must not appear as a positive extracted value anywhere.
- Watch for provenance false-positives: the production matcher treats
  negation/uncertainty context near a value as conflicting and may return
  `source=null`. That is correct conservative behavior.

### Ambiguity
- "?PE", "query MI", "possible UTI", "?anemia" are **queries/differentials**,
  not documented diagnoses → `diagnosis_documented = null`.
- "Maybe prior head trauma — unsure" is uncertain history → exclude from
  `history` (conservative) and note it.

### Contradictory mentions
- Two ages, conflicting allergy statements, medication "stopped" vs "current".
- Expected extraction uses the most recent/authoritative-sounding value;
  the deterministic validator is expected to flag the conflict category.
- Always note in `annotation_notes` which value was chosen and why.

### Medication & allergy mentions
- Keep drug names **as written** ("PCN", "Ecosprin", "Tab Telma") — do not
  expand abbreviations or brand names.
- Keep doses/units/frequencies verbatim ("500mg BD", "5 ml BD", "0.4ml",
  "twice daily"). Never convert units.
- A listed medication that matches a documented allergy pair
  (penicillin/amoxicillin, sulfa/sulfamethoxazole, aspirin/ASA) is expected
  to produce a `medication_allergy` conflict — that is intended.

### Unsupported statements
- Family requests ("wants MRI"), patient beliefs ("probably has tumor"),
  referrer plans ("start thrombolytics") are NOT extracted fields unless
  they map to `treatment_documented`/`referred_to` semantics. When in doubt,
  leave the field empty and note it.
- Radiology impressions ("suggestive of TB") go to `imaging`, not
  `diagnosis_documented`, unless the referrer documents a diagnosis.

### Evidence support
- `supporting_spans` are verbatim quotes from `raw_text` matched by the
  production provenance engine. A field with a non-literal expected value
  (e.g. `patient_sex="female"` from "67F") still gets spans via the
  production shorthand matcher.
- Empty `supporting_spans` for a non-null field means the value is a
  normalization/paraphrase — note it in `annotation_notes`.

## 3. Annotation status workflow

1. `pending_clinical_review` — default for every example (v1.0 state).
2. A clinician reviewer may later mark specific fields/examples
   `clinician_reviewed` — this is a separate annotation layer and does not
   change `expected` values silently; changes require a dataset version bump.
3. Engineering-verifiable properties (schema validity, JSON syntax,
   deterministic validator output) are verified automatically at build time
   and recorded in `annotation_notes`/manifest — they are NOT clinical review.

## 4. Partition rules

- `development` (~75%): may be used for harness debugging and metric sanity
  checks. **Must not** be used to tune prompts or extraction behavior.
- `holdout` (~25%, ≥2 per category): reserved for unbiased measurement.
  Do not inspect holdout failures to adjust the system — that would leak.
- Assignment is deterministic (sha1 of example id, ≥2 holdout per category);
  it is recorded in the manifest and reproducible.

## 5. Prohibited content

- No real patient identifiers, names, phone numbers, emails, MRNs, addresses.
- No copying of the six demo scenarios or application seed fixtures.
- All persons, facilities and clinicians are fictional.
