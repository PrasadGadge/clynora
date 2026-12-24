# ClinBridge 2027 — Phase 2C Clinician Review Package

**Typed Clinical Information States, Uncertainty Handling & Clinician Confirmation**

Status: **REVIEW PACKAGE — NOT APPROVED. No clinical semantics implemented.**
Prepared: 2026-12-17, on branch `devin/phase-2e-evidence-anchored-sbar`
Baseline verified: Phase 2E working tree (backend 282 passed / 3 skipped;
frontend 37 passed; build OK; checkpoint `phase-2e-pre-2c-20261217-1840`).

This document is a proposal for clinical review. Nothing in it has been
approved by a clinician. All examples use fictitious data only.

---

## 1. Purpose and scope

Phase 2C proposes a typed representation of *what is known about each
clinical information item* — distinct from *whether source evidence was
found for it*. Today the system has:

- **Evidence states** (Phase 2B/2E): `supported`, `conflicting`,
  `unsupported`, `unavailable`, `manual_entry`, `not_documented` — these
  describe provenance quality, not clinical meaning.
- **Missing-value handling**: `null` / `[]` / `""` all collapse into one
  "missing" bucket in the validator and one "Not documented" string in SBAR.

The gap: the system cannot distinguish *"allergy information is not
documented"* from *"the patient has no known allergies"*, cannot represent
clinician confirmation of a specific value, and treats negated/hedged/
conflicting source language identically to plain absence.

Scope of this review: the semantic contract only. Engineering mechanics
(schema shape, API shape, UI placement, audit-table reuse) are proposed in
§9/§13 but every clinical rule — what counts as "explicitly absent", what
counts as "ambiguous", who may confirm what — is marked **PROPOSED** or
**UNRESOLVED** pending clinician decision.

## 2. Existing system behavior (verified against code)

### 2.1 How information flows

```
raw_text → sanitize_referral_text → sanitized_referral_v1
        → extract_clinical_fields_with_telemetry (LLM, optional)
        → validate_referral (deterministic)
        → generate_evidence_v2 (span matching vs sanitized text)
        → generate_handover (SBAR template)
        → build_sbar_evidence (Phase 2E anchors)
        → persist ReferralRecord (referrals.data JSON + normalized cols)
```

Manual intake and demo scenarios bypass the LLM but share validation,
evidence, SBAR and anchoring.

### 2.2 Field-by-field mapping of "missing" today

Every clinical field in `ExtractedReferral` uses `None` (scalar) or `[]`
(list). These are **indistinguishable** at every downstream layer:

| Field | Type | Blank representation | Validator treatment | SBAR rendering | Evidence V2 treatment |
|---|---|---|---|---|---|
| `patient.patient_age` | `int?` | `None` | missing-critical | "Not documented" | `FieldEvidence` early-return: no spans, **no `unavailable_reason`** |
| `patient.patient_sex` | `str?` | `None`/`""` | missing-critical | "Not documented" | same |
| `situation.reason_for_referral` | `str?` | `None`/`""` | missing-critical | "Not documented" | same |
| `situation.urgency_documented` | `str?` | `None` | not validated | "Not documented (source: not_documented)" | `urgency_source` is the only quasi-typed state in the system |
| `background.history` | `str?` | `None`/`""` | missing-optional | "Not documented" | same blank early-return |
| `background.medications[]` | `list[str]` | `[]` | missing-optional | "Not documented" | blank early-return; **per-item evidence only when list non-empty** |
| `background.allergies[]` | `list[str]` | `[]` | missing-optional | "Not documented" | same |
| `assessment.vitals.*` (4) | `str?` each | `None` | all-blank → missing-optional "vitals" | per-vital "Not documented" | 4 separate field_paths |
| `assessment.investigations[]` | `list[str]` | `[]` | missing-optional | "Not documented" | same as lists above |
| `assessment.diagnosis_documented` | `str?` | `None` | optional, never scored | "Not documented" | same |
| `assessment.imaging[]` | `list[str]` | `[]` | optional, never scored | "Not documented" | same |
| `recommendation.referred_to` | `str?` | `None`/`""` | missing-critical | "Not documented" | same blank early-return |
| `recommendation.referring_physician_contact` | `str?` | `None`/`""` | missing-critical | "Not documented" | same |
| `recommendation.treatment_documented` | `str?` | `None` | optional, never scored | "Not documented" | same |

### 2.3 Critical observations

