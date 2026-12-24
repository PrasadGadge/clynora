"""
Phase 1D Coordination & Assignment Tests

Verifies:
- Persisted assignment history endpoint (`GET /api/referrals/{id}/assignments`).
- Server-side validation of clinician IDs and facility-clinician consistency.
- Authorization boundaries for assignment, reassignment, and assignment history.
- Denied mutations leave referral, version, and assignment records unchanged.
"""

import tempfile
import pytest
from starlette.testclient import TestClient

from app import db
from app.main import app
from app.auth import create_token


@pytest.fixture
def phase_d_client(monkeypatch):
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        temp_path = f.name

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{temp_path}")
    monkeypatch.setenv("CLINBRIDGE_ENVIRONMENT", "test")
    monkeypatch.setenv("CLINBRIDGE_DEMO_PASSWORD", "ClinBridgeDemo#2026")
    db.init_db()
    with TestClient(app) as client:
        yield client


def _create_manual_referral(client, token, **overrides):
    payload = {
        "patient_age": 61,
        "patient_sex": "female",
        "reason_for_referral": "Cardiology evaluation for recurrent palpitations",
        "target_clinic_id": "CLN-PUN-05",
        "destination_text": "Deccan Multi-Specialty Clinic",
        **overrides,
    }
    resp = client.post(
        "/api/referrals/manual",
        json=payload,
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    return resp.json()["referral_id"]


def test_assignment_history_and_reassignment_persistence(phase_d_client):
    referrer_token = create_token("dr.deshmukh", "referring_clinician")
    coordinator_token = create_token("coordinator1", "coordinator")
    receiver_token = create_token("dr.rao", "receiving_clinician")

    rid = _create_manual_referral(phase_d_client, referrer_token)

    # Coordinator assigns to DOC-PUN-08 (Dr. Vivek Rao at CLN-PUN-05)
    assign_1 = phase_d_client.post(
        f"/api/referrals/{rid}/assign",
        json={
            "target_clinic_id": "CLN-PUN-05",
            "assigned_clinician_id": "DOC-PUN-08",
            "notes": "Initial specialist assignment",
        },
        headers={"Authorization": f"Bearer {coordinator_token}"},
    )
    assert assign_1.status_code == 200
    assert assign_1.json()["assigned_to"] == "DOC-PUN-08"
    assert assign_1.json()["clinic_id"] == "CLN-PUN-05"

    # Assigned receiving clinician (dr.rao, clinician_id=DOC-PUN-08) can view referral & assignment history
    history_resp = phase_d_client.get(
        f"/api/referrals/{rid}/assignments",
        headers={"Authorization": f"Bearer {receiver_token}"},
    )
    assert history_resp.status_code == 200
    assignments = history_resp.json()
    assert len(assignments) >= 1
    assert assignments[-1]["assigned_clinician_id"] == "DOC-PUN-08"
    assert assignments[-1]["assignment_status"] == "assigned"

    # Reassign to another valid clinic/clinician
    assign_2 = phase_d_client.post(
        f"/api/referrals/{rid}/assign",
        json={
            "target_clinic_id": "CLN-PUN-01",
            "assigned_clinician_id": "DOC-PUN-01",
            "notes": "Reassigned to Kothrud cardiology",
        },
        headers={"Authorization": f"Bearer {coordinator_token}"},
    )
    assert assign_2.status_code == 200
    assert assign_2.json()["assigned_to"] == "DOC-PUN-01"
    assert assign_2.json()["clinic_id"] == "CLN-PUN-01"

    # Previous assignment is superseded, new one is assigned
    all_assignments = phase_d_client.get(
        f"/api/referrals/{rid}/assignments",
        headers={"Authorization": f"Bearer {coordinator_token}"},
    ).json()
    assert all_assignments[-2]["assignment_status"] == "superseded"
    assert all_assignments[-1]["assigned_clinician_id"] == "DOC-PUN-01"
    assert all_assignments[-1]["assignment_status"] == "assigned"


def test_invalid_clinician_and_cross_facility_assignment_rejected_without_mutation(phase_d_client):
    admin_token = create_token("admin", "admin")
    referrer_token = create_token("dr.deshmukh", "referring_clinician")
    rid = _create_manual_referral(phase_d_client, referrer_token)

    before_ref = phase_d_client.get(
        f"/api/referrals/{rid}",
        headers={"Authorization": f"Bearer {admin_token}"},
    ).json()
    before_versions = phase_d_client.get(
        f"/api/referrals/{rid}/versions",
        headers={"Authorization": f"Bearer {admin_token}"},
    ).json()

    # Invalid clinician ID -> 422
    bad_doc = phase_d_client.post(
        f"/api/referrals/{rid}/assign",
        json={"target_clinic_id": "CLN-PUN-05", "assigned_clinician_id": "DOC-NOPE-999"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert bad_doc.status_code == 422

    # Cross-facility mismatch: DOC-PUN-08 belongs to CLN-PUN-05, not CLN-PUN-01 -> 422
    cross_facility = phase_d_client.post(
        f"/api/referrals/{rid}/assign",
        json={"target_clinic_id": "CLN-PUN-01", "assigned_clinician_id": "DOC-PUN-08"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert cross_facility.status_code == 422

    after_ref = phase_d_client.get(
        f"/api/referrals/{rid}",
        headers={"Authorization": f"Bearer {admin_token}"},
    ).json()
    after_versions = phase_d_client.get(
        f"/api/referrals/{rid}/versions",
        headers={"Authorization": f"Bearer {admin_token}"},
    ).json()
    assert after_ref["assigned_to"] == before_ref["assigned_to"]
    assert after_ref["clinic_id"] == before_ref["clinic_id"]
    assert len(after_versions) == len(before_versions)


def test_unauthorized_assignment_and_history_access_denied(phase_d_client):
    referrer_token = create_token("dr.deshmukh", "referring_clinician")
    receiver_token = create_token("dr.rao", "receiving_clinician")
    coordinator_token = create_token("coordinator1", "coordinator")

    # Referral routed to CLN-PUN-05 (visible to dr.rao as unassigned facility referral)
    rid = _create_manual_referral(phase_d_client, referrer_token)

    # Receiving clinician cannot assign even when visible
    deny_assign = phase_d_client.post(
        f"/api/referrals/{rid}/assign",
        json={"target_clinic_id": "CLN-PUN-05", "assigned_clinician_id": "DOC-PUN-08"},
        headers={"Authorization": f"Bearer {receiver_token}"},
    )
    assert deny_assign.status_code == 403

    # Referral still unassigned
    ref = phase_d_client.get(
        f"/api/referrals/{rid}",
        headers={"Authorization": f"Bearer {coordinator_token}"},
    ).json()
    assert ref["assigned_to"] is None

    # Assign to DOC-PUN-01 (CLN-PUN-01), out of dr.rao's scope
    ok_assign = phase_d_client.post(
        f"/api/referrals/{rid}/assign",
        json={"target_clinic_id": "CLN-PUN-01", "assigned_clinician_id": "DOC-PUN-01"},
        headers={"Authorization": f"Bearer {coordinator_token}"},
    )
    assert ok_assign.status_code == 200

    # Out-of-scope receiving clinician cannot read assignment history
    deny_hist = phase_d_client.get(
        f"/api/referrals/{rid}/assignments",
        headers={"Authorization": f"Bearer {receiver_token}"},
    )
    assert deny_hist.status_code == 403
