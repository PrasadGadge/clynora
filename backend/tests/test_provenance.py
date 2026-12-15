from app.rules.validator import validate_referral
from app.schemas.referral import (
    Assessment,
    Background,
    ExtractedReferral,
    PatientDemographics,
    Recommendation,
    Situation,
    ValidationResult,
    Vitals,
    ReferralRecord,
)
from app.services.extractor import extract_clinical_fields
from app.services.provenance import generate_source_evidence


def _sample_extracted() -> ExtractedReferral:
    return ExtractedReferral(
        patient=PatientDemographics(patient_age=58, patient_sex="female"),
        situation=Situation(reason_for_referral="chest pain", urgency_documented="urgent"),
        background=Background(
            history="hypertension",
            medications=["Metformin 500mg BD"],
            allergies=["Penicillin"],
        ),
        assessment=Assessment(
            vitals=Vitals(blood_pressure="140/90", spo2="94%"),
            investigations=["ECG"],
        ),
        recommendation=Recommendation(referred_to="Cardiology"),
    )


def test_explicit_extracted_field_gets_source_evidence():
    raw_text = (
        "58-year-old female referred for chest pain.\n"
        "History: hypertension.\n"
        "BP 140/90, SpO2 94%.\n"
        "Refer to Cardiology."
    )

    evidence = generate_source_evidence(raw_text, _sample_extracted())

    assert evidence["situation.reason_for_referral"].source == "58-year-old female referred for chest pain."
    assert evidence["assessment.vitals.blood_pressure"].source == "BP 140/90, SpO2 94%."
    assert evidence["recommendation.referred_to"].source == "Refer to Cardiology."


def test_missing_field_gets_no_fabricated_evidence():
    raw_text = "67-year-old male referred for abdominal pain."
    extracted = ExtractedReferral(
        patient=PatientDemographics(patient_age=67, patient_sex="male"),
        situation=Situation(reason_for_referral="abdominal pain"),
        background=Background(allergies=[]),
    )

    evidence = generate_source_evidence(raw_text, extracted)

    assert evidence["background.allergies"].value == []
    assert evidence["background.allergies"].source is None
    assert evidence["assessment.vitals.blood_pressure"].source is None


def test_negated_allergy_source_does_not_support_positive_allergy_claim():
    raw_text = "No Penicillin allergy documented."
    extracted = ExtractedReferral(background=Background(allergies=["Penicillin"]))

    evidence = generate_source_evidence(raw_text, extracted)

    assert evidence["background.allergies"].value == ["Penicillin"]
    assert evidence["background.allergies"].source is None


def test_unrelated_negation_does_not_suppress_valid_allergy_evidence():
    raw_text = "Penicillin allergy. Also denies nausea."
    extracted = ExtractedReferral(background=Background(allergies=["Penicillin"]))

    evidence = generate_source_evidence(raw_text, extracted)

    assert evidence["background.allergies"].source == "Penicillin allergy."


def test_negation_scope_does_not_attach_unrelated_positive_sentence():
    raw_text = "No penicillin allergy. Reports nausea after taking aspirin."
    extracted = ExtractedReferral(background=Background(allergies=["Penicillin"]))

    evidence = generate_source_evidence(raw_text, extracted)

    assert evidence["background.allergies"].source is None


def test_conflicting_positive_and_negative_mentions_return_null_evidence():
    raw_text = "Penicillin allergy confirmed previously. Current note says no known penicillin allergy."
    extracted = ExtractedReferral(background=Background(allergies=["Penicillin"]))

    evidence = generate_source_evidence(raw_text, extracted)

    assert evidence["background.allergies"].source is None


def test_negated_history_source_does_not_support_positive_history_claim():
    raw_text = "Patient denies diabetes history."
    extracted = ExtractedReferral(background=Background(history="diabetes"))

    evidence = generate_source_evidence(raw_text, extracted)

    assert evidence["background.history"].value == "diabetes"
    assert evidence["background.history"].source is None


def test_uncertain_wording_is_not_upgraded_into_certain_evidence():
    raw_text = "Possible pneumonia; refer for review."
    extracted = ExtractedReferral(assessment=Assessment(diagnosis_documented="pneumonia"))

    evidence = generate_source_evidence(raw_text, extracted)

    assert evidence["assessment.diagnosis_documented"].value == "pneumonia"
    assert evidence["assessment.diagnosis_documented"].source is None


def test_uncertain_diagnosis_with_pending_imaging_gets_null_evidence():
    raw_text = "Possible pneumonia; chest X-ray pending."
    extracted = ExtractedReferral(assessment=Assessment(diagnosis_documented="Pneumonia"))

    evidence = generate_source_evidence(raw_text, extracted)

    assert evidence["assessment.diagnosis_documented"].source is None