1. **Blank fields get evidence records with no reason.** In
   `provenance.generate_evidence_v2`, `is_blank(value)` returns a
   `FieldEvidence` with empty `supporting`/`conflicting` and
   `unavailable_reason=None`. Downstream cannot tell "source was searched
   and nothing found" from "source explicitly stated absence" — because
   absence is never searched for.
2. **`urgency_source` is the only typed state** (`"document" |
   "not_documented"`), set by extraction, rendered verbatim in SBAR.
3. **`FieldEvidence.clinician_state`** (`unreviewed|confirmed|rejected|
   edited`) exists in the schema but is **never written** — always
   `"unreviewed"`. No confirmation endpoint, no audit event, no UI control.
   It is dead schema.
4. **`FieldEvidence.validation_state`** similarly stuck at
   `"not_validated"`.
5. **SBAR renders one uniform "Not documented"** for every blank — honest
   but semantically flat: a field absent from the note and a field the
   clinician may have intended as "none" look identical.
6. **Extraction prompt already forbids** writing "not documented"/"none"/
   "N/A" into field values and forbids converting missing allergy
   information into "No known allergies" (rules 5–6 of `SYSTEM_PROMPT`).
   Good — the boundary exists; what's missing is a *typed* representation
   of why a field is blank.
7. **`referral_events`** is an immutable append-only audit table already
   used for every workflow transition — a natural home for confirmation
   events (actor, role, timestamp, metadata).
8. **Phase 2E anchors** already distinguish `not_documented` (blank field)
   from `unsupported`/`unavailable` — but only at the *evidence* layer;
   they say nothing about whether absence was *documented* vs *unstated*.
9. **No negation/absence detection exists anywhere.** The provenance
   matcher treats every span containing a candidate value uniformly;
   `_has_conflicting_context` looks for negation cues only to classify
   *conflicts*, not to identify explicit absence statements.

## 3. Proposed state definitions (ALL PROPOSED — require approval)

These extend, not replace, the evidence layer. Working names; final
terminology is a clinician decision (§12, Q1).

| Proposed state | Working label | Meaning (proposal) |
|---|---|---|
| `not_documented` | "Not documented" | No information present in supplied documentation; cannot be established from available source. **Never** a negative assertion. |
| `explicitly_absent` | "Documented as absent" | Source contains an explicit statement of absence for this item (e.g. "NKDA", "no known drug allergies", "denies chest pain"). Requires clinician-approved detection rules. |
| `ambiguous` | "Unclear / needs clarification" | Source information does not support one clear interpretation — hedged wording, unresolved conflict, insufficient context. Criteria TBD by clinician. |
| `clinician_confirmed` | "Confirmed by clinician" | An authorized clinician explicitly confirmed this field+value via audited action. Not an AI inference; not implied by SBAR approval. |
| `unavailable_source` | "Source unavailable" | The source representation needed to establish the state is unavailable/masked (maps to existing `unavailable_reason` values — see §5). |

Deliberately **not** proposed as states:

- `is_negative` boolean — rejected: conflates "no allergies documented"
  with "allergies: none".
- Auto-derived `confirmed` — confirmation must be an explicit user action.
- Reusing Evidence V2 states as information states — they answer different
  questions (see §5).

## 4. Differences between the states (proposal)

| | not_documented | explicitly_absent | ambiguous | clinician_confirmed | unavailable_source |
|---|---|---|---|---|---|
| Source mentions item? | No | Yes — as absence | Yes — unclear/conflicting | N/A (review state) | Can't tell |
| Negative assertion? | Never | Yes — *documented* negative | No | No | No |
| Set by | Default for blank | Approved detector only | Approved rules / clinician | Audited user action | Evidence layer |
| Example wording | "Allergy information is not documented in the supplied referral." | "Referral states: no known drug allergies." | "Source mentions allergies but context is unclear — clinician review needed." | "Dr X confirmed: Metformin 500mg BD (reviewed 2026-12-17)." | "Source excerpt unavailable (masked identifier)." |

The critical invariant (already in the schema docstring, restated for
clinician sign-off): **absence of a mention is not evidence of absence.**

## 5. Information state vs. evidence availability

These are orthogonal axes and must not be collapsed:

- **Information state** (proposed, Phase 2C): what the documentation
  *says* about the item — nothing / explicitly absent / unclear /
  confirmed.
- **Evidence state** (existing, Phase 2B/2E): whether a sanitized source
  span *supports the extracted value* — supported / conflicting /
  unsupported / unavailable / manual_entry / not_documented.

