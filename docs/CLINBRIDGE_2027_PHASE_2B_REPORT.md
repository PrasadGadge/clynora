# ClinBridge 2027 — Phase 2B Report
## Evidence Intelligence & Provenance V2

**Status:** Implemented and verified (offline). Branch `devin/phase-2b-evidence-v2`.
**Scope:** Privacy-safe source attribution, Evidence V2 schema, provenance
matcher V2, additive persistence, Intelligence-tab UI, regression coverage.
**Not in scope (unchanged):** typed `explicitly_absent` states (Phase 2C),
provider/model persistence (Phase 2D), evidence-anchored SBAR (Phase 2E),
clinical validation rules, documentation-quality formula.

---

## 1. What changed and why

Phase 2A quantified the old provenance weakness: evidence coverage ~76%,
excerpts matched against **raw** text (re-exposing masked identifiers), no
offsets, single-span, all-or-nothing list evidence, and no unavailable
reasons. Phase 2B replaces the display contract with Evidence V2 while
keeping the same deterministic matching engine — no parallel system.

### Privacy defect — resolved

- Evidence is now generated **only** against the sanitized representation
  (`sanitized_referral_v1`) produced by the existing
  `sanitize_referral_text` — the same deterministic pass the provider
  boundary applies. Raw text is never excerpted.
- Every emitted excerpt is re-checked fail-closed
  (`_excerpt_is_safe`): if a second sanitization pass would alter it, the
  span is dropped and the field reports `masked_identifier`/`no_match`.
- `masked_identifier` is reported (never the raw excerpt) when a value's
  only mentions live inside masked regions — detected by comparing the
  candidate against raw vs. sanitized text.
- `sanitization_version` (`privacy-sanitizer-v1`) is recorded on every span.

### Evidence V2 schema (`app/schemas/referral.py`)

- `EvidenceSpan`: `source_id`, `source_hash` (SHA-256 of the exact
  representation), `source_representation`, `start`/`end` char offsets,
  `excerpt`, `match_method` (`exact|normalized|fuzzy|model_citation|none`),
  `sanitization_version`, `redaction_version`, `page` (always `None` — no
  paginated source exists).
- `ItemEvidence`: per-item `value`, `supporting`, `conflicting`,
  `unavailable_reason` — list fields no longer all-or-nothing.
- `FieldEvidence`: `field_path`, `extracted_value`, `supporting[]`,
  `conflicting[]`, `unavailable_reason`, `extraction_method`,
  `provider`/`model`/`extraction_version` (nullable until Phase 2D),
  `validation_state`, `clinician_state` (`unreviewed` default).
- `source_evidence` is now `dict[str, SourceEvidence | FieldEvidence]` —
  Pydantic resolves each shape by disjoint required keys (`field_name` vs
  `field_path`). Legacy dicts deserialize as `SourceEvidence` unchanged.
- New optional `evidence_source_text` on `ReferralRecord`/`ReferralPreview`
  stores the sanitized representation so offsets remain verifiable after
  retrieval. `None` on pre-2B records.

### Provenance matcher V2 (`app/services/provenance.py`)

`generate_evidence_v2(source_text, extracted, …)` — same module, same
span/conflict heuristics, extended:

- **Real offsets:** sentence spans carry char offsets into the source
  representation; `verify_evidence_span()` checks hash + offset slice.
- **Multiple supporting spans** (cap 10) and **multiple conflicting
  spans** are retained separately; conflicts are never promoted to
  supporting and never silently collapsed to `None`.
- **Item-level evidence** for `medications`, `allergies`, `investigations`,
  `imaging`: one unmatched item cannot void the others.
- **Unavailable reasons** (only implemented ones): `no_match`,
  `source_unavailable`, `masked_identifier`, `conflicting_mentions`.
  `ambiguous_match`/`unsupported_mapping` are reserved in the Literal but
  never emitted.
- Legacy `generate_source_evidence` is **retained unchanged** for the
  dataset annotation path and historical compatibility.

### Persistence & migration (2B.3)

- No schema migration required: `source_evidence` and
  `evidence_source_text` live inside the existing `data` JSON column
  (`model_dump_json` dual-write). Additive only.
- `db.py` read path extracts `evidence_source_text` defensively
  (`legacy_d.get(...)`); old rows simply yield `None`.
