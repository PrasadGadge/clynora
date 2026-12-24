# ClinBridge 2027 — Phase 2E Report

**Evidence-Anchored SBAR Handover**

Branch: `devin/phase-2e-evidence-anchored-sbar`
Base: verified Phase 2D working tree (`devin/phase-2d-provider-reliability`)
Checkpoint: `phase-2d-20261217-170704` (pre-existing) — no commits or pushes
were made during this phase.

---

## 1. Executive summary

Phase 2E adds a deterministic evidence-anchoring layer that connects every
factual SBAR handover statement to the existing Evidence V2 provenance
(`source_evidence`), or explicitly labels it unsupported, conflicting,
unavailable, manually entered, or not documented. Anchors are computed
server-side inside the same analysis that produces the SBAR text — never by
the LLM and never trusted from the browser — and travel through the Phase 2D
`analysis_tokens` preview→create mechanism unchanged.

The SBAR generator itself is unchanged: it remains a pure template fill
with no clinical reasoning added. Anchoring only *describes* the provenance
of what the template already produced.

## 2. Original problem addressed

The platform generated SBAR text from structured fields, but the handover
carried no traceable link to the source evidence behind each statement.
Audit §5 already noted: "No SBAR field carries evidence links — the handover
is not evidence-anchored even though `source_evidence` exists on the
record." Clinicians could not distinguish a statement backed by a source
span from one with no supporting evidence, a masked identifier, a conflict,
or manual entry — and missing information rendered as "Not documented" with
no provenance context.

## 3. Architecture before and after

**Before:** `generate_handover(extracted, validation)` → SBAR text.
`generate_evidence_v2` → `source_evidence` dict on the record. No link
between the two.

**After:** the same analysis additionally calls
`build_sbar_evidence(extracted, evidence, sbar_text, extraction_method=…)`
→ `SbarEvidenceSet` persisted on `ReferralRecord.sbar_evidence` and returned
on `ReferralPreview`. Each anchor references an existing
`source_evidence` entry by `field_key`/`item_index` — no excerpts are
duplicated into SBAR records. `sbar_sha256` binds the anchor set to the exact
generated text, so clinician edits are detectable as drift.

## 4. Files changed

| File | Change |
|---|---|
| `backend/app/schemas/referral.py` | `SbarEvidenceSet`, `SbarClaimAnchor`, `SbarEvidenceState` literal; `sbar_evidence` on `ReferralRecord`/`ReferralPreview` |
| `backend/app/services/sbar_anchor.py` | **New** — deterministic anchoring service (~340 lines) |
| `backend/app/api/referrals.py` | Anchors built in `_analyze_raw_referral`, `_build_manual_preview`; round-tripped through token payload; set on both create paths |
| `backend/app/api/demo.py` | Anchors generated for demo run + preview paths (`demo_scenario` method) |
| `backend/demo_seed_lifecycle.py` | Anchors generated for seeded lifecycle referrals |
| `backend/app/db.py` | `_row_to_referral_record` reads `sbar_evidence` from record JSON with fail-safe validation |
| `frontend/src/pages/ReferralWorkspacePage.jsx` | SBAR tab evidence UI (~137 lines): state badges, expandable sanitized excerpts, conflict display, drift notice, honesty note |
| `backend/eval/runner.py` | `sbar_evidence` metrics section in eval reports (per-example anchor states + aggregate) |
| `backend/tests/test_phase_2e_sbar_evidence.py` | **New** — 19 tests |
| `docs/` | This report + audit/roadmap/eval-plan updates |

## 5. Schema changes

