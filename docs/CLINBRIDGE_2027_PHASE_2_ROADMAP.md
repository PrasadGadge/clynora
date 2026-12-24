# ClinBridge 2027 — Phase 2 Roadmap
**Prioritized Work Packages, Dependencies, Risks**

**Date:** 2026-12-17 · Derived from
`CLINBRIDGE_2027_PHASE_2_ARCHITECTURE_AUDIT.md` and
`CLINBRIDGE_2027_AI_EVALUATION_PLAN.md`. · Phase 2.0 is audit-only; nothing
below is started until review.

---

## Guiding constraints (inherited, non-negotiable)

- One extraction architecture — extend, don't fork.
- Deterministic rules validate; the LLM only extracts.
- Missing ≠ negative; blank allergies never become "No known allergies".
- Documentation-quality score ≠ clinical risk score.
- Clinician verification/approval gates every clinical claim.
- Sanitized text only crosses the provider boundary; no raw text/secrets
  in logs.
- No clinical-risk model, no autonomous diagnosis/treatment.
- Offline-first testing; live provider opt-in only.

## Phase 2 work packages (ordered)

### 2A — Evaluation baseline *(foundation; do first)*

- Build `backend/eval/` harness + v1.0 dataset (≥112 fictional examples,
  14 categories) + offline replay fixtures.
- Implement the 12 software metrics; emit versioned JSON results.
- **Deliverable:** first reproducible extraction-quality baseline for the
  current provider/model — the yardstick every later phase is measured
  against.
- **Depends on:** nothing. **Risk:** low. **Clinical review:** annotation
  guide needs clinician sign-off before labels are trusted.

### 2B — Typed evidence & provenance v2 *(explainability)*

- Additive `EvidenceSpan`/`FieldEvidence` schema behind existing
  `source_evidence` contract; offsets into a named, hashed source
  representation; supporting/conflicting span lists; unavailable reasons.
- Keep heuristic matcher as `match_method="normalized"` fallback; add
  exact-offset matching where reliable.
- Resolve the raw-vs-sanitized excerpt question with an explicit display
  redaction policy.
- **Depends on:** 2A (so improvements are measurable). **Risk:** medium —
  schema migration must stay dual-write compatible. **Clinical review:**
  none required for plumbing; excerpt policy review recommended.

### 2C — Uncertainty state model *(safety-relevant)*

- Typed `information_state` per field: documented / explicitly_absent /
  not_documented / ambiguous / conflicting / extracted_unverified /
  clinician_confirmed / clinician_corrected.
- Deterministic `explicitly_absent` detection (negated-absence patterns)
  with conservative thresholds — a missed explicit-absence degrades to
  "not_documented", never the reverse.
- Field-level clinician verification states wired into workspace UI.
- **Depends on:** 2B (evidence states need spans). **Risk:** high —
  clinical-safety semantics; **requires clinical review** of absence/
  negation rules before enablement. Ship behind a flag if needed.

### 2D — Provider telemetry & reliability *(measurement integrity)* — ✅ DONE

Implemented in Phase 2D (`CLINBRIDGE_2027_PHASE_2D_REPORT.md`):
`ExtractionTelemetry` persisted on records, request-time model binding,
classified bounded retries, `extraction_attempts` for pre-creation
failures, and the `analysis_tokens` preview→create consistency mechanism
(the 2E preview-consistency item is therefore already delivered).

- Persist `provider`, `model`, `prompt_version`, `extraction_version`,
  latency, retry count on `ReferralRecord`; populate the currently-dead
  `ai_extraction_status` failure states.
- Split retryable vs. permanent errors; stop retrying schema-validation
  failures; bind model at request time not import time.
- ~~Optional: short-lived server-held analysis token~~ — implemented as
  `analysis_tokens` (owner-bound, expiring, single-use, atomic consume).
- **Depends on:** 2A. **Risk:** low-medium. **Clinical review:** none.

### 2E — Evidence-anchored SBAR & intelligence surfacing — ✅ DONE (SBAR portion)

Implemented in Phase 2E (`CLINBRIDGE_2027_PHASE_2E_REPORT.md`):
`SbarEvidenceSet`/`SbarClaimAnchor` persisted on records, deterministic
`sbar_anchor` service mapping every SBAR claim to Evidence V2
(supported/conflicting/unsupported/unavailable/manual_entry/not_documented),
item-level list provenance, `sbar_sha256` drift detection, SBAR-tab evidence
UI, and eval anchor metrics. Anchors ride the Phase 2D `analysis_tokens`
path — no provider re-call, no browser trust.

Remaining (gated on 2C): surfacing typed uncertainty/`information_state`
in the Intelligence tab — the roadmap's original 2E scope.

- ~~Attach evidence references to SBAR sections~~ — done.
- Surface uncertainty states and conflicts in workspace Intelligence tab —
  **deferred to post-2C** (requires typed information states).
- **Depends on:** 2B (+2D tokens). **Risk:** medium (UI honesty) — mitigated
  by deterministic states and explicit non-verification disclaimers.
  **Clinical review:** wording of uncertainty display (still required for
  the deferred Intelligence-tab portion).

### 2F — Optional: multi-provider evaluation

- Only if 2A shows the current provider is the bottleneck; a second
  provider behind the existing `ClinicalExtractionProvider` interface,
  evaluated on the same dataset. **Do not add for appearance.**

## Dependency graph

```
2A (baseline)
 ├─→ 2B (evidence v2) ──→ 2C (uncertainty) ──→ 2E (SBAR/evidence UI)
 └─→ 2D (telemetry) ──────→ (enables 2F decision)
```

2B and 2D can proceed in parallel after 2A. 2C gates on clinical review.

## Risks register

| Risk | Impact | Mitigation |
|---|---|---|
| Clinical overclaim via new "states" | High | Conservative thresholds; clinician sign-off; disclaimers preserved |
backfill breakage on schema additions | Medium | Additive-only fields; dual-write JSON; migration tests |
| Eval dataset leakage/overfitting to demo scenarios | Medium | Independent fixtures; versioned dataset; holdout split |
| Provider non-determinism makes A/B comparison noisy | Medium | Record n-run variance; compare distributions not single runs |
| Excerpt redaction policy leaks identifiers | Medium | Define policy in 2B before shipping spans |
| Scope creep into Phase-3-style features | Medium | This roadmap is the boundary; anything else needs re-approval |

## Required clinical review checklist (before 2C ships)

- [ ] Negation/absence pattern list reviewed by a clinician.
- [ ] Drug-allergy pair list reviewed (current 4 groups are minimal).
- [ ] "Explicitly absent" never inferred from blank fields — verified by test.
- [ ] SBAR uncertainty wording reviewed.
- [ ] Documentation-quality score remains labeled non-clinical.

## Explicit non-goals for all of Phase 2

OCR, voice, imaging, FHIR/ABDM, real hospital connectivity, clinical risk
models, autonomous triage/treatment, second extraction architecture,
changes to the documentation-quality formula, changes to workflow state
machine semantics.