def test_multi_item_list_requires_every_item_to_be_supported_by_one_excerpt():
    raw_text = "Medication: Metformin 500mg BD."
    extracted = ExtractedReferral(
        background=Background(medications=["Metformin 500mg BD", "Amlodipine 5mg OD"])
    )

    evidence = generate_source_evidence(raw_text, extracted)

    assert evidence["background.medications"].value == ["Metformin 500mg BD", "Amlodipine 5mg OD"]
    assert evidence["background.medications"].source is None


def test_evidence_never_contains_text_absent_from_source():
    raw_text = "BP 140/90. SpO2 94%. Allergy: Penicillin."
    extracted = ExtractedReferral(
        background=Background(allergies=["Penicillin"]),
        assessment=Assessment(vitals=Vitals(blood_pressure="140/90", spo2="94%")),
        recommendation=Recommendation(referred_to="Neurology"),
    )

    evidence = generate_source_evidence(raw_text, extracted)

    for item in evidence.values():
        if item.source is not None:
            assert item.source in raw_text
    assert evidence["recommendation.referred_to"].source is None


def test_clinical_terminology_and_values_are_preserved_in_evidence():
    raw_text = "BP 140/90; SpO2 94%; Metformin 500mg BD; Penicillin allergy."
    extracted = ExtractedReferral(
        background=Background(
            medications=["Metformin 500mg BD"],
            allergies=["Penicillin allergy"],
        ),
        assessment=Assessment(vitals=Vitals(blood_pressure="140/90", spo2="94%")),
    )

    evidence = generate_source_evidence(raw_text, extracted)

    assert "140/90" in evidence["assessment.vitals.blood_pressure"].source
    assert "94%" in evidence["assessment.vitals.spo2"].source
    assert "Metformin 500mg BD" in evidence["background.medications"].source
    assert "Penicillin allergy" in evidence["background.allergies"].source


def test_privacy_sanitizer_remains_before_provider_and_provenance_adds_no_provider_call(monkeypatch):
    class FakeProvider:
        def __init__(self):
            self.calls = 0
            self.received = None

        def extract(self, sanitized_text: str) -> ExtractedReferral:
            self.calls += 1
            self.received = sanitized_text
            return _sample_extracted()

    fake_provider = FakeProvider()
    monkeypatch.setenv("ENABLE_EXTERNAL_LLM", "true")
    monkeypatch.setattr("app.services.extractor.get_extraction_provider", lambda: fake_provider)

    raw_text = (
        "Patient Name: Anita Shah\n"
        "Phone: +91 98220 11234\n"
        "58-year-old female referred for chest pain. BP 140/90."
    )

    extracted = extract_clinical_fields(raw_text)
    evidence = generate_source_evidence(raw_text, extracted)

    assert fake_provider.calls == 1
    assert "Anita Shah" not in fake_provider.received
    assert "+91 98220 11234" not in fake_provider.received
    assert "[PATIENT_NAME]" in fake_provider.received
    assert "[PHONE]" in fake_provider.received
    assert evidence["situation.reason_for_referral"].source in raw_text
    assert fake_provider.calls == 1


def test_validation_score_unchanged_by_provenance_generation():
    raw_text = (
        "58-year-old female referred for chest pain.\n"
        "History: hypertension.\n"
        "BP 140/90.\n"
        "Medication: Metformin 500mg BD.\n"
        "Allergy: Penicillin.\n"
        "ECG done.\n"
        "Refer to Cardiology."
    )
    extracted = _sample_extracted()

    before = validate_referral(raw_text, extracted)
    generate_source_evidence(raw_text, extracted)
    after = validate_referral(raw_text, extracted)

    assert after.quality_score == before.quality_score
    assert after.missing_fields == before.missing_fields
    assert after.potential_conflicts == before.potential_conflicts


def test_source_evidence_is_additive_referral_record_api_data():
    raw_text = "BP 140/90. Refer to Cardiology."
    extracted = ExtractedReferral(
        assessment=Assessment(vitals=Vitals(blood_pressure="140/90")),
        recommendation=Recommendation(referred_to="Cardiology"),
    )
    evidence = generate_source_evidence(raw_text, extracted)

    record = ReferralRecord(
        referral_id="CLB-PROV01",
        raw_text=raw_text,
        extracted=extracted,
        validation=ValidationResult(),
        source_evidence=evidence,
    )
    dumped = record.model_dump()

    assert dumped["extracted"]["assessment"]["vitals"]["blood_pressure"] == "140/90"
    assert dumped["source_evidence"]["assessment.vitals.blood_pressure"]["source"] == "BP 140/90."
    assert dumped["source_evidence"]["recommendation.referred_to"]["source"] == "Refer to Cardiology."


def test_provider_abstraction_import_path_remains_intact():
    from app.services.extraction_providers import ClinicalExtractionProvider, OpenRouterExtractionProvider

    assert issubclass(OpenRouterExtractionProvider, ClinicalExtractionProvider)
