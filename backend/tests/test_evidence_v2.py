"""
ClinBridge Phase 2B — Evidence V2 / Provenance V2 tests.

Covers the Phase 2B acceptance surface:
- named + hashed source representation with real character offsets
- exact / normalized / shorthand matching
- multiple supporting and conflicting spans
- item-level evidence for list fields
- explicit unavailable reasons (no_match, conflicting_mentions,
  masked_identifier, source_unavailable)
- privacy: no raw identifier may appear in any returned excerpt
- offset/hash verification and tamper detection
- legacy SourceEvidence dual-read compatibility
- persistence round-trip through the JSON `data` column
"""

import hashlib
import os
import tempfile

import pytest

from app import db
from app.schemas.referral import (
    Assessment,
    Background,
    EvidenceSpan,
    ExtractedReferral,
    FieldEvidence,
    PatientDemographics,
    Recommendation,
    ReferralRecord,
    Situation,
    SourceEvidence,
    ValidationResult,
    Vitals,
)
from app.services.privacy import SANITIZER_VERSION, sanitize_referral_text
from app.services.provenance import (
    SOURCE_REPRESENTATION_SANITIZED,
    _excerpt_is_safe,
    generate_evidence_v2,
    verify_evidence_span,
)


def _extracted(**overrides) -> ExtractedReferral:
    base = dict(
        patient=PatientDemographics(patient_age=58, patient_sex="female"),
        situation=Situation(reason_for_referral="chest pain", urgency_documented="urgent"),
        background=Background(history="hypertension", medications=[], allergies=[]),
        assessment=Assessment(vitals=Vitals(blood_pressure="140/90"), investigations=[]),
        recommendation=Recommendation(referred_to="Cardiology"),
    )
    base.update(overrides)
    return ExtractedReferral(**base)


def _evidence(raw_text: str, extracted: ExtractedReferral, **kwargs):
    """Run V2 exactly as production does: sanitized source + raw mask check."""
    sanitization = sanitize_referral_text(raw_text)
    evidence = generate_evidence_v2(
        sanitization.sanitized_text,
        extracted,
        raw_text_for_mask_check=raw_text,
        **kwargs,
    )
    return evidence, sanitization.sanitized_text


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Matching, offsets, hashing
# ---------------------------------------------------------------------------

def test_exact_match_produces_verified_offsets_and_hash():
    raw = "58-year-old female referred for chest pain. BP 140/90. Refer to Cardiology."
    evidence, sanitized = _evidence(raw, _extracted())

    fe = evidence["patient.patient_age"]
    assert fe.field_path == "patient.patient_age"
    assert fe.extracted_value == 58
    assert fe.clinician_state == "unreviewed"
    assert fe.validation_state == "not_validated"
    assert fe.unavailable_reason is None
    assert len(fe.supporting) >= 1

    span = fe.supporting[0]
    assert span.source_representation == SOURCE_REPRESENTATION_SANITIZED
    assert span.source_hash == _sha(sanitized)
    assert span.sanitization_version == SANITIZER_VERSION
    assert span.match_method == "exact"
    assert span.start is not None and span.end is not None
    # offsets index into exactly the sanitized representation
    assert sanitized[span.start:span.end].strip() == span.excerpt.strip()
    assert verify_evidence_span(span, sanitized) is True


def test_shorthand_match_is_labelled_normalized():
    raw = "67F brought in with abdominal pain."
    extracted = _extracted(
        patient=PatientDemographics(patient_age=67, patient_sex="female"),
        situation=Situation(reason_for_referral="abdominal pain"),
    )
    evidence, _ = _evidence(raw, extracted)

    sex = evidence["patient.patient_sex"]
    assert sex.supporting, "expected shorthand 'F' to support 'female'"
    assert sex.supporting[0].match_method == "normalized"
    assert verify_evidence_span(sex.supporting[0], sanitize_referral_text(raw).sanitized_text)


def test_multiple_supporting_spans_are_all_retained():
    raw = (
        "Patient is 62 years old. Referred for chest pain.\n"
        "Note: age 62 confirmed on repeat vitals sheet. BP 130/80."
    )
    extracted = _extracted(
        patient=PatientDemographics(patient_age=62, patient_sex=None),
        situation=Situation(reason_for_referral="chest pain"),
        assessment=Assessment(vitals=Vitals(blood_pressure="130/80")),
    )
    evidence, _ = _evidence(raw, extracted)

    age = evidence["patient.patient_age"]
    assert len(age.supporting) >= 2
    assert all(s.match_method for s in age.supporting)


