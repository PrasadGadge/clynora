"""
Phase 2E — Evidence-Anchored SBAR Handover tests.

Deterministic, offline coverage for:
- SbarEvidenceSet / SbarClaimAnchor schema validation and safe reads
- Anchor state mapping: supported / conflicting / unsupported /
  unavailable / manual_entry / not_documented
- Item-level list provenance (partial support never inflates the list)
- sbar_sha256 drift detection vs. clinician-edited handover text
- API integration: preview, create, analysis-token round-trip, manual and
  demo paths — anchors always computed server-side, never from the browser
- Legacy records without anchors remain readable
"""

import hashlib
import json
import tempfile

import pytest
from pydantic import ValidationError
from starlette.testclient import TestClient

from app import db
from app.auth import create_token
from app.main import app
from app.schemas.referral import (
    Assessment,
    Background,
    EvidenceSpan,
    ExtractedReferral,
    FieldEvidence,
    ItemEvidence,
    PatientDemographics,
    Recommendation,
    Situation,
    SourceEvidence,
    SbarClaimAnchor,
    SbarEvidenceSet,
    ValidationResult,
    Vitals,
)
from app.services.handover import generate_handover
from app.services.provenance import generate_evidence_v2
from app.services.privacy import sanitize_referral_text
from app.services.sbar_anchor import build_sbar_evidence
from tests import stub_telemetry


def _extracted(**overrides):
    base = dict(
        patient=PatientDemographics(patient_age=62, patient_sex="female"),
        situation=Situation(reason_for_referral="exertional chest pain"),
        background=Background(history="hypertension", medications=["Metformin"], allergies=[]),
        assessment=Assessment(
            vitals=Vitals(blood_pressure="140/90"),
            investigations=["ECG"],
            imaging=[],
        ),
        recommendation=Recommendation(referred_to="Cardiology"),
    )
    base.update(overrides)
    return ExtractedReferral(**base)


def _span(excerpt="chest pain", start=0, end=10):
    return EvidenceSpan(
        source_id="referral_source",
        source_hash="abc123",
        source_representation="sanitized_referral_v1",
        start=start,
        end=end,
        excerpt=excerpt,
        match_method="exact",
    )


def _field(field_path, value, supporting=None, conflicting=None, reason=None, items=None):
    return FieldEvidence(
        field_path=field_path,
        extracted_value=value,
        supporting=supporting or [],
        conflicting=conflicting or [],
        unavailable_reason=reason,
        items=items,
        extraction_method="provider_llm",
        provider="openrouter",
        model="test/model",
        extraction_version="extraction-v1",
    )


def _evidence_for(extracted, raw_text, method="provider_llm", provider="openrouter", model="test/model"):
    san = sanitize_referral_text(raw_text)
    return generate_evidence_v2(
        san.sanitized_text, extracted,
        extraction_method=method, provider=provider, model=model,
        raw_text_for_mask_check=raw_text,
    )


def _anchors(extracted, evidence, method="provider_llm"):
    sbar = generate_handover(extracted, ValidationResult())
    return build_sbar_evidence(extracted, evidence, sbar, extraction_method=method), sbar


def _by_id(anchor_set, claim_id):
    return next(a for a in anchor_set.anchors if a.claim_id == claim_id)


# ==============================================================================
# Schema & compatibility
# ==============================================================================

def test_anchor_schema_validation():
    anchor = SbarClaimAnchor(
        claim_id="sbar.situation.reason", section="situation",
        field_key="situation.reason_for_referral", statement="chest pain",
        evidence_state="supported",
    )
    assert anchor.item_index is None
    with pytest.raises(ValidationError):
        SbarClaimAnchor(
            claim_id="x", section="situation", field_key="k",
            statement="s", evidence_state="verified_by_ai",  # not a real state
        )


def test_legacy_record_without_anchors_reads():
    """ReferralRecord with sbar_evidence=None (all pre-2E records) is valid."""
    record = __import__("app.schemas.referral", fromlist=["ReferralRecord"]).ReferralRecord(
        referral_id="CLB-LEGACY",
        raw_text="old referral",
        extracted=_extracted(),
        validation=ValidationResult(),
        sbar="old sbar",
        sbar_evidence=None,
    )
    assert record.sbar_evidence is None
    # Round-trip serialization keeps the field absent-safe.
    assert "sbar_evidence" in record.model_dump()


def test_invalid_anchor_payload_fails_safely():
    with pytest.raises(ValidationError):
        SbarEvidenceSet.model_validate({"sbar_sha256": "x", "anchors": [{"claim_id": 1}]})