A field can be `explicitly_absent` **and** `supported` (the absence
statement itself is evidenced). A field can be `clinician_confirmed`
while its evidence is `unavailable`. A `manual_entry` field has no source
to search for absence statements — its information state derives from the
entry, not the document.

`unavailable_source` is therefore **not** a new state — it reuses
`FieldEvidence.unavailable_reason` (`no_match`, `source_unavailable`,
`masked_identifier`, `ambiguous_match`, `conflicting_mentions`,
`unsupported_mapping`). The information state layer must read, not
duplicate, these.

## 6. Synthetic source examples

All fictitious. "Existing behavior" verified against current code paths.

| ID | Synthetic source text (excerpt) | Field | Existing behavior | Proposed info state | Proposed wording | Evidence relationship | Clinician approval required? |
|---|---|---|---|---|---|---|---|
| EX-01 | "…no drug allergies reported." | `background.allergies` | `[]` → "Not documented"; evidence early-return, no reason | `explicitly_absent` (if approved) | "Referral documents: no drug allergies." | Absence span would need new evidence type (see Q3) | Yes — pattern approval |
| EX-02 | "…NKDA." | `background.allergies` | `[]` → "Not documented" | `explicitly_absent`? ("NKDA" is clinical shorthand — ambiguous to lay parser) | TBD | Same as EX-01 | Yes — is "NKDA" in approved vocabulary? |
| EX-03 | (allergies never mentioned) | `background.allergies` | `[]` → "Not documented" | `not_documented` | "Allergy information is not documented in the supplied referral." | No spans (current) | No — this is current honest behavior |
| EX-04 | "…allergic to penicillin." (med list also has Amoxicillin) | `background.allergies`, `medications` | Validator flags conflict pair | `clinician_confirmed` only after review; state itself = value present + conflict evidence | "Conflicting medication–allergy pair flagged." | `conflicting` evidence preserved | Yes — resolution is clinical |
| EX-05 | "…possibly hypertensive, ?DM." | `background.history` | Extracted verbatim or null depending on LLM | `ambiguous` (hedged) | "History documented with uncertainty — verify wording." | Supporting span exists for extracted text | Yes — what counts as hedging |
| EX-06 | "…denies chest pain." (reason_for_referral = "chest pain") | `situation.reason_for_referral` | Value extracted; evidence matcher may find span in negated context → `conflicting_mentions` | Value present + `conflicting` evidence; info state likely `ambiguous` pending review | "Source contains negated mention — clinician review required." | Conflicting spans shown | Yes — negation is clinical semantics |
| EX-07 | "…was on Metformin, stopped 2024." (current meds field) | `background.medications` | "Metformin" may be extracted; temporal status lost | `ambiguous`? or supported-with-caveat | TBD — **historical vs current is unresolved (Q5)** | Supporting span | Yes |
| EX-08 | Manual intake: clinician types "No known allergies" | `background.allergies` | `allergies: list[str]` stores the literal string `"No known allergies"` **as an allergy item** — a data-quality hazard worth noting | `manual_entry` origin; item-level state from entry | "Entered manually — not source-verified." Plus: should manual UI offer an explicit "none/absent" control instead of free text? (Q13) | `manual_entry` evidence method | No new approval — truthful origin |
| EX-09 | Two sentences: "NKDA" … later "PCN allergy noted." | `background.allergies` | Conflict evidence if both extracted | `ambiguous` + `conflicting` evidence | "Conflicting allergy documentation — clinician adjudication required." | Both spans preserved | Yes |
| EX-10 | Age field blank; source says "elderly female" | `patient.patient_age` | `None` → missing-critical | `not_documented` (qualitative descriptor ≠ age) | "Age not documented (source describes patient qualitatively)." | Possibly `unsupported`/`no_match` | Whether "elderly" maps anywhere — Q6 |
| EX-11 | Clinician edits SBAR text, then confirms a field | n/a | Edits persist as SBAR version; anchors drift-flagged | Confirmation binds to field+value, not SBAR text | "Confirmed value unaffected by handover wording." | Anchors describe draft only | Policy decision — Q7 |
| EX-12 | Field confirmed, then referral edited/field value changed | n/a | No field-edit API exists today for extracted fields post-creation | Old confirmation must invalidate/supersede per approved policy | "Confirmation superseded — underlying value changed." | — | Yes — invalidation policy |

## 7. Examples requiring human judgement (cannot be automated safely)