def test_multiple_conflicting_spans_are_kept_separate():
    raw = (
        "No known allergy to penicillin.\n"
        "Denies any prior reaction to penicillin."
    )
    extracted = _extracted(
        background=Background(allergies=["Penicillin"]),
    )
    evidence, _ = _evidence(raw, extracted)

    fe = evidence["background.allergies"]
    item = fe.items[0]
    assert len(item.conflicting) >= 2 or len(fe.conflicting) >= 2
    # conflicting spans must never be silently promoted to supporting
    assert not item.supporting
    assert item.unavailable_reason == "conflicting_mentions"


# ---------------------------------------------------------------------------
# Item-level list evidence
# ---------------------------------------------------------------------------

def test_item_level_evidence_isolates_unmatched_items():
    raw = "Current meds: Aspirin 75mg OD, Metformin 500mg BD."
    extracted = _extracted(
        background=Background(
            medications=["Aspirin 75mg OD", "Metformin 500mg BD", "Zzz Unlisted Drug"],
        ),
    )
    evidence, _ = _evidence(raw, extracted)

    fe = evidence["background.medications"]
    assert fe.items is not None and len(fe.items) == 3
    assert fe.items[0].supporting and fe.items[0].unavailable_reason is None
    assert fe.items[1].supporting and fe.items[1].unavailable_reason is None
    assert not fe.items[2].supporting
    assert fe.items[2].unavailable_reason == "no_match"
    # field-level aggregates union the item spans
    assert fe.supporting
    assert fe.unavailable_reason is None


def test_single_negated_item_does_not_hide_other_items():
    raw = "Meds: Aspirin 75mg. Patient denies taking Metformin."
    extracted = _extracted(
        background=Background(medications=["Aspirin 75mg", "Metformin"]),
    )
    evidence, _ = _evidence(raw, extracted)

    fe = evidence["background.medications"]
    by_value = {i.value: i for i in fe.items}
    assert by_value["Aspirin 75mg"].supporting
    assert not by_value["Metformin"].supporting
    assert by_value["Metformin"].conflicting
    assert by_value["Metformin"].unavailable_reason == "conflicting_mentions"
    assert fe.supporting  # field still has real evidence


# ---------------------------------------------------------------------------
# Unavailable reasons
# ---------------------------------------------------------------------------

def test_no_match_reports_explicit_reason():
    raw = "Patient seen for routine review."
    extracted = _extracted(
        recommendation=Recommendation(referred_to="Neurology"),
    )
    evidence, _ = _evidence(raw, extracted)

    fe = evidence["recommendation.referred_to"]
    assert not fe.supporting
    assert fe.unavailable_reason == "no_match"


def test_masked_identifier_reports_reason_and_never_leaks_raw():
    raw = (
        "Referral from Dr. Ananya Iyer, phone +91 98765 43210, email aiyer@clinic.in. "
        "Patient needs cardiology review. Referred to Cardiology."
    )
    extracted = _extracted(
        recommendation=Recommendation(
            referred_to="Cardiology",
            referring_physician_contact="+91 98765 43210",
        ),
    )
    evidence, sanitized = _evidence(raw, extracted)

    fe = evidence["recommendation.referring_physician_contact"]
    assert fe.unavailable_reason == "masked_identifier"
    assert not fe.supporting
    # no span anywhere may contain the raw phone/email/name
    for entry in evidence.values():
        for span in list(entry.supporting) + list(entry.conflicting):
            assert "98765" not in span.excerpt
            assert "aiyer@clinic.in" not in span.excerpt
            assert "Ananya Iyer" not in span.excerpt
        for item in entry.items or []:
            for span in list(item.supporting) + list(item.conflicting):
                assert "98765" not in span.excerpt


def test_clinical_value_adjacent_to_identifier_still_evidenced():
    raw = "Dr. Mehta +91 90000 11111 prescribes Aspirin 75mg for patient."
    extracted = _extracted(
        background=Background(medications=["Aspirin 75mg"]),
    )
    evidence, _ = _evidence(raw, extracted)

    med = evidence["background.medications"]
    assert med.items[0].supporting
    # masked phone produces no supporting span and no leak
    all_excerpts = [s.excerpt for s in med.supporting]
    assert all("90000" not in e for e in all_excerpts)


