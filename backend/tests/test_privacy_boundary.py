"""
ClinBridge — Phase D.1 Privacy Sanitization & LLM Boundary Tests

Deterministic unit tests verifying:
1. Phone number masking
2. Email masking
3. Explicit patient name masking
4. Patient identifier (MRN, UHID, Reg No) masking
5. Clinical value preservation (vitals, dosages, medications, allergies)
6. Numeric safety (clinical metrics are NOT removed)
7. Missing != negative clinical safety invariant
8. No raw text outbound: mocked OpenRouter client receives only sanitized text
9. External LLM disable switch (ENABLE_EXTERNAL_LLM=false)
10. Error privacy (malformed LLM output never leaks raw response snippets)
"""

import os
from unittest.mock import MagicMock, patch
import pytest

from app.schemas.referral import ExtractedReferral
from app.services.privacy import sanitize_referral_text
from app.services.extraction_providers import ClinicalExtractionProvider, OpenRouterExtractionProvider
from app.services.extractor import extract_clinical_fields


def _mock_valid_extraction_response(mock_client):
    mock_choice = MagicMock()
    mock_choice.message.content = (
        '{"patient": {"patient_age": 58, "patient_sex": "female"}, '
        '"situation": {"reason_for_referral": "Chest pain", "urgency_documented": "urgent", "urgency_source": "document"}, '
        '"background": {"history": "HTN", "medications": ["Metformin 500mg BD"], "allergies": ["Penicillin"]}, '
        '"assessment": {"vitals": {"blood_pressure": "140/90", "heart_rate": "80", "spo2": "94%", "temperature": null}, '
        '"investigations": [], "diagnosis_documented": null, "imaging": []}, '
        '"recommendation": {"referred_to": "Cardiology", "referring_physician_contact": null, "treatment_documented": null}}'
    )
    mock_choice.finish_reason = "stop"
    mock_response = MagicMock()
    mock_response.choices = [mock_choice]
    mock_client.chat.completions.create.return_value = mock_response


def test_phone_masking():
    """1. Phone masking replaces phone numbers with [PHONE]."""
    text = (
        "Patient: Rahul Patil\n"
        "Phone: +91 98220 11234\n"
        "Alternative: 09822011234"
    )
    result = sanitize_referral_text(text)
    assert "+91 98220 11234" not in result.sanitized_text
    assert "09822011234" not in result.sanitized_text
    assert "[PHONE]" in result.sanitized_text
    assert "phone" in result.detected_identifiers


def test_email_masking():
    """2. Email masking replaces email addresses with [EMAIL]."""
    text = "Email: rahul.patil@example.com for further communication."
    result = sanitize_referral_text(text)
    assert "rahul.patil@example.com" not in result.sanitized_text
    assert "[EMAIL]" in result.sanitized_text
    assert "email" in result.detected_identifiers


def test_explicit_patient_name_masking():
    """3. Explicit patient name masking replaces labeled names with [PATIENT_NAME]."""
    text = (
        "Patient Name: Rahul Patil\n"
        "Patient: Sunita Deshmukh\n"
        "Name: Amit Kulkarni"
    )
    result = sanitize_referral_text(text)
    assert "Rahul Patil" not in result.sanitized_text
    assert "Sunita Deshmukh" not in result.sanitized_text
    assert "Amit Kulkarni" not in result.sanitized_text
    assert "[PATIENT_NAME]" in result.sanitized_text
    assert "patient_name" in result.detected_identifiers


def test_patient_identifier_masking():
    """4. Patient identifier masking replaces MRN, UHID, and Reg No with [MRN]."""
    text = (
        "MRN: 12345678\n"
        "UHID: PUN-998877\n"
        "Patient ID: PAT-10293"
    )
    result = sanitize_referral_text(text)
    assert "12345678" not in result.sanitized_text
    assert "PUN-998877" not in result.sanitized_text
    assert "PAT-10293" not in result.sanitized_text
    assert "[MRN]" in result.sanitized_text
    assert "patient_id" in result.detected_identifiers


def test_clinical_value_preservation():
    """5. Clinical value preservation: vitals, meds, dosages, and allergies remain intact."""
    text = (
        "Patient Name: Rahul Patil\n"
        "BP: 140/90\n"
        "SpO2: 94%\n"
        "HR: 72 bpm\n"
        "Temp: 101.2 F\n"
        "Medication: Metformin 500mg BD, Amlodipine 5mg OD\n"
        "Allergy: Penicillin\n"
        "History: Type 2 Diabetes for 10 years"
    )
    result = sanitize_referral_text(text)
    # Direct identifier masked
    assert "Rahul Patil" not in result.sanitized_text
    assert "[PATIENT_NAME]" in result.sanitized_text
    # Clinical values preserved verbatim
    assert "140/90" in result.sanitized_text
    assert "94%" in result.sanitized_text
    assert "72 bpm" in result.sanitized_text
    assert "101.2 F" in result.sanitized_text
    assert "Metformin 500mg BD" in result.sanitized_text
    assert "Amlodipine 5mg OD" in result.sanitized_text
    assert "Penicillin" in result.sanitized_text
    assert "Type 2 Diabetes for 10 years" in result.sanitized_text


