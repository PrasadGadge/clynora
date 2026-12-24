"""
ClinBridge — SBAR evidence anchoring (Phase 2E).

Deterministic, LLM-free mapping from each statement in the generated SBAR
draft to the EXISTING Evidence V2 field-level records. Anchors reference
evidence by (field_key, item_index) — excerpts are never copied — and carry
an honest evidence_state per claim:

- supported      — supporting span(s) exist in the sanitized source
- conflicting    — conflicting mentions preserved; never auto-resolved
- unsupported    — value present but no source support found
- unavailable    — masked/source-unavailable/ambiguous evidence
- manual_entry   — clinician-entered structured intake (truthful origin)
- not_documented — blank field; the statement renders "Not documented"

Anchors describe ONLY the deterministic generated draft. `sbar_sha256`
records the hash of the exact SBAR text so readers can detect clinician
edits. Missing evidence is never converted into a negative clinical claim.
"""

from __future__ import annotations

import hashlib
from typing import Any, Optional

from app.schemas.referral import (
    EvidenceValue,
    ExtractedReferral,
    FieldEvidence,
    ItemEvidence,
    SourceEvidence,
    SbarClaimAnchor,
    SbarEvidenceSet,
    SbarSection,
)
from app.services.handover import NOT_DOCUMENTED
from app.services.provenance import is_blank

_MANUAL_METHODS = {"manual_entry"}


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _ev_dict(source_evidence: dict[str, Any], field_key: str) -> Any:
    """Fetch evidence defensively — values may be models or raw dicts."""
    ev = source_evidence.get(field_key)
    if ev is None:
        return None
    if isinstance(ev, dict):
        # Legacy SourceEvidence dicts have field_name; V2 have field_path.
        if "field_path" in ev or "supporting" in ev:
            try:
                return FieldEvidence.model_validate(ev)
            except Exception:
                return None
        try:
            return SourceEvidence.model_validate(ev)
        except Exception:
            return None
    return ev


def _state_for(
    ev: Any,
    *,
    value_present: bool,
    extraction_method: Optional[str],
) -> tuple[str, Optional[str]]:
    """Map evidence to an honest anchor state. Returns (state, reason)."""
    if not value_present:
        return "not_documented", None
    if extraction_method in _MANUAL_METHODS:
        # Manual intake's "source" is a backend-generated narrative of the
        # entered fields — self-referential, so origin is labelled instead
        # of claiming source support.
        return "manual_entry", None
    if ev is None:
        return "unsupported", None
    if isinstance(ev, SourceEvidence):
        # Legacy heuristic evidence: excerpt presence only, no V2 detail.
        return ("supported", None) if ev.source else ("unsupported", None)

    supporting = getattr(ev, "supporting", None) or []
    conflicting = getattr(ev, "conflicting", None) or []
    reason = getattr(ev, "unavailable_reason", None)
    if conflicting:
        return "conflicting", reason or "conflicting_mentions"
    if supporting:
        return "supported", None
    if reason == "no_match":
        return "unsupported", reason
    if reason == "conflicting_mentions":
        return "conflicting", reason
    if reason:
        return "unavailable", reason
    return "unsupported", None


def _meta(ev: Any) -> dict[str, Optional[str]]:
    """Extraction provenance copied from the referenced FieldEvidence."""
    if isinstance(ev, FieldEvidence):
        return {
            "extraction_method": ev.extraction_method,
            "provider": ev.provider,
            "model": ev.model,
            "extraction_version": ev.extraction_version,
        }
    return {}


def _scalar_anchor(
    claim_id: str,
    section: SbarSection,
    field_key: str,
    statement: str,
    value: Any,
    source_evidence: dict[str, Any],
    extraction_method: Optional[str],
) -> SbarClaimAnchor:
    ev = _ev_dict(source_evidence, field_key)
    state, reason = _state_for(
        ev, value_present=not is_blank(value), extraction_method=extraction_method
    )
    return SbarClaimAnchor(
        claim_id=claim_id,
        section=section,
        field_key=field_key,
        statement=statement,
        evidence_state=state,
        unavailable_reason=reason,
        **_meta(ev),
    )


def _list_anchors(
    claim_prefix: str,
    section: SbarSection,
    field_key: str,
    values: list[str],
    source_evidence: dict[str, Any],
    extraction_method: Optional[str],
) -> list[SbarClaimAnchor]:
    """Item-level anchors: each list item is anchored independently so one
    unmatched item never invalidates the others."""
    ev = _ev_dict(source_evidence, field_key)
    meta = _meta(ev)

    if is_blank(values):
        state, reason = _state_for(
            ev, value_present=False, extraction_method=extraction_method
        )
        return [SbarClaimAnchor(
            claim_id=f"{claim_prefix}",
            section=section,
            field_key=field_key,
            statement=NOT_DOCUMENTED,
            evidence_state=state,
            unavailable_reason=reason,
            **meta,
        )]

    items: list[ItemEvidence] = []
    if isinstance(ev, FieldEvidence) and ev.items:
        items = list(ev.items)

    anchors: list[SbarClaimAnchor] = []
    if not items:
        # No item-level detail (legacy/defensive path): one honest anchor
        # for the whole list using field-level evidence.
        state, reason = _state_for(
            ev, value_present=True, extraction_method=extraction_method
        )
        return [SbarClaimAnchor(
            claim_id=f"{claim_prefix}",
            section=section,
            field_key=field_key,
            statement=", ".join(str(v) for v in values),
            evidence_state=state,
            unavailable_reason=reason,
            **meta,
        )]

    for idx, item in enumerate(items):
        value = item.value if isinstance(item, ItemEvidence) else str(item)
        item_ev = item if isinstance(item, ItemEvidence) else None
        state, reason = _state_for(
            item_ev, value_present=True, extraction_method=extraction_method
        )
        anchors.append(SbarClaimAnchor(
            claim_id=f"{claim_prefix}[{idx}]",
            section=section,
            field_key=field_key,
            item_index=idx,
            item_value=value,
            statement=value,
            evidence_state=state,
            unavailable_reason=reason,
            **meta,
        ))
    # Items beyond recorded evidence (defensive): still listed, unsupported.
    for idx in range(len(items), len(values)):
        anchors.append(SbarClaimAnchor(
            claim_id=f"{claim_prefix}[{idx}]",
            section=section,
            field_key=field_key,
            item_index=idx,
            item_value=str(values[idx]),
            statement=str(values[idx]),
            evidence_state=(
                "manual_entry" if extraction_method in _MANUAL_METHODS else "unsupported"
            ),
            **meta,
        ))
    return anchors