# ==============================================================================
# Anchor state mapping
# ==============================================================================

def test_supported_statement_links_field_evidence():
    extracted = _extracted()
    raw = "62F with exertional chest pain. Hx hypertension. Medications: Metformin. BP 140/90. ECG. Refer to Cardiology."
    evidence = _evidence_for(extracted, raw)
    anchors, _ = _anchors(extracted, evidence)

    reason = _by_id(anchors, "sbar.situation.reason")
    assert reason.evidence_state == "supported"
    assert reason.field_key == "situation.reason_for_referral"
    # Anchor carries no duplicated excerpt — resolution goes through field_key.
    assert not hasattr(reason, "excerpt")
    assert reason.extraction_method == "provider_llm"
    assert reason.provider == "openrouter"

    bp = _by_id(anchors, "sbar.assessment.vitals.blood_pressure")
    assert bp.evidence_state == "supported"


def test_conflicting_mentions_preserved_not_resolved():
    extracted = _extracted(situation=Situation(
        reason_for_referral="chest pain", urgency_documented="urgent"))
    # Two mentions of 'urgent': one negated, one plain → conflicting spans.
    raw = ("Patient has chest pain. Urgency is not urgent per triage note. "
           "Later marked urgent for cardiology review.")
    evidence = _evidence_for(extracted, raw)
    fe = evidence.get("situation.urgency_documented")
    assert fe is not None
    anchors, _ = _anchors(extracted, evidence)
    urgency = _by_id(anchors, "sbar.situation.urgency")
    # State must reflect whatever evidence V2 decided — conflicting or
    # supported — but never silently collapse a conflict into support.
    if fe.conflicting:
        assert urgency.evidence_state == "conflicting"
    else:
        assert urgency.evidence_state in {"supported", "unsupported", "unavailable"}


def test_unsupported_value_not_presented_as_supported():
    extracted = _extracted()
    # Source text contains nothing about the extracted values.
    evidence = _evidence_for(extracted, "Completely unrelated administrative note.")
    anchors, _ = _anchors(extracted, evidence)
    reason = _by_id(anchors, "sbar.situation.reason")
    assert reason.evidence_state in {"unsupported", "unavailable"}
    assert reason.evidence_state != "supported"


def test_missing_value_is_not_documented_never_negative_claim():
    extracted = _extracted(
        background=Background(history=None, medications=[], allergies=[]),
        assessment=Assessment(vitals=Vitals(), investigations=[], imaging=[]),
    )
    evidence = _evidence_for(extracted, "Some referral text.")
    anchors, _ = _anchors(extracted, evidence)
    for claim_id in (
        "sbar.background.medications", "sbar.background.allergies",
        "sbar.assessment.investigations", "sbar.assessment.imaging",
        "sbar.assessment.diagnosis",
    ):
        anchor = _by_id(anchors, claim_id)
        assert anchor.evidence_state == "not_documented"
        assert anchor.statement == "Not documented" or anchor.unavailable_reason is None


def test_manual_entry_origin_labelled_truthfully():
    extracted = _extracted()
    raw = "Manual intake narrative containing values."
    evidence = _evidence_for(extracted, raw, method="manual_entry")
    anchors, _ = _anchors(extracted, evidence, method="manual_entry")
    reason = _by_id(anchors, "sbar.situation.reason")
    assert reason.evidence_state == "manual_entry"
    assert reason.extraction_method == "manual_entry"


def test_unavailable_reason_propagates():
    extracted = _extracted()
    evidence = {
        "situation.reason_for_referral": _field(
            "situation.reason_for_referral", "chest pain",
            reason="masked_identifier",
        ),
    }
    anchors, _ = _anchors(extracted, evidence)
    reason = _by_id(anchors, "sbar.situation.reason")
    assert reason.evidence_state == "unavailable"
    assert reason.unavailable_reason == "masked_identifier"


# ==============================================================================
# Item-level list provenance
# ==============================================================================

def test_partially_supported_list_items_distinguished():
    extracted = _extracted(
        background=Background(medications=["Metformin", "Unobtainium"]),
    )
    evidence = {
        "background.medications": _field(
            "background.medications", ["Metformin", "Unobtainium"],
            supporting=[_span("Metformin")],
            items=[
                ItemEvidence(value="Metformin", supporting=[_span("Metformin")]),
                ItemEvidence(value="Unobtainium", unavailable_reason="no_match"),
            ],
        ),
    }
    anchors, _ = _anchors(extracted, evidence)
    med0 = _by_id(anchors, "sbar.background.medications[0]")
    med1 = _by_id(anchors, "sbar.background.medications[1]")
    assert med0.evidence_state == "supported"
    assert med0.item_index == 0
    assert med1.evidence_state == "unsupported"
    assert med1.item_index == 1
    assert med1.item_value == "Unobtainium"
    # One supported item must not mark the whole list supported.
    list_level = [a for a in anchors.anchors if a.field_key == "background.medications"]
    assert all(a.item_index is not None for a in list_level)


