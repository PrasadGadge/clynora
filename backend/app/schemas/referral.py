"""
ClinBridge — Frozen Referral Schema

10 required fields (Master Plan v4) are what get validated/scored.
diagnosis_documented, imaging, treatment_documented (from the Blueprint's
broader model) are optional -- captured if present, never required, never
scored as "missing."

Rule enforced everywhere downstream: a field the source document doesn't
mention must come back as null / empty list, never a guessed value, and
never a false negative like "No known allergies" when allergies simply
weren't documented.
"""

from __future__ import annotations
from typing import Any, Optional, Literal
from pydantic import BaseModel, Field, field_validator


class Vitals(BaseModel):
    blood_pressure: Optional[str] = None
    heart_rate: Optional[str] = None
    spo2: Optional[str] = None
    temperature: Optional[str] = None


class Situation(BaseModel):
    reason_for_referral: Optional[str] = None
    urgency_documented: Optional[str] = None
    urgency_source: Literal["document", "not_documented"] = "not_documented"


class Background(BaseModel):
    history: Optional[str] = None
    medications: list[str] = Field(default_factory=list)
    allergies: list[str] = Field(default_factory=list)


class Assessment(BaseModel):
    vitals: Vitals = Field(default_factory=Vitals)
    investigations: list[str] = Field(default_factory=list)
    diagnosis_documented: Optional[str] = None
    imaging: list[str] = Field(default_factory=list)


class Recommendation(BaseModel):
    referred_to: Optional[str] = None
    referring_physician_contact: Optional[str] = None
    treatment_documented: Optional[str] = None


class PatientDemographics(BaseModel):
    patient_age: Optional[int] = None
    patient_sex: Optional[str] = None


class ExtractedReferral(BaseModel):
    patient: PatientDemographics = Field(default_factory=PatientDemographics)
    situation: Situation = Field(default_factory=Situation)
    background: Background = Field(default_factory=Background)
    assessment: Assessment = Field(default_factory=Assessment)
    recommendation: Recommendation = Field(default_factory=Recommendation)


class SourceEvidence(BaseModel):
    field_name: str
    value: Any = None
    source: Optional[str] = None


# ---------------------------------------------------------------------------
# Evidence V2 (Phase 2B) — additive, privacy-safe field-level evidence.
#
# Excerpts are ALWAYS slices of a named, hashed source representation
# (sanitized_referral_v1 by default). Offsets are character offsets into
# exactly that representation — never into the raw referral text. Legacy
# SourceEvidence records remain readable via the union on
# ReferralRecord.source_evidence / ReferralPreview.source_evidence.
# ---------------------------------------------------------------------------

EvidenceMatchMethod = Literal["exact", "normalized", "fuzzy", "model_citation", "none"]
EvidenceUnavailableReason = Literal[
    "no_match",
    "source_unavailable",
    "masked_identifier",
    "ambiguous_match",
    "conflicting_mentions",
    "unsupported_mapping",
]
EvidenceClinicianState = Literal["unreviewed", "confirmed", "rejected", "edited"]


class EvidenceSpan(BaseModel):
    """One verbatim excerpt from a named source representation."""
    source_id: str
    source_hash: str
    source_representation: str
    start: Optional[int] = None
    end: Optional[int] = None
    excerpt: str
    match_method: EvidenceMatchMethod = "none"
    sanitization_version: Optional[str] = None
    redaction_version: Optional[str] = None
    page: Optional[int] = None  # only when a real paginated source exists


class ItemEvidence(BaseModel):
    """Evidence for one item of a list-valued field."""
    value: str
    supporting: list[EvidenceSpan] = Field(default_factory=list)
    conflicting: list[EvidenceSpan] = Field(default_factory=list)
    unavailable_reason: Optional[EvidenceUnavailableReason] = None


