"""
Phase C Tests: Clinical Intake, Workflow Realism & Routing Decoupling

Deterministic tests verifying:
- C.1 Decoupled database-driven authorization (no hardcoded substrings or usernames).
- C.2 Manual structured referral intake without LLM dependency.
- C.3 Dual-path convergence into the canonical ReferralRecord model and downstream workflow.
- C.4 Patient linking and unlinking with audit event tracking.
- C.5 Clinic / department routing and clinician assignment.
- C.6 Referral assignments tracking and historical preservation.
- C.8 Clinical safety invariants: missing != negative.
- C.9 Demo mode isolation (is_demo separation without RBAC bypass).
"""

import tempfile
import pytest
from starlette.testclient import TestClient

from app import db
from app.main import app
from app.auth import create_token
from app.schemas.referral import ExtractedReferral, ReferralRecord
from tests import stub_telemetry


@pytest.fixture
def phase_c_client(monkeypatch):
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        temp_path = f.name

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{temp_path}")
    monkeypatch.setenv("CLINBRIDGE_ENVIRONMENT", "test")
    monkeypatch.setenv("CLINBRIDGE_DEMO_PASSWORD", "ClinBridgeDemo#2026")
    db.init_db()
    with TestClient(app) as client:
        yield client


def test_manual_referral_creation(phase_c_client):
    """C.2: Create a referral manually with structured data without calling LLM."""
    token = create_token("dr.deshmukh", "referring_clinician")
    headers = {"Authorization": f"Bearer {token}"}

    payload = {
        "patient_age": 58,
        "patient_sex": "male",
        "reason_for_referral": "Suspected unstable angina",
        "urgency_documented": "urgent",
        "clinical_history": "Hypertension for 5 years, smoker",
        "medications": ["Amlodipine 5mg", "Aspirin 75mg"],
        "allergies": ["Sulfa"],
        "vitals": {
            "blood_pressure": "145/95",
            "heart_rate": "88",
            "spo2": "97%",
            "temperature": "98.6 F"
        },
        "investigations": ["ECG pending"],
        "diagnosis_documented": "Unstable angina",
        "destination_text": "Shivajinagar Heart Hospital",
        "referring_physician_contact": "+91 98220 11234"
    }

    resp = phase_c_client.post("/api/referrals/manual", json=payload, headers=headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["referral_id"].startswith("CLB-")
    assert data["status"] == "created"
    assert data["created_by"] == "dr.deshmukh"
    assert data["extracted"]["patient"]["patient_age"] == 58
    assert data["extracted"]["patient"]["patient_sex"] == "male"
    assert data["extracted"]["situation"]["reason_for_referral"] == "Suspected unstable angina"
    assert data["extracted"]["background"]["allergies"] == ["Sulfa"]
    assert data["extracted"]["assessment"]["vitals"]["blood_pressure"] == "145/95"
    assert "SBAR" in data["sbar"] or len(data["sbar"]) > 0

    # Verify audit events recorded
    events_resp = phase_c_client.get(f"/api/referrals/{data['referral_id']}/history", headers=headers)
    assert events_resp.status_code == 200
    events = events_resp.json()
    event_types = [e["event_type"] for e in events]
    assert "referral_created" in event_types
    assert "validation_completed" in event_types


def test_manual_preview_returns_validation_without_persisting(phase_c_client):
    token = create_token("dr.deshmukh", "referring_clinician")
    headers = {"Authorization": f"Bearer {token}"}
    before = db.list_all_referrals()
    response = phase_c_client.post("/api/referrals/manual/preview", json={
        "reason_for_referral": "Cardiology review",
        "allergies": [],
    }, headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["intake_source"] == "manual"
    assert body["validation"]["quality_score"] >= 0
    assert body["extracted"]["background"]["allergies"] == []
    assert len(db.list_all_referrals()) == len(before)
    assert body.get("referral_id") is None


def test_demo_preview_is_deterministic_and_does_not_write(phase_c_client, monkeypatch):
    from app.api import referrals as referral_api

    monkeypatch.setattr(referral_api, "extract_clinical_fields_with_telemetry", lambda _text: (_ for _ in ()).throw(AssertionError("demo preview must not call AI")))
    token = create_token("admin", "admin")
    headers = {"Authorization": f"Bearer {token}"}
    before = db.list_all_referrals()
    first = phase_c_client.get("/api/demo/scenarios/med-allergy/preview", headers=headers)
    second = phase_c_client.get("/api/demo/scenarios/med-allergy/preview", headers=headers)
    assert first.status_code == second.status_code == 200
    assert first.json()["ai_extraction_status"] == "not_used"
    assert first.json()["mode"] == "deterministic synthetic scenario"
    assert first.json()["privacy"]["processed_locally"] is True
    assert first.json()["privacy"]["external_transmission"] is False
    assert first.json()["validation"] == second.json()["validation"]
    assert first.json()["validation"]["potential_conflicts"]
    assert len(db.list_all_referrals()) == len(before)


def test_demo_preview_respects_demo_account_and_creation_role_policy(phase_c_client):
    from app.auth import hash_password
    db.create_user("preview.regular", hash_password("test-password"), "referring_clinician", "Regular User", is_demo=0)
    regular = create_token("preview.regular", "referring_clinician")
    response = phase_c_client.get(
        "/api/demo/scenarios/clean-cardio/preview",
        headers={"Authorization": f"Bearer {regular}"},
    )
    assert response.status_code == 403


def test_text_preview_uses_configured_extraction_without_persisting(phase_c_client, monkeypatch):
    from app.api import referrals as referral_api
    from app.schemas.referral import ExtractedReferral

    monkeypatch.setattr(referral_api, "extract_clinical_fields_with_telemetry", lambda _text: (ExtractedReferral(), stub_telemetry()))
    token = create_token("dr.deshmukh", "referring_clinician")
    headers = {"Authorization": f"Bearer {token}"}
    before = db.list_all_referrals()
    response = phase_c_client.post("/api/referrals/preview", json={"raw_text": "Synthetic referral note"}, headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["intake_source"] == "ai"
    assert response.json()["ai_extraction_status"] == "success"
    assert len(db.list_all_referrals()) == len(before)

    from app.auth import hash_password
    db.create_user("preview.coordinator", hash_password("test-password"), "coordinator", "Coordinator", is_demo=0)
    coordinator = create_token("preview.coordinator", "coordinator")
    denied = phase_c_client.post("/api/referrals/preview", json={"raw_text": "Synthetic note"}, headers={"Authorization": f"Bearer {coordinator}"})
    assert denied.status_code == 403

    receiving = create_token("dr.rao", "receiving_clinician")
    response = phase_c_client.get(
        "/api/demo/scenarios/clean-cardio/preview",
        headers={"Authorization": f"Bearer {receiving}"},
    )
    assert response.status_code == 403


def test_manual_referral_missing_optional_vs_critical_fields(phase_c_client):
    """C.8: Missing fields must adhere to clinical safety: missing != negative."""
    token = create_token("dr.deshmukh", "referring_clinician")
    headers = {"Authorization": f"Bearer {token}"}

    # Only provide reason, leaving vitals and allergies empty
    payload = {
        "reason_for_referral": "Evaluation of chronic cough"
    }

    resp = phase_c_client.post("/api/referrals/manual", json=payload, headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    # Missing allergies must be empty list, NOT fabricated "No known allergies"
    assert data["extracted"]["background"]["allergies"] == []
    # Missing vitals should be empty/None
    assert data["extracted"]["assessment"]["vitals"]["blood_pressure"] is None
    # Quality score should reflect missing info
    assert data["validation"]["quality_score"] < 80
    assert "patient_age" in data["validation"]["missing_fields"]
    assert "vitals" in data["validation"]["missing_fields"]


def test_patient_linking_and_unlinking(phase_c_client):
    """C.4: Patient linking and unlinking with audit event preservation."""
    token = create_token("admin", "admin")
    headers = {"Authorization": f"Bearer {token}"}

    # Create patient
    pat_resp = phase_c_client.post("/api/patients", json={
        "name": "Ramesh Kulkarni",
        "age": 62,
        "sex": "male",
        "phone": "+91 98220 55667",
        "address": "Kothrud, Pune",
        "medical_history": "CAD post PTCA",
        "allergies": "None"
    }, headers=headers)
    assert pat_resp.status_code == 200
    patient_id = pat_resp.json()["id"]

    # Create manual referral unlinked
    ref_resp = phase_c_client.post("/api/referrals/manual", json={
        "reason_for_referral": "Followup cardiology"
    }, headers=headers)
    assert ref_resp.status_code == 200
    referral_id = ref_resp.json()["referral_id"]
    assert ref_resp.json().get("patient_id") is None

    # Link patient
    link_resp = phase_c_client.post(f"/api/referrals/{referral_id}/link-patient", json={
        "patient_id": patient_id
    }, headers=headers)
    assert link_resp.status_code == 200
    assert link_resp.json()["patient_id"] == patient_id

    # Verify link audit event
    hist_resp = phase_c_client.get(f"/api/referrals/{referral_id}/history", headers=headers)
    events = [e["event_type"] for e in hist_resp.json()]
    assert "patient_linked" in events

    # Unlink patient
    unlink_resp = phase_c_client.post(f"/api/referrals/{referral_id}/unlink-patient", headers=headers)
    assert unlink_resp.status_code == 200
    assert unlink_resp.json()["patient_id"] is None

    # Verify unlink audit event
    hist_resp2 = phase_c_client.get(f"/api/referrals/{referral_id}/history", headers=headers)
    events2 = [e["event_type"] for e in hist_resp2.json()]
    assert "patient_unlinked" in events2


def test_referral_assignment_routing_and_audit(phase_c_client):
    """C.5, C.6: Database-driven assignment routing and audit trail."""
    admin_token = create_token("admin", "admin")
    headers = {"Authorization": f"Bearer {admin_token}"}

    # Create manual referral
    ref_resp = phase_c_client.post("/api/referrals/manual", json={
        "reason_for_referral": "Diabetic nephropathy triage"
    }, headers=headers)
    referral_id = ref_resp.json()["referral_id"]

    # Assign to Dr. Vivek Rao
    assign_resp = phase_c_client.post(f"/api/referrals/{referral_id}/assign", json={
        "target_clinic_id": "clinic-1",
        "target_department_id": "dept-cardio",
        "assigned_clinician_id": "dr.rao",
        "notes": "Urgent review requested by triage nurse"
    }, headers=headers)
    assert assign_resp.status_code == 200
    assert assign_resp.json()["assigned_to"] == "dr.rao"
    assert assign_resp.json()["clinic_id"] == "clinic-1"

    # Verify audit event recorded
    hist_resp = phase_c_client.get(f"/api/referrals/{referral_id}/history", headers=headers)
    events = [e["event_type"] for e in hist_resp.json()]
    assert "assignment_changed" in events

    # Verify assignment record in database
    assignments = db.list_referral_assignments(referral_id)
    assert len(assignments) >= 1
    assert assignments[-1]["assigned_clinician_id"] == "dr.rao"
    assert assignments[-1]["notes"] == "Urgent review requested by triage nurse"


def test_authorization_decoupling_rbac_enforcement(phase_c_client):
    """
    C.1: Proves decoupled authorization:
    - Legitimate assigned clinician can view referral.
    - Creator clinician can view referral.
    - Unauthorized receiving clinician cannot view referral once assigned to someone else.
    - Username or substring alone ('rao', 'cardio') cannot grant access.
    """
    from app.auth import hash_password

    # Create unauthorized receiving clinician dr.other
    with db.get_connection() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO users (username, password_hash, role, full_name, is_active) VALUES (?, ?, ?, ?, ?)",
            ("dr.other", hash_password("ClinBridgeDemo#2026"), "receiving_clinician", "Dr. Other Clinician", 1),
        )

    creator_token = create_token("dr.deshmukh", "referring_clinician")
    assigned_token = create_token("dr.rao", "receiving_clinician")
    unauthorized_token = create_token("dr.other", "receiving_clinician")

    # dr.deshmukh creates referral assigned to dr.rao
    ref_resp = phase_c_client.post("/api/referrals/manual", json={
        "reason_for_referral": "Severe mitral stenosis",
        "destination_text": "Shivajinagar cardiology clinic for dr.rao",
        "assigned_clinician_id": "dr.rao"
    }, headers={"Authorization": f"Bearer {creator_token}"})
    assert ref_resp.status_code == 200
    referral_id = ref_resp.json()["referral_id"]

    # 1. Creator (dr.deshmukh) CAN view
    c_resp = phase_c_client.get(f"/api/referrals/{referral_id}", headers={"Authorization": f"Bearer {creator_token}"})
    assert c_resp.status_code == 200

    # 2. Legitimate assigned clinician (dr.rao) CAN view
    a_resp = phase_c_client.get(f"/api/referrals/{referral_id}", headers={"Authorization": f"Bearer {assigned_token}"})
    assert a_resp.status_code == 200

    # 3. Unauthorized clinician (dr.other) CANNOT view (gets 403)
    u_resp = phase_c_client.get(f"/api/referrals/{referral_id}", headers={"Authorization": f"Bearer {unauthorized_token}"})
    assert u_resp.status_code == 403


def test_manual_referral_follows_standard_lifecycle(phase_c_client):
    """C.13: Manually created referral converges into the exact same workflow state machine."""
    creator_token = create_token("dr.deshmukh", "referring_clinician")
    admin_token = create_token("admin", "admin")

    # Create manual referral
    ref_resp = phase_c_client.post("/api/referrals/manual", json={
        "reason_for_referral": "Cardiac murmur workup"
    }, headers={"Authorization": f"Bearer {creator_token}"})
    assert ref_resp.status_code == 200
    referral_id = ref_resp.json()["referral_id"]
    assert ref_resp.json()["status"] == "created"

    # Review
    rev_resp = phase_c_client.post(f"/api/referrals/{referral_id}/reviewed", headers={"Authorization": f"Bearer {creator_token}"})
    assert rev_resp.status_code == 200
    assert rev_resp.json()["status"] == "reviewed"

    # Approve
    app_resp = phase_c_client.post(f"/api/referrals/{referral_id}/approve", json={"edited_sbar": None}, headers={"Authorization": f"Bearer {creator_token}"})
    assert app_resp.status_code == 200
    assert app_resp.json()["status"] == "approved"

    # Send
    send_resp = phase_c_client.post(f"/api/referrals/{referral_id}/send", headers={"Authorization": f"Bearer {creator_token}"})
    assert send_resp.status_code == 200
    assert send_resp.json()["status"] == "sent"

    # Acknowledge (receiving side)
    ack_token = create_token("dr.rao", "receiving_clinician")
    # First assign to dr.rao so dr.rao can view/acknowledge
    phase_c_client.post(f"/api/referrals/{referral_id}/assign", json={"assigned_clinician_id": "dr.rao"}, headers={"Authorization": f"Bearer {admin_token}"})

    ack_resp = phase_c_client.post(f"/api/referrals/{referral_id}/acknowledge", headers={"Authorization": f"Bearer {ack_token}"})
    assert ack_resp.status_code == 200
    assert ack_resp.json()["status"] == "acknowledged"

    # Close
    close_resp = phase_c_client.post(f"/api/referrals/{referral_id}/close", headers={"Authorization": f"Bearer {ack_token}"})
    assert close_resp.status_code == 200
    assert close_resp.json()["status"] == "closed"