def test_numeric_safety():
    """6. Numeric safety: digits in clinical context (fractions, dosages, vitals) are NOT stripped."""
    text = "BP 130/80 mmHg, SpO2 98%, Atorvastatin 20mg OD, HbA1c 8.2%."
    result = sanitize_referral_text(text)
    assert "130/80" in result.sanitized_text
    assert "98%" in result.sanitized_text
    assert "20mg" in result.sanitized_text
    assert "8.2%" in result.sanitized_text


def test_missing_not_negative():
    """7. Missing != negative invariant: absent documentation remains non-affirmative."""
    text = "Patient Name: Sneha Joshi\nAllergy history not documented\nMedications unavailable"
    result = sanitize_referral_text(text)
    assert "Allergy history not documented" in result.sanitized_text
    assert "Medications unavailable" in result.sanitized_text
    # Must never convert to affirmative negative findings
    assert "No known allergies" not in result.sanitized_text
    assert "No medications" not in result.sanitized_text


@patch("app.services.extraction_providers.OpenAI")
def test_no_raw_text_sent_to_llm(mock_openai_class, monkeypatch):
    """8. No raw-text outbound call: user content sent to OpenAI contains ONLY sanitized text."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-12345")
    monkeypatch.setenv("ENABLE_EXTERNAL_LLM", "true")

    mock_client = MagicMock()
    mock_openai_class.return_value = mock_client
    mock_choice = MagicMock()
    mock_choice.message.content = (
        '{"patient": {"patient_age": 45, "patient_sex": "male"}, '
        '"situation": {"reason_for_referral": "Chest pain", "urgency_documented": "urgent", "urgency_source": "document"}, '
        '"background": {"history": "HTN", "medications": ["Amlodipine"], "allergies": []}, '
        '"assessment": {"vitals": {"blood_pressure": "140/90", "heart_rate": "80", "spo2": "97%", "temperature": "98.6"}, '
        '"investigations": [], "diagnosis_documented": "Angina", "imaging": []}, '
        '"recommendation": {"referred_to": "Cardiology", "referring_physician_contact": null, "treatment_documented": null}}'
    )
    mock_choice.finish_reason = "stop"
    mock_response = MagicMock()
    mock_response.choices = [mock_choice]
    mock_client.chat.completions.create.return_value = mock_response

    raw_input = (
        "Patient Name: Ramesh Deshmukh\n"
        "Phone: +91 98220 55443\n"
        "Email: ramesh.d@example.com\n"
        "45M presenting with chest pain, BP 140/90, HR 80. Refer to Cardiology."
    )

    extracted = extract_clinical_fields(raw_input)
    assert extracted.patient.patient_age == 45
    assert extracted.assessment.vitals.blood_pressure == "140/90"

    # Inspect the exact call made to mock_client.chat.completions.create
    call_args = mock_client.chat.completions.create.call_args[1]
    messages = call_args["messages"]
    user_message = next(m["content"] for m in messages if m["role"] == "user")

    # Assert that identifiers were sanitized out of the outbound user message
    assert "Ramesh Deshmukh" not in user_message
    assert "+91 98220 55443" not in user_message
    assert "ramesh.d@example.com" not in user_message
    assert "[PATIENT_NAME]" in user_message
    assert "[PHONE]" in user_message
    assert "[EMAIL]" in user_message
    # Assert clinical text was retained
    assert "chest pain" in user_message
    assert "140/90" in user_message


def test_external_llm_disabled(monkeypatch):
    """9. External LLM disabled: raises controlled ValueError without network call."""
    monkeypatch.setenv("ENABLE_EXTERNAL_LLM", "false")
    with pytest.raises(ValueError) as excinfo:
        extract_clinical_fields("67F referred for chest pain.")
    assert "disabled" in str(excinfo.value).lower()
    assert "manual intake" in str(excinfo.value).lower()


@patch("app.services.extraction_providers.OpenAI")
def test_error_privacy_no_raw_llm_snippets_leaked(mock_openai_class, monkeypatch):
    """10. Error privacy: malformed response error does not leak response text."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-12345")
    monkeypatch.setenv("ENABLE_EXTERNAL_LLM", "true")

    mock_client = MagicMock()
    mock_openai_class.return_value = mock_client
    mock_choice = MagicMock()
    # Response contains malformed JSON that embeds sensitive string
    mock_choice.message.content = "INVALID_JSON {patient_secret: SensitiveHealthRecord123}"
    mock_choice.finish_reason = "stop"
    mock_response = MagicMock()
    mock_response.choices = [mock_choice]
    mock_client.chat.completions.create.return_value = mock_response

    with pytest.raises(ValueError) as excinfo:
        extract_clinical_fields("Patient with acute dyspnea.")

    err_str = str(excinfo.value)
    # The raised exception must be generic and NOT contain the sensitive fragment
    assert "SensitiveHealthRecord123" not in err_str
    assert "invalid structured JSON" in err_str