class FieldEvidence(BaseModel):
    """Field-level evidence: supporting + conflicting spans, item-level
    detail for lists, and honest availability metadata."""
    field_path: str
    extracted_value: Any = None
    supporting: list[EvidenceSpan] = Field(default_factory=list)
    conflicting: list[EvidenceSpan] = Field(default_factory=list)
    unavailable_reason: Optional[EvidenceUnavailableReason] = None
    extraction_method: Optional[str] = None  # provider_llm | manual_entry | demo_scenario | eval_fixture
    provider: Optional[str] = None           # Phase 2D will persist real values
    model: Optional[str] = None
    extraction_version: Optional[str] = None
    validation_state: Optional[str] = None   # "not_validated" until wired to validator findings
    clinician_state: EvidenceClinicianState = "unreviewed"
    items: Optional[list[ItemEvidence]] = None  # list-valued fields only


# Union accepted on read: legacy SourceEvidence dicts AND Evidence V2
# FieldEvidence dicts. Required keys are disjoint (field_name vs
# field_path), so Pydantic resolves each shape unambiguously.
EvidenceValue = SourceEvidence | FieldEvidence


# ---------------------------------------------------------------------------
# SBAR evidence anchoring (Phase 2E)
#
# Anchors connect each generated SBAR claim to the EXISTING Evidence V2
# field-level records via (field_key, item_index) references — excerpts are
# never duplicated into the anchor. Anchors describe the deterministic
# generated draft only; `sbar_sha256` lets readers detect when a clinician
# edited the handover text afterwards. Anchors are computed server-side
# during analysis and are never accepted from the browser.
# ---------------------------------------------------------------------------

SbarEvidenceState = Literal[
    "supported",        # supporting evidence span(s) exist
    "conflicting",      # conflicting mentions preserved for review
    "unsupported",      # value present but no source support found
    "unavailable",      # evidence unavailable (masked/source/ambiguous)
    "manual_entry",     # clinician-entered structured intake (truthful origin)
    "not_documented",   # field blank — statement renders "Not documented"
]

SbarSection = Literal["patient", "situation", "background", "assessment", "recommendation"]


class SbarClaimAnchor(BaseModel):
    """Provenance anchor for one generated SBAR statement."""
    claim_id: str                     # e.g. "sbar.background.medications[1]"
    section: SbarSection
    field_key: str                    # key into source_evidence
    item_index: Optional[int] = None  # set for list-item claims
    item_value: Optional[str] = None
    statement: str                    # rendered claim text from the template
    evidence_state: SbarEvidenceState
    unavailable_reason: Optional[str] = None  # mirrors FieldEvidence reason
    # Optional extraction provenance copied from the referenced FieldEvidence
    extraction_method: Optional[str] = None
    provider: Optional[str] = None
    model: Optional[str] = None
    extraction_version: Optional[str] = None


class SbarEvidenceSet(BaseModel):
    """Anchors for the generated SBAR draft plus the hash of the exact SBAR
    text they describe. None on records created before Phase 2E."""
    sbar_sha256: str
    anchors: list[SbarClaimAnchor] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Extraction telemetry (Phase 2D) — operational metadata only. Never stores
# raw referral text, provider payloads, or secrets.
# ---------------------------------------------------------------------------

ExtractionOutcome = Literal[
    "success",
    "not_used",
    "disabled",
    "timeout",
    "provider_unavailable",
    "rate_limited",
    "provider_server_error",
    "provider_auth_error",
    "provider_config_error",
    "provider_request_error",
    "malformed_output",
    "schema_validation_failure",
    "privacy_boundary",
    "unexpected_internal",
]


class ExtractionTelemetry(BaseModel):
    """Reproducibility/observability record for one extraction run."""
    run_id: str
    extraction_method: Optional[str] = None  # provider_llm | manual_entry | demo_scenario | eval_fixture
    provider: Optional[str] = None
    model: Optional[str] = None
    prompt_version: Optional[str] = None
    prompt_sha256: Optional[str] = None
    extraction_version: Optional[str] = None
    parser_version: Optional[str] = None
    attempts: int = 0
    duration_ms: Optional[float] = None
    outcome: ExtractionOutcome = "not_used"
    error_category: Optional[str] = None
    started_at: Optional[str] = None
    completed_at: Optional[str] = None