- Whether "NKDA", "NKA", "no known drug allergies", "denies allergies"
  are equivalent approved absence patterns — **and whether they differ by
  institution/profession**.
- Hedging vocabulary: "possible", "?", "query", "likely", "cannot exclude".
- Temporal status: "previously on X", "stopped", "planned".
- Which conflicts require blocking review vs. advisory display.
- Whether a clinician may confirm a field whose evidence is `unsupported`
  (value not found in source at all) — should confirmation be allowed,
  restricted, or require evidence first?
- Scope of confirmation authority: referring clinician only? receiving
  clinician? coordinator? admin?
- Whether confirming one item of a list (e.g. one medication) is
  per-item or per-field.

## 8. Proposed user-facing wording (PROPOSED — needs sign-off)

| State | Proposed label | Proposed description |
|---|---|---|
| not_documented | Not documented | "No information about this item appears in the supplied referral. This is not a negative finding." |
| explicitly_absent | Documented as absent | "The referral explicitly documents this item as absent/none." |
| ambiguous | Needs clarification | "The source wording does not support one clear interpretation. Clinician review required." |
| clinician_confirmed | Confirmed by {name} | "An authorized clinician confirmed this value on {date}. Confirmation applies to this field and value only." |
| (evidence) supported/conflicting/etc. | unchanged | Existing Evidence V2 labels remain — evidence ≠ information state. |

SBAR wording for `explicitly_absent` (if approved): render the documented
absence as documented ("Allergies: documented as none in referral") —
**never** collapse to "No known allergies" as a clinical assertion unless
the clinician-approved wording says so. This is a wording decision (Q8).

## 9Architecture proposal (engineering — non-clinical parts only)

If approved, the shape would be additive:

```python
class ClinicalInformationState(BaseModel):
    field_path: str
    state: Literal["not_documented","explicitly_absent","ambiguous",
                   "clinician_confirmed","confirmed_value_present"...]
    # exact enum TBD by clinician
    value: Any = None
    source_origin: Literal["provider_llm","manual_entry","demo_scenario",
                           "eval_fixture","clinician_edit"]
    evidence_refs: list[str]          # field_path keys into source_evidence
    unavailable_reason: str | None    # mirrors Evidence V2, not duplicated
    review: Optional[FieldReview]     # confirmed_by/at/version/event_id
```

- Persisted inside `referrals.data` JSON (additive, like `sbar_evidence`).
- Computed server-side during the same analysis pass; never from browser.
- `explicitly_absent`/`ambiguous` detection — **only** behind whatever
  rule set the clinician approves; deterministic, versioned
  (`information_state_version`), and eval-covered.
- Confirmation: new authenticated endpoint writing `referral_events`
  (existing audit table) + per-field review record; invalidation policy
  per approval.

## 10. Conflict and uncertainty handling (proposal)

- Conflicting evidence stays visible (Phase 2B/2E unchanged).
- `ambiguous` is a *display/review* state — it must not silently pick a
  value; if extraction produced a value anyway, the UI must show both the
  value and the ambiguity.
- `explicitly_absent` for list fields is per-item-capable in principle
  ("no allergies" vs "allergy to X" cannot both hold) — semantics TBD.

## 11. Possible false-positive / false-negative consequences

| Error | Consequence | Mitigation proposal |
|---|---|---|
| FP: "denies chest pain" read as documented-absence of *reason for referral* | Reason field wrongly marked absent while it IS the referral reason | Absence detection scoped per-field by approved rules only; reason_for_referral likely excluded entirely (Q4) |
| FP: "no evidence of pneumonia" → diagnosis "absent" | Fabricated negative diagnosis | `diagnosis_documented` probably excluded from auto-absence (Q4) |
| FN: "NKDA" missed | Field stays `not_documented` — safe direction | Acceptable; FNs degrade to current honest behavior |
| FP: negation in unrelated clause ("no fever; has chest pain") | Wrong field marked absent | Clause/scope rules — clinician-defined |
| Confirmation fatigue | Clinicians confirm everything → signal lost | Confirm only what workflow requires; measure in eval |