def build_sbar_evidence(
    extracted: ExtractedReferral,
    source_evidence: dict[str, Any],
    sbar_text: str,
    *,
    extraction_method: Optional[str] = None,
) -> SbarEvidenceSet:
    """
    Build the deterministic anchor set for a generated SBAR draft.

    `source_evidence` is the Evidence V2 dict produced alongside the SBAR
    (values may be FieldEvidence/SourceEvidence models or serialized dicts).
    `sbar_text` is the exact generated handover text; its SHA-256 is stored
    so later clinician edits are detectable.
    """
    d = extracted
    v = d.assessment.vitals
    anchors: list[SbarClaimAnchor] = []

    def scalar(claim_id, section, field_key, statement, value):
        anchors.append(_scalar_anchor(
            claim_id, section, field_key, statement, value,
            source_evidence, extraction_method,
        ))

    # --- Patient header -------------------------------------------------
    scalar("sbar.patient.age", "patient", "patient.patient_age",
           f"{d.patient.patient_age or NOT_DOCUMENTED} year old",
           d.patient.patient_age)
    scalar("sbar.patient.sex", "patient", "patient.patient_sex",
           d.patient.patient_sex or NOT_DOCUMENTED, d.patient.patient_sex)

    # --- S — Situation ---------------------------------------------------
    scalar("sbar.situation.reason", "situation", "situation.reason_for_referral",
           d.situation.reason_for_referral or NOT_DOCUMENTED,
           d.situation.reason_for_referral)
    scalar("sbar.situation.urgency", "situation", "situation.urgency_documented",
           f"Urgency: {d.situation.urgency_documented or NOT_DOCUMENTED} "
           f"(source: {d.situation.urgency_source})",
           d.situation.urgency_documented)

    # --- B — Background --------------------------------------------------
    scalar("sbar.background.history", "background", "background.history",
           f"History: {d.background.history or NOT_DOCUMENTED}",
           d.background.history)
    anchors.extend(_list_anchors(
        "sbar.background.medications", "background", "background.medications",
        d.background.medications, source_evidence, extraction_method,
    ))
    anchors.extend(_list_anchors(
        "sbar.background.allergies", "background", "background.allergies",
        d.background.allergies, source_evidence, extraction_method,
    ))

    # --- A — Assessment --------------------------------------------------
    for label, field_key, value in (
        ("BP", "assessment.vitals.blood_pressure", v.blood_pressure),
        ("HR", "assessment.vitals.heart_rate", v.heart_rate),
        ("SpO2", "assessment.vitals.spo2", v.spo2),
        ("Temp", "assessment.vitals.temperature", v.temperature),
    ):
        scalar(f"sbar.assessment.vitals.{field_key.rsplit('.', 1)[-1]}",
               "assessment", field_key, f"{label} {value or NOT_DOCUMENTED}", value)
    anchors.extend(_list_anchors(
        "sbar.assessment.investigations", "assessment", "assessment.investigations",
        d.assessment.investigations, source_evidence, extraction_method,
    ))
    scalar("sbar.assessment.diagnosis", "assessment", "assessment.diagnosis_documented",
           f"Diagnosis documented: {d.assessment.diagnosis_documented or NOT_DOCUMENTED}",
           d.assessment.diagnosis_documented)
    anchors.extend(_list_anchors(
        "sbar.assessment.imaging", "assessment", "assessment.imaging",
        d.assessment.imaging, source_evidence, extraction_method,
    ))

    # --- R — Recommendation ----------------------------------------------
    scalar("sbar.recommendation.referred_to", "recommendation", "recommendation.referred_to",
           f"Referred to: {d.recommendation.referred_to or NOT_DOCUMENTED}",
           d.recommendation.referred_to)
    scalar("sbar.recommendation.contact", "recommendation",
           "recommendation.referring_physician_contact",
           f"Referring physician contact: "
           f"{d.recommendation.referring_physician_contact or NOT_DOCUMENTED}",
           d.recommendation.referring_physician_contact)
    scalar("sbar.recommendation.treatment", "recommendation",
           "recommendation.treatment_documented",
           f"Treatment documented by referring clinician: "
           f"{d.recommendation.treatment_documented or NOT_DOCUMENTED}",
           d.recommendation.treatment_documented)

    return SbarEvidenceSet(sbar_sha256=_sha256_text(sbar_text or ""), anchors=anchors)