def test_list_without_item_detail_uses_field_level():
    extracted = _extracted(background=Background(medications=["Metformin"]))
    evidence = {
        "background.medications": _field(
            "background.medications", ["Metformin"], supporting=[_span("Metformin")],
        ),
    }
    anchors, _ = _anchors(extracted, evidence)
    med = _by_id(anchors, "sbar.background.medications")
    assert med.evidence_state == "supported"
    assert med.item_index is None


def test_legacy_source_evidence_shape_handled():
    extracted = _extracted()
    evidence = {
        "situation.reason_for_referral": SourceEvidence(
            field_name="situation.reason_for_referral",
            value="chest pain", source="chest pain noted",
        ),
    }
    anchors, _ = _anchors(extracted, evidence)
    reason = _by_id(anchors, "sbar.situation.reason")
    assert reason.evidence_state == "supported"

    evidence["situation.reason_for_referral"] = SourceEvidence(
        field_name="situation.reason_for_referral", value="x", source=None,
    )
    anchors2, _ = _anchors(extracted, evidence)
    assert _by_id(anchors2, "sbar.situation.reason").evidence_state == "unsupported"


# ==============================================================================
# Hash / drift
# ==============================================================================

def test_sbar_sha256_matches_generated_text_and_detects_edits():
    extracted = _extracted()
    evidence = _evidence_for(extracted, "62F chest pain. Refer to Cardiology.")
    anchors, sbar = _anchors(extracted, evidence)
    assert anchors.sbar_sha256 == hashlib.sha256(sbar.encode("utf-8")).hexdigest()
    # A clinician-edited handover produces a different hash → drift visible.
    edited = sbar + "\nClinician note: verified by Dr X."
    assert hashlib.sha256(edited.encode("utf-8")).hexdigest() != anchors.sbar_sha256


# ==============================================================================
# API integration
# ==============================================================================

@pytest.fixture
def api_client(monkeypatch):
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        temp_path = f.name
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{temp_path}")
    monkeypatch.setenv("CLINBRIDGE_ENVIRONMENT", "test")
    monkeypatch.setenv("CLINBRIDGE_DEMO_PASSWORD", "ClinBridgeDemo#2026")
    db.init_db()
    with TestClient(app) as client:
        yield client


def _headers(username="dr.deshmukh", role="referring_clinician"):
    return {"Authorization": f"Bearer {create_token(username, role)}"}


def _stub_extract(_text):
    return _extracted(), stub_telemetry()


def test_preview_and_create_include_server_computed_anchors(api_client, monkeypatch):
    from app.api import referrals as referral_api

    monkeypatch.setattr(
        referral_api, "extract_clinical_fields_with_telemetry", _stub_extract
    )
    raw = "62-year-old female with exertional chest pain. Refer to cardiology."

    preview = api_client.post("/api/referrals/preview", json={"raw_text": raw}, headers=_headers())
    assert preview.status_code == 200, preview.text
    pbody = preview.json()
    assert pbody["sbar_evidence"] is not None
    assert pbody["sbar_evidence"]["anchors"]
    assert pbody["sbar_evidence"]["sbar_sha256"] == hashlib.sha256(
        pbody["sbar"].encode("utf-8")
    ).hexdigest()

    # Token path: anchors survive the server-held analysis round-trip.
    created = api_client.post(
        "/api/referrals",
        json={"raw_text": raw, "analysis_token": pbody["analysis_token"]},
        headers=_headers(),
    )
    assert created.status_code == 200, created.text
    record = created.json()
    assert record["sbar_evidence"] is not None
    assert record["sbar_evidence"]["sbar_sha256"] == pbody["sbar_evidence"]["sbar_sha256"]
    states = {a["evidence_state"] for a in record["sbar_evidence"]["anchors"]}
    assert "not_documented" in states  # blank fields stay honest

    # Persisted record reads anchors back through the DB layer.
    fetched = api_client.get(f"/api/referrals/{record['referral_id']}", headers=_headers())
    assert fetched.status_code == 200
    assert fetched.json()["sbar_evidence"]["anchors"]