def test_source_unavailable_when_source_text_empty():
    evidence = generate_evidence_v2("", _extracted())
    for fe in evidence.values():
        assert fe.unavailable_reason == "source_unavailable"
        assert not fe.supporting and not fe.conflicting


def test_blank_fields_get_no_spans_and_no_reason():
    raw = "Minimal note."
    extracted = _extracted(background=Background(history=None, medications=[], allergies=[]))
    evidence, _ = _evidence(raw, extracted)
    assert evidence["background.medications"].items is None
    assert evidence["background.medications"].unavailable_reason is None
    assert not evidence["background.medications"].supporting


# ---------------------------------------------------------------------------
# Verification / tamper / serialization
# ---------------------------------------------------------------------------

def test_tampered_excerpt_and_hash_fail_verification():
    raw = "58-year-old female with chest pain."
    evidence, sanitized = _evidence(raw, _extracted())
    span = evidence["patient.patient_age"].supporting[0]

    tampered = span.model_copy(update={"excerpt": "99-year-old female with chest pain."})
    assert verify_evidence_span(tampered, sanitized) is False

    wrong_hash = span.model_copy(update={"source_hash": _sha("different text")})
    assert verify_evidence_span(wrong_hash, sanitized) is False

    bad_offsets = span.model_copy(update={"start": 0, "end": 5})
    assert verify_evidence_span(bad_offsets, sanitized) is False


def test_excerpts_fail_closed_when_resanitization_would_change_them():
    assert _excerpt_is_safe("Email me at someone@example.com") is False
    assert _excerpt_is_safe("[EMAIL] for queries") is True


def test_v2_evidence_serializes_and_reparses():
    raw = "58-year-old female with chest pain. BP 140/90."
    evidence, _ = _evidence(raw, _extracted())
    dumped = {k: v.model_dump() for k, v in evidence.items()}

    reparsed = {k: FieldEvidence.model_validate(v) for k, v in dumped.items()}
    assert reparsed["patient.patient_age"].supporting[0].excerpt == \
        evidence["patient.patient_age"].supporting[0].excerpt


def test_record_round_trip_preserves_v2_and_source_text():
    raw = "58-year-old female with chest pain. BP 140/90. Refer to Cardiology."
    sanitization = sanitize_referral_text(raw)
    extracted = _extracted()
    evidence = generate_evidence_v2(
        sanitization.sanitized_text, extracted,
        extraction_method="provider_llm",
        raw_text_for_mask_check=raw,
    )
    record = ReferralRecord(
        referral_id="CLB-EV2-01",
        raw_text=raw,
        extracted=extracted,
        validation=ValidationResult(quality_score=80, band="ready_for_review",
                                    missing_fields=[], potential_conflicts=[]),
        source_evidence=evidence,
        evidence_source_text=sanitization.sanitized_text,
        sbar="S: chest pain",
        status="created",
        created_at="2026-12-17T00:00:00Z",
        created_by="dr.test",
    )

    # JSON round-trip as stored in the `data` column
    blob = record.model_dump_json()
    restored = ReferralRecord.model_validate_json(blob)
    entry = restored.source_evidence["patient.patient_age"]
    assert isinstance(entry, FieldEvidence)
    assert entry.supporting[0].source_hash == _sha(sanitization.sanitized_text)
    assert restored.evidence_source_text == sanitization.sanitized_text


def test_legacy_source_evidence_remains_readable():
    """Old records store {field_name, value, source} dicts — must still parse."""
    legacy = {
        "situation.reason_for_referral": {
            "field_name": "situation.reason_for_referral",
            "value": "chest pain",
            "source": "58-year-old female referred for chest pain.",
        }
    }
    record = ReferralRecord(
        referral_id="CLB-LEG-01",
        raw_text="old note",
        extracted=_extracted(),
        validation=ValidationResult(quality_score=50, band="requires_attention",
                                    missing_fields=[], potential_conflicts=[]),
        source_evidence=legacy,
        sbar=None,
        status="created",
        created_at="2026-01-01T00:00:00Z",
        created_by="dr.test",
    )
    entry = record.source_evidence["situation.reason_for_referral"]
    assert isinstance(entry, SourceEvidence)
    assert entry.source == "58-year-old female referred for chest pain."
    assert record.evidence_source_text is None  # pre-2B record