```python
SbarEvidenceState = Literal[
    "supported", "conflicting", "unsupported",
    "unavailable", "manual_entry", "not_documented",
]

class SbarClaimAnchor(BaseModel):
    claim_id: str            # e.g. "sbar.background.medications[0]"
    section: str             # situation|background|assessment|recommendation
    field_key: str           # key into record.source_evidence
    item_index: int | None   # set for per-item list anchors
    item_value: str | None   # display value for list items
    statement: str           # the rendered SBAR line fragment
    evidence_state: SbarEvidenceState
    unavailable_reason: str | None   # propagated from FieldEvidence
    extraction_method: str | None
    provider: str | None
    model: str | None
    extraction_version: str | None

class SbarEvidenceSet(BaseModel):
    sbar_sha256: str         # SHA-256 of the generated SBAR text
    anchors: list[SbarClaimAnchor]
```

All additive and optional — historical records have `sbar_evidence=None`
and remain fully readable (verified by test). Corrupt persisted payloads
fail validation and read back as `None` rather than breaking the record.

## 6. SBAR anchoring methodology

`build_sbar_evidence` is a pure, deterministic function — no LLM, no
randomness, no clinical interpretation:

1. The generated SBAR text is hashed (`sbar_sha256`).
2. Each SBAR template line is mapped to its backing field path(s) — the
   same mapping the template uses (situation → reason/urgency/age/sex,
   background → history/medications/allergies, assessment →
   vitals/investigations/imaging/diagnosis, recommendation → referred_to).
3. For each claim, the corresponding `FieldEvidence` (or legacy
   `SourceEvidence`) entry is consulted:
   - `supporting` spans present, no conflicts → **supported**
   - `conflicting` spans present → **conflicting** (never collapsed)
   - value present but no spans → **unsupported**
   - `unavailable_reason` set (e.g. `masked_identifier`) → **unavailable**
   - extraction method `manual_entry` → **manual_entry**
   - field empty/absent → **not_documented** (never a negative assertion)
4. List fields (medications, allergies, investigations, imaging) emit one
   anchor **per item** when `ItemEvidence` detail exists; a partially
   supported list is reported item-by-item — one supported item never
   marks the list supported.
5. Provider/model/extraction-version metadata is copied from the field
   evidence — truthful per Phase 2D/2B, null where no provider ran.

The service never invents evidence IDs, offsets, page numbers, or
verification states.

## 7. Evidence-state handling

| State | Meaning | UI treatment |
|---|---|---|
| `supported` | ≥1 supporting span in sanitized source | Green "Source match" badge; expandable sanitized excerpt(s) |
| `conflicting` | Evidence V2 found conflicting mentions | Amber "Conflicting" badge; both span sets shown; flagged for review |
| `unsupported` | Value present, no source span | Grey "No source match" badge |
| `unavailable` | Evidence masked/unavailable (reason propagated) | Grey badge + reason |
| `manual_entry` | Manually entered field, no source to match | "Manual entry" badge |
| `not_documented` | Field empty — documentation gap | "Not documented" — explicitly not a negative clinical claim |

If `sbar_sha256` no longer matches the persisted `sbar` text (clinician
edited the handover), the UI shows a drift notice: anchors describe the
generated draft, not the edited text. Anchor states are never rewritten
after the fact.

## 8. API changes

- `POST /api/referrals/preview` — response now includes `sbar_evidence`.
- `GET /api/demo/scenarios/{id}/preview`, demo run path — include anchors
  with `extraction_method="demo_scenario"`.
- `POST /api/referrals`, `POST /api/referrals/manual` — persist
  `sbar_evidence` computed server-side.
- Analysis-token payload round-trips the anchor set, so preview→create is
  bit-identical (same `sbar_sha256`, same anchors) with **no** provider
  re-call and no re-derivation drift.
- `NewReferralRequest`/`ManualReferralRequest` do not accept
  `sbar_evidence` — browser-submitted anchors are ignored (tested).

## 9. UI changes

`ReferralWorkspacePage.jsx` SBAR tab: each claim line shows a compact state
badge; expanding reveals the sanitized excerpt(s), character offsets, and
source hash reference (resolved through `source_evidence`, not duplicated).
Conflicting claims show both mention sets. A persistent note reads:

> "Source evidence shows where information appears in the referral. It does
> not independently verify clinical correctness."