# =========================================================================
# PHASE D.2: ADVERSARIAL PRIVACY & CLINICAL SEMANTIC REGRESSION TESTS
# =========================================================================

def test_multiple_identifiers_in_single_note():
    """D.2.2.A: Multiple identifiers in one note all sanitized."""
    text = (
        "Patient Name: Rahul Patil\n"
        "Phone: +91 98220 11234\n"
        "Email: rahul@example.com\n"
        "MRN: MRN-847291\n"
        "Referred for evaluation."
    )
    result = sanitize_referral_text(text)
    assert "Rahul Patil" not in result.sanitized_text
    assert "+91 98220 11234" not in result.sanitized_text
    assert "rahul@example.com" not in result.sanitized_text
    assert "MRN-847291" not in result.sanitized_text
    assert "[PATIENT_NAME]" in result.sanitized_text
    assert "[PHONE]" in result.sanitized_text
    assert "[EMAIL]" in result.sanitized_text
    assert "[MRN]" in result.sanitized_text
    assert "patient_name" in result.detected_identifiers
    assert "phone" in result.detected_identifiers
    assert "email" in result.detected_identifiers
    assert "patient_id" in result.detected_identifiers
    assert "Referred for evaluation." in result.sanitized_text


def test_multiple_phone_formats():
    """D.2.2.B: Multiple supported phone formats are sanitized."""
    formats = [
        "+91 98220 11234",
        "09822011234",
        "9822011234",
        "(982) 201-1234",
        "+1 415-555-0198",
    ]
    for num in formats:
        text = f"Contact person phone: {num}. Please call urgently."
        result = sanitize_referral_text(text)
        assert num not in result.sanitized_text, f"Failed to sanitize phone format: {num}"
        assert "[PHONE]" in result.sanitized_text
        assert "Please call urgently." in result.sanitized_text


def test_identifier_labels_spacing_and_case_variation():
    """D.2.2.C: Identifier labels with casing and spacing variations."""
    cases = [
        ("Patient Name: Rahul Patil", "Rahul Patil", "[PATIENT_NAME]"),
        ("PATIENT NAME: Rahul Patil", "Rahul Patil", "[PATIENT_NAME]"),
        ("patient name: Rahul Patil", "Rahul Patil", "[PATIENT_NAME]"),
        ("Pt: Rahul Patil", "Rahul Patil", "[PATIENT_NAME]"),
        ("MRN: MRN-847291", "MRN-847291", "[MRN]"),
        ("mrn: MRN-847291", "MRN-847291", "[MRN]"),
        ("Patient ID: PAT-12345", "PAT-12345", "[MRN]"),
        ("UHID: UHID-998877", "UHID-998877", "[MRN]"),
    ]
    for note, raw_val, placeholder in cases:
        result = sanitize_referral_text(note)
        assert raw_val not in result.sanitized_text, f"Failed for label variation in '{note}'"
        assert placeholder in result.sanitized_text


def test_email_edge_cases():
    """D.2.2.D: Email edge cases including subdomains, plus addressing."""
    text = (
        "Primary: rahul@example.com\n"
        "Secondary: rahul.patil+clinic@example.co.in"
    )
    result = sanitize_referral_text(text)
    assert "rahul@example.com" not in result.sanitized_text
    assert "rahul.patil+clinic@example.co.in" not in result.sanitized_text
    assert result.sanitized_text.count("[EMAIL]") == 2