def test_browser_cannot_forge_anchors(api_client, monkeypatch):
    from app.api import referrals as referral_api

    monkeypatch.setattr(
        referral_api, "extract_clinical_fields_with_telemetry", _stub_extract
    )
    forged = {
        "sbar_sha256": "0" * 64,
        "anchors": [{
            "claim_id": "sbar.forged", "section": "situation",
            "field_key": "situation.reason_for_referral",
            "statement": "forged", "evidence_state": "supported",
        }],
    }
    resp = api_client.post(
        "/api/referrals",
        json={
            "raw_text": "62-year-old female with chest pain. Refer to cardiology.",
            "sbar_evidence": forged,
        },
        headers=_headers(),
    )
    assert resp.status_code == 200, resp.text
    anchors = resp.json()["sbar_evidence"]["anchors"]
    assert all(a["claim_id"] != "sbar.forged" for a in anchors)
    # Server-computed hash is real, not the forged zero hash.
    assert resp.json()["sbar_evidence"]["sbar_sha256"] != "0" * 64


def test_manual_referral_anchors_label_manual_entry(api_client):
    resp = api_client.post(
        "/api/referrals/manual",
        json={"reason_for_referral": "Evaluation of persistent cough", "patient_age": 40},
        headers=_headers(),
    )
    assert resp.status_code == 200, resp.text
    anchors = resp.json()["sbar_evidence"]["anchors"]
    assert anchors
    states = {a["evidence_state"] for a in anchors}
    assert "manual_entry" in states
    # No anchor claims provider extraction for manual intake.
    assert all(a["provider"] in (None, "") for a in anchors if a["evidence_state"] == "manual_entry")


def test_demo_scenario_anchors_present(api_client):
    resp = api_client.get(
        "/api/demo/scenarios/clean-cardio/preview", headers=_headers("admin", "admin")
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["sbar_evidence"] is not None
    assert body["sbar_evidence"]["anchors"]
    methods = {a["extraction_method"] for a in body["sbar_evidence"]["anchors"]}
    assert methods == {"demo_scenario"}


def test_corrupt_anchor_data_reads_as_none(api_client, monkeypatch):
    """Invalid persisted sbar_evidence must not break referral reads."""
    from app.api import referrals as referral_api

    monkeypatch.setattr(
        referral_api, "extract_clinical_fields_with_telemetry", _stub_extract
    )
    created = api_client.post(
        "/api/referrals",
        json={"raw_text": "62-year-old female with chest pain."},
        headers=_headers(),
    )
    rid = created.json()["referral_id"]

    # Corrupt the stored JSON payload directly.
    with db.get_connection() as conn:
        row = conn.execute("SELECT data FROM referrals WHERE referral_id = ?", (rid,)).fetchone()
        data = json.loads(row["data"])
        data["sbar_evidence"] = {"sbar_sha256": 12345, "anchors": "not-a-list"}
        conn.execute("UPDATE referrals SET data = ? WHERE referral_id = ?",
                     (json.dumps(data), rid))

    fetched = api_client.get(f"/api/referrals/{rid}", headers=_headers())
    assert fetched.status_code == 200
    assert fetched.json()["sbar_evidence"] is None


def test_approval_edit_does_not_forge_anchor_state(api_client, monkeypatch):
    """Clinician SBAR edits persist as text; anchors still describe the
    generated draft (hash drift is detectable, states are not rewritten)."""
    from app.api import referrals as referral_api

    monkeypatch.setattr(
        referral_api, "extract_clinical_fields_with_telemetry", _stub_extract
    )
    created = api_client.post(
        "/api/referrals",
        json={"raw_text": "62-year-old female with chest pain. Refer to cardiology."},
        headers=_headers(),
    )
    rid = created.json()["referral_id"]
    original_hash = created.json()["sbar_evidence"]["sbar_sha256"]

    edited = created.json()["sbar"] + "\nEdited by clinician."
    approved = api_client.post(
        f"/api/referrals/{rid}/approve",
        json={"edited_sbar": edited},
        headers=_headers(),
    )
    assert approved.status_code == 200, approved.text
    body = approved.json()
    assert body["status"] == "approved"
    assert body["sbar"] == edited
    # Anchors are unchanged — they describe the generated draft, and the
    # stored hash no longer matches the edited text (drift is detectable).
    assert body["sbar_evidence"]["sbar_sha256"] == original_hash
    assert hashlib.sha256(edited.encode("utf-8")).hexdigest() != original_hash