No raw referral text is rendered — excerpts come from the sanitized
representation only. No confidence percentages are shown. Legacy records
without anchors show a "no evidence anchors" state rather than implying
anchoring. Existing role-aware edit/approve controls and authorization are
unchanged.

## 10. Security and privacy controls

- Anchors reference evidence by key/index only — no excerpt duplication,
  no raw text, no provider payloads.
- All excerpts remain the sanitized Evidence V2 spans; the fail-closed
  mask re-check in provenance is unchanged.
- Anchors are computed exclusively server-side from trusted persisted
  analysis; `analysis_tokens` owner-binding, 15-min expiry, and atomic
  single-consume are preserved and covered by existing Phase 2D tests.
- Telemetry/logging unchanged — no clinical text added.
- Authorization: no new endpoints; existing role matrices untouched.

## 11. Test commands and actual results

```
backend> .venv/Scripts/python -m pytest tests -x -q
→ 282 passed, 3 skipped   (263 baseline + 19 new Phase 2E tests)

frontend> CI=true npm test
→ 8 suites, 37 tests passed

frontend> npm run build
→ Compiled successfully

backend> .venv/Scripts/python -m eval.runner --mode offline
→ offline-clinbridge-eval-v1.0-20261217T130249Z-ab2037af.json
```

New suite `test_phase_2e_sbar_evidence.py` (19 tests) covers: schema
validation, legacy/corrupt reads, all six anchor states, item-level
provenance, hash drift, preview/create/token round-trip, forgery rejection,
manual and demo truthfulness, and approval-edit semantics.

## 12. Evaluation results

New versioned result file (all prior Phase 2A/2D results preserved). The
report gains an additive `sbar_evidence` section — deterministic anchor
states over 1,962 generated claims across 108 successful fixture examples:

| State | Count |
|---|---|
| supported | 902 |
| not_documented | 826 |
| unavailable | 181 |
| conflicting | 34 |
| unsupported | 19 |

Interpretation: fixture-based software metrics only — anchor-state
distribution, not clinical accuracy. `unavailable` is dominated by the
known V2 matcher heuristic on short numeric values (see limitations).

## 13. Backward-compatibility verification

- `sbar_evidence` optional everywhere; `None` on all pre-2E records.
- `_row_to_referral_record` validates defensively; corrupt JSON → `None`.
- Legacy `SourceEvidence` dicts handled alongside `FieldEvidence`.
- Historical SBAR versions readable; approval/version semantics unchanged
  (verified by test).
- No migrations; all state lives in the existing `referrals.data` JSON.

## 14. Known limitations

- **Numeric-value anchoring:** Evidence V2's `masked_identifier` heuristic
  treats short numerics (e.g. age "62") as potentially masked, so some
  genuinely supported scalar claims report `unavailable`. This is faithful
  reporting of matcher behavior, not fabricated support — but it inflates
  the `unavailable` count. Fixing the matcher is Phase 2B-scope work.
- Anchors describe the *generated* draft; clinician-edited SBAR text is
  detected via hash drift but not re-anchored (deliberate — re-anchoring
  clinician prose would require new claim extraction).
- `unavailable_reason` values reuse Evidence V2's vocabulary
  (`masked_identifier`, `no_match`, …) — no new reason taxonomy added.
- Anchors cover template-generated claim lines; the validation footer
  (score/missing/conflict counts) is not a clinical claim and is not
  anchored.

## 15. Deferred items

- Phase 2C typed clinical information states — still gated on clinician
  review.
- Re-anchoring after clinician SBAR edits.
- Evidence anchoring for the Intelligence tab beyond existing V2 display.
- Live-provider evaluation remains opt-in and unexercised.

## 16. Git status

- Branch: `devin/phase-2e-evidence-anchored-sbar`
- All Phase 2E changes uncommitted in the working tree (per instructions).
- Recovery checkpoint: `phase-2d-20261217-170704` tag predates this phase;
  the Phase 2D working tree itself is the recoverable base.