def test_clinical_numbers_survive():
    """D.2.2.E: Numerical clinical indicators must not be stripped."""
    text = (
        "Age: 62\n"
        "BP: 140/90\n"
        "HR: 72 bpm\n"
        "SpO2: 94%\n"
        "RR: 20/min\n"
        "Temperature: 101.2 F\n"
        "Glucose: 186 mg/dL\n"
        "Creatinine: 1.3 mg/dL\n"
        "Metformin 500mg BD\n"
        "Amlodipine 5mg OD"
    )
    result = sanitize_referral_text(text)
    assert "Age: 62" in result.sanitized_text
    assert "140/90" in result.sanitized_text
    assert "72 bpm" in result.sanitized_text
    assert "94%" in result.sanitized_text
    assert "20/min" in result.sanitized_text
    assert "101.2 F" in result.sanitized_text
    assert "186 mg/dL" in result.sanitized_text
    assert "1.3 mg/dL" in result.sanitized_text
    assert "Metformin 500mg BD" in result.sanitized_text
    assert "Amlodipine 5mg OD" in result.sanitized_text


def test_dates_and_durations_survive():
    """D.2.2.F: Clinical dates, durations, and temporal expressions survive."""
    text = (
        "Chest pain for 3 days.\n"
        "History of diabetes for 10 years.\n"
        "Started medication on 12/03/2026."
    )
    result = sanitize_referral_text(text)
    assert "Chest pain for 3 days." in result.sanitized_text
    assert "History of diabetes for 10 years." in result.sanitized_text
    assert "12/03/2026" in result.sanitized_text


def test_allergy_semantics_preserved():
    """D.2.2.G: Allergy semantics preserved; unrecorded data never becomes negative finding."""
    text = (
        "Allergies: Penicillin\n"
        "Allergy: NKDA\n"
        "Allergy history not documented\n"
        "No allergy information available"
    )
    result = sanitize_referral_text(text)
    assert "Allergies: Penicillin" in result.sanitized_text
    assert "Allergy: NKDA" in result.sanitized_text
    assert "Allergy history not documented" in result.sanitized_text
    assert "No allergy information available" in result.sanitized_text
    # Invariant: Never fabricate affirmative negative findings
    assert "No known allergies" not in result.sanitized_text


def test_medication_proper_nouns_survive():
    """D.2.2.H: Proper nouns in drug names/manufacturers are not redacted as persons."""
    text = (
        "Dr. Reddy's Amlodipine 5mg OD\n"
        "Metformin 500mg BD\n"
        "Paracetamol 650mg SOS"
    )
    result = sanitize_referral_text(text)
    assert "Dr. Reddy's Amlodipine 5mg OD" in result.sanitized_text
    assert "Metformin 500mg BD" in result.sanitized_text
    assert "Paracetamol 650mg SOS" in result.sanitized_text


def test_anatomical_and_laterality_preservation():
    """D.2.2.I: Anatomical and laterality descriptors survive."""
    text = (
        "left-sided chest pain radiating to jaw\n"
        "right lower quadrant tenderness\n"
        "left arm weakness"
    )
    result = sanitize_referral_text(text)
    assert "left-sided chest pain radiating to jaw" in result.sanitized_text
    assert "right lower quadrant tenderness" in result.sanitized_text
    assert "left arm weakness" in result.sanitized_text


def test_mixed_narrative_note():
    """D.2.2.J: Full realistic synthetic clinical note sanitization."""
    text = (
        "Patient Name: Sunita Deshmukh\n"
        "Phone: +91 98220 77665\n"
        "Email: s.deshmukh@example.com\n"
        "MRN: MRN-554433\n"
        "58-year-old female presenting with acute left-sided chest pain radiating to left arm.\n"
        "BP: 150/95 mmHg, HR: 88 bpm, SpO2: 95% on room air.\n"
        "History: Hypertension for 8 years, Type 2 Diabetes Mellitus.\n"
        "Medications: Metformin 500mg BD, Telmisartan 40mg OD.\n"
        "Allergy: Penicillin documented.\n"
        "ECG: ST depression in lateral leads.\n"
        "Plan: Urgent cardiology referral for further evaluation."
    )
    result = sanitize_referral_text(text)
    # Identifiers sanitized
    assert "Sunita Deshmukh" not in result.sanitized_text
    assert "+91 98220 77665" not in result.sanitized_text
    assert "s.deshmukh@example.com" not in result.sanitized_text
    assert "MRN-554433" not in result.sanitized_text
    # Clinical content preserved
    assert "150/95 mmHg" in result.sanitized_text
    assert "88 bpm" in result.sanitized_text
    assert "95%" in result.sanitized_text
    assert "left-sided chest pain radiating to left arm" in result.sanitized_text
    assert "Hypertension for 8 years" in result.sanitized_text
    assert "Metformin 500mg BD" in result.sanitized_text
    assert "Telmisartan 40mg OD" in result.sanitized_text
    assert "Penicillin" in result.sanitized_text
    assert "ST depression in lateral leads" in result.sanitized_text
    assert "Urgent cardiology referral" in result.sanitized_text