class ValidationResult(BaseModel):
    missing_fields: list[str] = Field(default_factory=list)
    potential_conflicts: list[str] = Field(default_factory=list)
    quality_score: int = 0
    band: Literal["ready_for_review", "needs_information", "requires_attention"] = "requires_attention"
    # Explainability (Master Instruction §20): raw counts behind quality_score,
    # so the UI/SBAR can show the calculation instead of a bare number.
    missing_critical_count: int = 0
    missing_optional_count: int = 0
    conflict_count: int = 0
    base_score: int = 100
    possible_duplicates: list[str] = Field(default_factory=list)


class ReferralRecord(BaseModel):
    referral_id: str
    raw_text: str
    extracted: ExtractedReferral
    validation: ValidationResult
    source_evidence: dict[str, EvidenceValue] = Field(default_factory=dict)
    # Sanitized source representation that Evidence V2 offsets/excerpts
    # refer to (sanitized_referral_v1). Stored so offsets stay verifiable
    # after retrieval. None for records created before Phase 2B.
    evidence_source_text: Optional[str] = None
    sbar: Optional[str] = None
    status: Literal[
        "created", "reviewed", "approved", "sent", "acknowledged", "closed", "rejected"
    ] = "created"
    # Closed-loop handover tracking (Master Instruction §18) + aging (§19)
    created_at: Optional[str] = None
    sent_at: Optional[str] = None
    acknowledged_at: Optional[str] = None
    closed_at: Optional[str] = None
    acknowledged_by: Optional[str] = None
    closed_by: Optional[str] = None
    rejection_reason: Optional[str] = None
    # Ownership & visibility scoping (Phase 3)
    created_by: Optional[str] = None
    assigned_to: Optional[str] = None
    clinic_id: Optional[str] = None
    patient_id: Optional[str] = None
    intake_source: Literal["manual", "ai", "ai_fallback", "demo"] = "manual"
    ai_extraction_status: Optional[Literal["success", "failed", "unavailable", "malformed", "not_used"]] = None
    # Phase 2D: provider/model/prompt/latency/attempt metadata for the
    # extraction that produced this record. None for pre-2D records and
    # for manual/demo intake (provider/model stay null — never fabricated).
    extraction_telemetry: Optional[ExtractionTelemetry] = None
    # Phase 2E: evidence anchors for the generated SBAR draft. None for
    # pre-2E records — readers must show a legacy/unavailable state, never
    # pretend anchoring exists.
    sbar_evidence: Optional[SbarEvidenceSet] = None
    is_demo: bool = False


class ReferralPreview(BaseModel):
    """Non-persistent analysis returned before the clinician confirms creation."""
    raw_text: str
    extracted: ExtractedReferral
    validation: ValidationResult
    source_evidence: dict[str, EvidenceValue] = Field(default_factory=dict)
    evidence_source_text: Optional[str] = None
    sbar: Optional[str] = None
    intake_source: Literal["manual", "ai", "demo"]
    ai_extraction_status: Literal["success", "not_used"]
    mode: Optional[str] = None
    scenario_id: Optional[str] = None
    scenario_label: Optional[str] = None
    provider_used: Optional[str] = None
    privacy: Optional[dict[str, Any]] = None
    # Phase 2D: run metadata for the extraction that produced this preview.
    extraction_telemetry: Optional[ExtractionTelemetry] = None
    # One-time server-held reference to this analysis (Phase 2D preview→
    # create consistency). The client stores only this opaque token; the
    # analysis payload itself never leaves the server.
    analysis_token: Optional[str] = None
    # Phase 2E: evidence anchors for the previewed SBAR draft.
    sbar_evidence: Optional[SbarEvidenceSet] = None


REQUIRED_FIELDS = [
    "patient.patient_age",
    "patient.patient_sex",
    "situation.reason_for_referral",
    "background.history",
    "assessment.vitals",
    "background.medications",
    "background.allergies",
    "assessment.investigations",
    "recommendation.referred_to",
    "recommendation.referring_physician_contact",
]