def test_mixed_legacy_and_v2_evidence_in_one_record():
    raw = "58-year-old female with chest pain."
    sanitization = sanitize_referral_text(raw)
    v2 = generate_evidence_v2(sanitization.sanitized_text, _extracted())
    mixed = dict(v2)
    mixed["custom.legacy"] = SourceEvidence(
        field_name="custom.legacy", value="x", source="legacy excerpt")
    record = ReferralRecord(
        referral_id="CLB-MIX-01",
        raw_text=raw,
        extracted=_extracted(),
        validation=ValidationResult(quality_score=50, band="requires_attention",
                                    missing_fields=[], potential_conflicts=[]),
        source_evidence=mixed,
        sbar=None,
        status="created",
        created_at="2026-01-01T00:00:00Z",
        created_by="dr.test",
    )
    assert isinstance(record.source_evidence["patient.patient_age"], FieldEvidence)
    assert isinstance(record.source_evidence["custom.legacy"], SourceEvidence)


# ---------------------------------------------------------------------------
# Persistence round-trip through the real DB layer (isolated SQLite)
# ---------------------------------------------------------------------------

@pytest.fixture
def isolated_db(monkeypatch):
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        temp_path = f.name
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{temp_path}")
    monkeypatch.setenv("CLINBRIDGE_ENVIRONMENT", "test")
    db.init_db()
    yield temp_path
    if os.path.exists(temp_path):
        try:
            os.remove(temp_path)
        except OSError:
            pass


def _record_with_v2(referral_id: str, raw: str) -> ReferralRecord:
    sanitization = sanitize_referral_text(raw)
    extracted = _extracted()
    return ReferralRecord(
        referral_id=referral_id,
        raw_text=raw,
        extracted=extracted,
        validation=ValidationResult(quality_score=80, band="ready_for_review",
                                    missing_fields=[], potential_conflicts=[]),
        source_evidence=generate_evidence_v2(
            sanitization.sanitized_text, extracted,
            extraction_method="provider_llm",
            raw_text_for_mask_check=raw,
        ),
        evidence_source_text=sanitization.sanitized_text,
        sbar="S: chest pain",
        status="created",
        created_at="2026-12-17T00:00:00Z",
        created_by="dr.test",
    )


def test_db_round_trip_preserves_v2_evidence(isolated_db):
    raw = "58-year-old female with chest pain. BP 140/90. Refer to Cardiology."
    db.save_referral(_record_with_v2("CLB-DB-V2", raw))

    fetched = db.get_referral("CLB-DB-V2")
    assert fetched is not None
    entry = fetched.source_evidence["patient.patient_age"]
    assert isinstance(entry, FieldEvidence)
    span = entry.supporting[0]
    assert verify_evidence_span(span, fetched.evidence_source_text)
    assert fetched.evidence_source_text is not None


def test_db_round_trip_legacy_record_still_readable(isolated_db):
    """A record written before Phase 2B (no evidence_source_text, legacy
    evidence shape) must still deserialize after the additive change."""
    legacy = ReferralRecord(
        referral_id="CLB-DB-LEG",
        raw_text="67-year-old male with abdominal pain.",
        extracted=_extracted(
            patient=PatientDemographics(patient_age=67, patient_sex="male"),
            situation=Situation(reason_for_referral="abdominal pain"),
        ),
        validation=ValidationResult(quality_score=60, band="requires_attention",
                                    missing_fields=[], potential_conflicts=[]),
        source_evidence={
            "situation.reason_for_referral": SourceEvidence(
                field_name="situation.reason_for_referral",
                value="abdominal pain",
                source="67-year-old male with abdominal pain.",
            )
        },
        sbar=None,
        status="created",
        created_at="2026-06-01T00:00:00Z",
        created_by="dr.test",
    )
    db.save_referral(legacy)

    fetched = db.get_referral("CLB-DB-LEG")
    assert fetched is not None
    entry = fetched.source_evidence["situation.reason_for_referral"]
    assert isinstance(entry, SourceEvidence)
    assert entry.source == "67-year-old male with abdominal pain."
    assert fetched.evidence_source_text is None