def test_false_positive_clinical_terms():
    """D.2.3: Sanitizer does not falsely redact clinical terms or geographical names."""
    terms = ["Dr. Reddy's", "Metformin", "Amlodipine", "Penicillin", "Pune", "left", "right"]
    text = f"Patient evaluated in Pune: {' '.join(terms)}. Left and right lung clear."
    result = sanitize_referral_text(text)
    for t in terms:
        assert t in result.sanitized_text, f"Term '{t}' was incorrectly redacted"


@patch("app.services.extraction_providers.OpenAI")
def test_outbound_llm_boundary_metadata_and_raw_isolation(mock_openai_class, monkeypatch):
    """D.2.4: Outbound LLM payload isolates raw identifiers and omits internal metadata."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-12345")
    monkeypatch.setenv("ENABLE_EXTERNAL_LLM", "true")

    mock_client = MagicMock()
    mock_openai_class.return_value = mock_client
    mock_choice = MagicMock()
    mock_choice.message.content = (
        '{"patient": {"patient_age": 58, "patient_sex": "female"}, '
        '"situation": {"reason_for_referral": "Chest pain", "urgency_documented": "urgent", "urgency_source": "document"}, '
        '"background": {"history": "HTN", "medications": ["Metformin 500mg BD"], "allergies": ["Penicillin"]}, '
        '"assessment": {"vitals": {"blood_pressure": "140/90", "heart_rate": "80", "spo2": "94%", "temperature": "98.6"}, '
        '"investigations": [], "diagnosis_documented": "Angina", "imaging": []}, '
        '"recommendation": {"referred_to": "Cardiology", "referring_physician_contact": null, "treatment_documented": null}}'
    )
    mock_choice.finish_reason = "stop"
    mock_response = MagicMock()
    mock_response.choices = [mock_choice]
    mock_client.chat.completions.create.return_value = mock_response

    raw_input = (
        "Patient Name: Rahul Patil\n"
        "Phone: +91 98220 11234\n"
        "Email: rahul@example.com\n"
        "MRN: MRN-847291\n"
        "BP: 140/90\n"
        "SpO2: 94%\n"
        "Metformin 500mg BD\n"
        "Penicillin allergy\n"
        "left-sided chest pain"
    )

    extract_clinical_fields(raw_input)

    call_args = mock_client.chat.completions.create.call_args[1]
    messages = call_args["messages"]
    user_message = next(m["content"] for m in messages if m["role"] == "user")

    # Identifiers absent
    assert "Rahul Patil" not in user_message
    assert "+91 98220 11234" not in user_message
    assert "rahul@example.com" not in user_message
    assert "MRN-847291" not in user_message

    # Placeholders present
    assert "[PATIENT_NAME]" in user_message
    assert "[PHONE]" in user_message
    assert "[EMAIL]" in user_message
    assert "[MRN]" in user_message

    # Clinical content present
    assert "140/90" in user_message
    assert "94%" in user_message
    assert "Metformin 500mg BD" in user_message
    assert "Penicillin" in user_message
    assert "left-sided chest pain" in user_message

    # Internal metadata NOT in payload
    assert "SanitizationResult" not in user_message
    assert "detected_identifiers" not in user_message
    assert "replacements" not in user_message


@patch("app.services.extraction_providers.OpenAI")
def test_raw_text_secret_marker_guard(mock_openai_class, monkeypatch):
    """D.2.5: Synthetic secret marker in supported identifier never reaches outbound LLM."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-12345")
    monkeypatch.setenv("ENABLE_EXTERNAL_LLM", "true")

    mock_client = MagicMock()
    mock_openai_class.return_value = mock_client
    mock_choice = MagicMock()
    mock_choice.message.content = (
        '{"patient": {}, "situation": {}, "background": {}, "assessment": {}, "recommendation": {}}'
    )
    mock_choice.finish_reason = "stop"
    mock_response = MagicMock()
    mock_response.choices = [mock_choice]
    mock_client.chat.completions.create.return_value = mock_response

    secret_marker = "SECRET_PATIENT_MARKER_12345"
    raw_input = f"MRN: {secret_marker}\n54M with cough."

    extract_clinical_fields(raw_input)

    call_args = mock_client.chat.completions.create.call_args[1]
    messages = call_args["messages"]
    user_message = next(m["content"] for m in messages if m["role"] == "user")
    system_message = next(m["content"] for m in messages if m["role"] == "system")

    assert secret_marker not in user_message
    assert secret_marker not in system_message
    assert "[MRN]" in user_message