- Round-trip tests cover V2 records, legacy records, and mixed-shape
  evidence dicts on an isolated SQLite DB.

### API & callers

- `referrals.py` (`_analyze_raw_referral`, `_build_manual_preview`) and
  `demo.py` now emit V2 evidence against sanitized text with
  `extraction_method` ∈ {`provider_llm`, `manual_entry`, `demo_scenario`}.
- `demo_seed_lifecycle.py` reseeds demo referrals with V2 evidence.
- Provider/model are `None` — nothing is fabricated; Phase 2D persists
  real values.

### Intelligence tab (2B.4)

`ReferralWorkspacePage.jsx` renders V2 evidence per selected field:
extraction method, source representation + hash, clinician state,
supporting excerpts (match method, char offsets, verified badge),
conflicting excerpts (rose, "never resolved automatically"), item-level
evidence for lists, explicit unavailable reasons, and a collapsible
**sanitized source with verified highlights**. Offsets are verified
client-side against `evidence_source_text` before the "verified" label is
shown. Legacy `SourceEvidence` records render through the original
heuristic-excerpt panel unchanged (test fixture preserved).
`NewReferralPage` preview lists both shapes.

### Evaluation harness compatibility

- `eval/metrics.py` scores evidence coverage/precision against both V2
  (`supporting[0].excerpt`) and legacy (`.source`) shapes — Phase 2A
  metric semantics unchanged.
- `eval/runner.py` now exercises `generate_evidence_v2` on sanitized text
  (offline `eval_fixture` / live `provider_llm`). Dataset v1.0, manifest,
  partitions, and historical result files are untouched.

## 2. Verification results

| Check | Result |
|---|---|
| New `tests/test_evidence_v2.py` | **19 passed** |
| Full backend suite | **243 passed, 3 skipped, 0 failed** |
| Frontend Jest suite | **37 passed, 8 suites** |
| Frontend production build (`craco build`) | **Compiled successfully** |
| Offline eval re-run (new versioned result, old results preserved) | 112 examples; evidence coverage **0.772**, precision **0.983** (vs 0.758/1.000 legacy — coverage up, precision honestly lower because sanitized excerpts are scored) |
| Live OpenRouter eval | Not run (opt-in; unchanged) |

New offline result: `backend/eval/results/offline-clinbridge-eval-v1.0-20261217T045620Z-7f155cad.json`
(Phase 2A baseline files untouched).

Browser evidence: `docs/evidence/phase-2b/` — real app captures of the
Intelligence tab for three seeded demo referrals (messy shorthand,
medication/allergy, missing information) at 1440×900 and 390×844, plus the
open sanitized-source highlight view. Capture script:
`docs/evidence/phase-2b/capture_phase2b.mjs`. API verification confirmed
live V2 payloads (e.g. `patient.patient_sex` → normalized match
`"67F c/o CP."`, offsets 0–11, `sanitized_referral_v1`, SHA-256 source
hash).

## 3. Privacy regression coverage

`test_evidence_v2.py` covers: synthetic email, phone, labeled clinician
name, masked identifiers, clinical values adjacent to identifiers,
negation/uncertainty context, conflicting spans, item-level isolation,
no-match/masked/source-unavailable reasons, offset+hash verification,
tampered excerpt/hash/offset rejection, fail-closed re-sanitization,
legacy dual-read, and DB round-trips.

## 4. Known limitations

- Matching remains heuristic substring + context-window negation — it is
  **not** clinical NLP and does not prove correctness; UI labels say so.
- `extraction_method` is caller-asserted; real provider/model identity is
  not yet persisted (Phase 2D).
- `validation_state` is always `"not_validated"`; wiring validator
  findings to evidence is future work.
- `page` is always `null` — no paginated document source exists.
- Evidence coverage (~77%) is still bounded by the matcher; Phase 2C/2D
  may improve attribution without changing this contract.
- Dataset annotations remain `pending_clinical_review`; no clinical
  validation is claimed.

## 5. Remaining Phase 2C / 2D work

- **2C:** typed information states (`explicitly_absent`, `uncertain`,
  `conflicting`) — requires the separately reviewed rule set and clinician
  involvement mandated by the roadmap.
- **2D:** persist provider/model/extraction version per referral; populate
  `FieldEvidence.provider/model/extraction_version` and
  `validation_state` from real pipeline metadata.
- **2E:** evidence-anchored SBAR (explicitly deferred).