Design principle for approval: **false negatives (missing an absence
statement) are safe; false positives (claiming documented absence that
wasn't) are dangerous.** Thresholds should be conservative.

## 12. Questions requiring clinical approval

1. **Q1 — Terminology:** approve/replace labels: "Not documented",
   "Documented as absent", "Needs clarification", "Confirmed by clinician".
2. **Q2 — Absence vocabulary:** which source phrases count as explicit
   absence? (propose clinician supplies list; e.g. NKDA, NKA, "no known
   allergies", "denies X", "nil", "none reported")
3. **Q3 — Evidence for absence:** should an absence statement produce a
   supporting span (new evidence type) or a distinct
   `absence_evidence` reference? Affects Phase 2B schema extension.
4. **Q4 — Field scope:** which fields may ever be `explicitly_absent`?
   Proposal: lists (allergies, medications) + optional history fields;
   **never** `reason_for_referral`, `referred_to`, demographics, or
   `diagnosis_documented`.
5. **Q5 — Temporal/historical:** how should "previously on X", "stopped
   Y", "past history of Z" be represented? (ambiguous? separate
   historical flag? clinician decides)
6. **Q6 — Qualitative descriptors:** does "elderly", "young" map to any
   state for age, or always `not_documented`?
7. **Q7 — Confirmation invalidation:** when a confirmed field's value or
   evidence changes, does confirmation auto-invalidate, require
   re-confirmation, or persist with a "superseded" marker?
8. **Q8 — SBAR wording:** exact wording for documented absence in the
   handover; whether explicitly-absent allergies may render as
   "No known allergies" or must render as "Documented as absent in
   referral".
9. **Q9 — Confirmation authority:** which roles may confirm which fields
   (referring clinician owner only? receiving clinician? coordinator?
   admin override?).
10. **Q10 — Ambiguity criteria:** what source patterns mark a field
    `ambiguous` — hedging words list, conflict resolution policy,
    minimum-context rules.
11. **Q11 — Unsupported values:** may a clinician confirm a value whose
    evidence is `unsupported`/`no_match`? Or must evidence exist first?
12. **Q12 — Per-item confirmation:** list items confirmable individually?
13. **Q13 — Demo/manual:** do `manual_entry`/`demo_scenario` fields get
    information states too, or a separate "entered" representation?
14. **Q14 — Approval interaction:** does SBAR approval interact with
    per-field confirmation at all? (Proposal: no — independent.)

## 13. Proposed audit and authorization requirements (engineering proposal)

- Confirmation endpoint requires authenticated session; actor identity
  from token claims only — never request body.
- Role check per Q9; scoped to referral visibility rules already in
  `workflow.py`.
- Each confirmation writes `referral_events` row: `event_type=
  "field_confirmed"`, actor username/role, `metadata_json` =
  {field_path, value_hash (not raw value? — decision: store value for
  audit fidelity vs. privacy; proposal stores field_path + value since
  record already stores value), previous_state, evidence_refs, app version,
  information_state_version}.
- Confirmation bound to referral content version (e.g. hash of
  extracted+validation) so stale confirmations are detectable.
- No auto-confirmation on SBAR approve/send/acknowledge.
- Historical confirmations remain in `referral_events` forever;
  superseded ones marked, not deleted.

## 14. Explicitly unresolved decisions

- All of Q1–Q14 above.
- Whether `explicitly_absent` detection is deterministic-pattern-based
  (proposed) vs. LLM-assisted-with-clinician-confirmation (larger scope).
- Whether ambiguity detection is per-field deterministic rules or
  clinician-flagged only (proposal: deterministic candidates + clinician
  can also flag).
- Whether new information states appear in eval metrics immediately or
  after rule approval (proposal: after).
- Naming: `ClinicalInformationState` vs. alternatives.

## 15. Implementation readiness assessment

| Area | Readiness |
|---|---|
| Checkpoint/recovery | ✅ Complete (`phase-2e-pre-2c-20261217-1840`, manifest verified) |
| Baseline audit | ✅ Complete (this document §2) |
| Schema design | 🟡 Proposed only — blocked on Q1/Q4 semantics |
| Absence/ambiguity detection | 🔴 Blocked — no approved rules exist; must not implement |
| Confirmation workflow | 🟡 Engineering path clear (`referral_events` reuse); blocked on Q7/Q9/Q11 |
| UI | 🟡 Placement clear (Clinical data tab + evidence panels); blocked on approved terminology |
| Eval extensions | 🟡 Framework ready; blocked on approved semantics |
| Backward compatibility | ✅ Approach proven (additive JSON, fail-safe reads) |

**PHASE 2C IMPLEMENTATION STATUS: BLOCKED — CLINICAL SEMANTICS REVIEW REQUIRED**

Per the phase gate, no clinical state model, no absence/negation rules,
and no confirmation semantics have been implemented. The working tree
contains only this review document as the Phase 2C artifact.