@patch("app.services.extraction_providers.OpenAI")
def test_error_leakage_sensitive_marker(mock_openai_class, monkeypatch, caplog):
    """D.2.6: Malformed provider output with sensitive marker is never exposed in error or logs."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-12345")
    monkeypatch.setenv("ENABLE_EXTERNAL_LLM", "true")

    mock_client = MagicMock()
    mock_openai_class.return_value = mock_client
    mock_choice = MagicMock()
    marker = "SYNTHETIC_SENSITIVE_MARKER_98765"
    mock_choice.message.content = f"MALFORMED_OUTPUT {{patient_data: {marker}}}"
    mock_choice.finish_reason = "stop"
    mock_response = MagicMock()
    mock_response.choices = [mock_choice]
    mock_client.chat.completions.create.return_value = mock_response

    with pytest.raises(ValueError) as excinfo:
        extract_clinical_fields("Referred for chest pain.")

    err_str = str(excinfo.value)
    # The sensitive marker must not leak into exception message or log
    assert marker not in err_str
    assert marker not in caplog.text


@patch("app.services.extraction_providers.OpenAI")
def test_external_llm_disabled_policy(mock_openai_class, monkeypatch):
    """D.2.7: External LLM disabled makes zero network requests and does not leak input."""
    monkeypatch.setenv("ENABLE_EXTERNAL_LLM", "false")

    sensitive_text = "Patient with rare confidential condition X99"
    with pytest.raises(ValueError) as excinfo:
        extract_clinical_fields(sensitive_text)

    # Assert OpenAI was never instantiated or called
    mock_openai_class.assert_not_called()
    assert "disabled" in str(excinfo.value).lower()
    assert "manual intake" in str(excinfo.value).lower()
    assert sensitive_text not in str(excinfo.value)


def test_malformed_and_edge_inputs():
    """D.2.8: Edge cases, Unicode, whitespace, and long inputs do not crash sanitizer."""
    # Empty string
    assert sanitize_referral_text("").sanitized_text == ""
    # Whitespace only
    assert sanitize_referral_text("   \n\t  ").sanitized_text == "   \n\t  "
    # Unicode text
    unicode_note = "Patient Name: Rahul Patil\nBP: 120/80\nतपशील: छातीत दुखणे"
    res_uni = sanitize_referral_text(unicode_note)
    assert "Rahul Patil" not in res_uni.sanitized_text
    assert "120/80" in res_uni.sanitized_text
    assert "तपशील: छातीत दुखणे" in res_uni.sanitized_text
    # Adjacent to punctuation
    punc_note = "Contact (Phone: +91 98220 11234). Record: [MRN: 12345678]!"
    res_punc = sanitize_referral_text(punc_note)
    assert "+91 98220 11234" not in res_punc.sanitized_text
    assert "12345678" not in res_punc.sanitized_text
    assert "[PHONE]" in res_punc.sanitized_text
    assert "[MRN]" in res_punc.sanitized_text
    # Unusually long valid text
    long_note = "Patient Name: Rahul Patil\n" + ("Clinical narrative sentence with details. " * 300)
    res_long = sanitize_referral_text(long_note)
    assert "Rahul Patil" not in res_long.sanitized_text
    assert "[PATIENT_NAME]" in res_long.sanitized_text
    assert len(res_long.sanitized_text) > 10000


def test_sanitizer_determinism():
    """D.2.9: Identical input produces 100% deterministic output across repeated executions."""
    note = (
        "Patient Name: Sunita Deshmukh\n"
        "Phone: +91 98220 11234\n"
        "Email: sunita@example.com\n"
        "MRN: MRN-998877\n"
        "BP 130/80, Metformin 500mg BD."
    )
    first_run = sanitize_referral_text(note)
    for _ in range(5):
        run = sanitize_referral_text(note)
        assert run.sanitized_text == first_run.sanitized_text
        assert run.detected_identifiers == first_run.detected_identifiers
        assert run.replacements == first_run.replacements
        assert run.warnings == first_run.warnings


# =========================================================================
# PHASE D.3-LITE: MANDATORY OUTBOUND PRIVACY BOUNDARY HARDENING TESTS
# =========================================================================

@patch("app.services.extraction_providers.OpenAI")
def test_provider_helper_receives_only_sanitized_text(mock_openai_class, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-12345")
    monkeypatch.setenv("ENABLE_EXTERNAL_LLM", "true")

    mock_client = MagicMock()
    mock_openai_class.return_value = mock_client
    _mock_valid_extraction_response(mock_client)

    raw_input = (
        "Patient Name: Ramesh Deshmukh\n"
        "Phone: +91 98220 55443\n"
        "Email: ramesh.d@example.com\n"
        "58F with chest pain, BP 140/90, SpO2 94%.\n"
        "Medications: Metformin 500mg BD.\n"
        "Allergy: Penicillin allergy."
    )

    extract_clinical_fields(raw_input)

    call_args = mock_client.chat.completions.create.call_args[1]
    messages = call_args["messages"]
    user_message = next(m["content"] for m in messages if m["role"] == "user")

    assert "[PATIENT_NAME]" in user_message
    assert "[PHONE]" in user_message
    assert "[EMAIL]" in user_message
    assert "Ramesh Deshmukh" not in user_message
    assert "+91 98220 55443" not in user_message
    assert "ramesh.d@example.com" not in user_message
    assert "chest pain" in user_message
    assert "BP 140/90" in user_message
    assert "SpO2 94%" in user_message


@patch("app.services.extraction_providers.OpenAI")
def test_raw_payload_boundary_guard(mock_openai_class):
    raw_marker = "SYNTHETIC_PRIVATE_MARKER_123"
    unsafe_payload = f"MRN: {raw_marker}\nPatient requires review."

    with pytest.raises(ValueError) as excinfo:
        OpenRouterExtractionProvider().extract(unsafe_payload)

    mock_openai_class.assert_not_called()
    assert raw_marker not in str(excinfo.value)
    assert "privacy boundary" in str(excinfo.value).lower()


@patch("app.services.extraction_providers.OpenAI")
def test_provider_error_remains_generic(mock_openai_class, monkeypatch, caplog):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-12345")
    monkeypatch.setenv("ENABLE_EXTERNAL_LLM", "true")
    monkeypatch.setattr("app.services.extraction_providers.INITIAL_BACKOFF", 0)

    marker = "SYNTHETIC_PRIVATE_MARKER_123"
    mock_client = MagicMock()
    mock_openai_class.return_value = mock_client
    mock_client.chat.completions.create.side_effect = RuntimeError(f"Provider failed with {marker}")

    with pytest.raises(ValueError) as excinfo:
        extract_clinical_fields("Referred for chest pain. BP 140/90.")

    assert marker not in str(excinfo.value)
    assert marker not in caplog.text
    assert "Provider request failed with a privacy-safe error." in str(excinfo.value)


@patch("app.services.extraction_providers.OpenAI")
def test_sanitized_clinical_content_reaches_provider(mock_openai_class, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-12345")
    monkeypatch.setenv("ENABLE_EXTERNAL_LLM", "true")

    mock_client = MagicMock()
    mock_openai_class.return_value = mock_client
    _mock_valid_extraction_response(mock_client)

    raw_input = (
        "Patient Name: Sunita Deshmukh\n"
        "Phone: +91 98220 11234\n"
        "BP 140/90\n"
        "SpO2 94%\n"
        "Metformin 500mg BD\n"
        "Penicillin allergy"
    )

    extract_clinical_fields(raw_input)

    call_args = mock_client.chat.completions.create.call_args[1]
    messages = call_args["messages"]
    user_message = next(m["content"] for m in messages if m["role"] == "user")

    assert "Sunita Deshmukh" not in user_message
    assert "+91 98220 11234" not in user_message
    assert "BP 140/90" in user_message
    assert "SpO2 94%" in user_message
    assert "Metformin 500mg BD" in user_message
    assert "Penicillin allergy" in user_message


# =========================================================================
# PHASE D.4: EXTRACTION PROVIDER ABSTRACTION TESTS
# =========================================================================

def test_provider_interface_accepts_sanitized_text():
    class RecordingProvider(ClinicalExtractionProvider):
        def __init__(self):
            self.received_text = None

        def extract(self, sanitized_text: str) -> ExtractedReferral:
            self.received_text = sanitized_text
            return ExtractedReferral()

    raw_input = (
        "Patient Name: Kavita Rao\n"
        "Phone: +91 98220 11234\n"
        "BP 140/90 with chest pain."
    )
    sanitization = sanitize_referral_text(raw_input)
    provider = RecordingProvider()

    result = provider.extract(sanitization.sanitized_text)

    assert isinstance(result, ExtractedReferral)
    assert provider.received_text == sanitization.sanitized_text
    assert "Kavita Rao" not in provider.received_text
    assert "+91 98220 11234" not in provider.received_text
    assert "[PATIENT_NAME]" in provider.received_text
    assert "[PHONE]" in provider.received_text
    assert "BP 140/90" in provider.received_text


@patch("app.services.extraction_providers.OpenAI")
def test_openrouter_provider_receives_sanitized_text_only(mock_openai_class, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-12345")

    mock_client = MagicMock()
    mock_openai_class.return_value = mock_client
    _mock_valid_extraction_response(mock_client)

    raw_input = (
        "Patient Name: Mohan Iyer\n"
        "Email: mohan@example.com\n"
        "SpO2 94%, Metformin 500mg BD."
    )
    sanitized_text = sanitize_referral_text(raw_input).sanitized_text

    OpenRouterExtractionProvider().extract(sanitized_text)

    call_args = mock_client.chat.completions.create.call_args[1]
    messages = call_args["messages"]
    user_message = next(m["content"] for m in messages if m["role"] == "user")

    assert "Mohan Iyer" not in user_message
    assert "mohan@example.com" not in user_message
    assert "[PATIENT_NAME]" in user_message
    assert "[EMAIL]" in user_message
    assert "SpO2 94%" in user_message
    assert "Metformin 500mg BD" in user_message


@patch("app.services.extraction_providers.OpenAI")
def test_privacy_guard_executes_before_provider_network_call(mock_openai_class):
    unsafe_payload = "Patient Name: Boundary Bypass\nBP 140/90"

    with pytest.raises(ValueError) as excinfo:
        OpenRouterExtractionProvider().extract(unsafe_payload)

    mock_openai_class.assert_not_called()
    assert "Boundary Bypass" not in str(excinfo.value)
    assert "privacy boundary" in str(excinfo.value).lower()


@patch("app.services.extractor.get_extraction_provider")
def test_external_llm_disabled_prevents_provider_construction(mock_get_provider, monkeypatch):
    monkeypatch.setenv("ENABLE_EXTERNAL_LLM", "false")

    with pytest.raises(ValueError) as excinfo:
        extract_clinical_fields("Patient Name: No Provider\nBP 140/90")

    mock_get_provider.assert_not_called()
    assert "disabled" in str(excinfo.value).lower()
    assert "manual intake" in str(excinfo.value).lower()
    assert "No Provider" not in str(excinfo.value)


@patch("app.services.extraction_providers.OpenAI")
def test_provider_abstraction_error_remains_generic(mock_openai_class, monkeypatch, caplog):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-12345")
    monkeypatch.setattr("app.services.extraction_providers.INITIAL_BACKOFF", 0)

    marker = "SYNTHETIC_PRIVATE_MARKER_456"
    mock_client = MagicMock()
    mock_openai_class.return_value = mock_client
    mock_client.chat.completions.create.side_effect = RuntimeError(f"provider body {marker}")

    with pytest.raises(ValueError) as excinfo:
        OpenRouterExtractionProvider().extract("Referred for chest pain. BP 140/90.")

    assert marker not in str(excinfo.value)
    assert marker not in caplog.text
    assert "Provider request failed with a privacy-safe error." in str(excinfo.value)


@patch("app.services.extraction_providers.OpenAI")
def test_provider_abstraction_preserves_clinical_content(mock_openai_class, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-12345")

    mock_client = MagicMock()
    mock_openai_class.return_value = mock_client
    _mock_valid_extraction_response(mock_client)

    raw_input = (
        "Patient Name: Clinical Boundary\n"
        "Phone: +91 98220 11234\n"
        "BP 140/90\n"
        "SpO2 94%\n"
        "Metformin 500mg BD\n"
        "Penicillin allergy"
    )
    sanitized_text = sanitize_referral_text(raw_input).sanitized_text

    OpenRouterExtractionProvider().extract(sanitized_text)

    call_args = mock_client.chat.completions.create.call_args[1]
    messages = call_args["messages"]
    user_message = next(m["content"] for m in messages if m["role"] == "user")

    assert "Clinical Boundary" not in user_message
    assert "+91 98220 11234" not in user_message
    assert "BP 140/90" in user_message
    assert "SpO2 94%" in user_message
    assert "Metformin 500mg BD" in user_message
    assert "Penicillin allergy" in user_message


@patch("app.services.extraction_providers.OpenAI")
def test_provider_abstraction_returns_extracted_referral_shape(mock_openai_class, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-12345")

    mock_client = MagicMock()
    mock_openai_class.return_value = mock_client
    _mock_valid_extraction_response(mock_client)

    result = OpenRouterExtractionProvider().extract("58F with chest pain. BP 140/90.")

    assert isinstance(result, ExtractedReferral)
    assert result.patient.patient_age == 58
    assert result.patient.patient_sex == "female"
    assert result.background.medications == ["Metformin 500mg BD"]
    assert result.assessment.vitals.blood_pressure == "140/90"
