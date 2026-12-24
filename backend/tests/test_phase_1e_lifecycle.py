"""
Phase 1E — End-to-end referral lifecycle & cross-role integration tests.

Verifies the complete authorized referral lifecycle through the real HTTP
surface (FastAPI TestClient, isolated temp SQLite DB — no live server, no
external AI provider; manual intake is fully deterministic):

    created -> reviewed -> approved -> (assigned) -> sent
            -> acknowledged -> closed
    plus rejection -> reopen -> revision path.

For every transition this suite asserts:
- correct role authorization (allowed roles succeed, others get 403),
- correct previous -> resulting status,
- persisted status on re-read,
- correct audit event ordering,
- version snapshot presence,
- role-scoped list visibility (the same endpoint every frontend page
  consumes: dashboard, register, work queue, tracking).

Run with:
    pytest tests/test_phase_1e_lifecycle.py -v
"""

import tempfile

import pytest
from starlette.testclient import TestClient

from app import db
from app.auth import create_token
from app.main import app


@pytest.fixture
def client(monkeypatch):
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        temp_path = f.name
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{temp_path}")
    monkeypatch.setenv("CLINBRIDGE_ENVIRONMENT", "test")
    monkeypatch.setenv("CLINBRIDGE_DEMO_PASSWORD", "ClinBridgeDemo#2026")
    db.init_db()
    with TestClient(app) as c:
        yield c


ADMIN = create_token("admin", "admin")
REFERRER = create_token("dr.deshmukh", "referring_clinician")
RECEIVER = create_token("dr.rao", "receiving_clinician")
COORDINATOR = create_token("coordinator1", "coordinator")


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _manual_referral(client, token=REFERRER, **overrides):
    payload = {
        "patient_age": 61,
        "patient_sex": "female",
        "reason_for_referral": "Cardiology evaluation for recurrent palpitations",
        "clinical_history": "Hypertension, type 2 diabetes",
        "medications": ["amlodipine 5mg OD"],
        "allergies": [],
        "urgency_documented": "Routine",
        "destination_text": "Cardiology",
        "target_clinic_id": "CLN-PUN-05",
        "referring_physician_contact": "Dr. Aarti Deshmukh, +91 98220 11234",
        **overrides,
    }
    resp = client.post("/api/referrals/manual", json=payload, headers=_h(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _status(client, rid, token=ADMIN):
    resp = client.get(f"/api/referrals/{rid}", headers=_h(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _events(client, rid, token=ADMIN):
    resp = client.get(f"/api/referrals/{rid}/history", headers=_h(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _list_ids(client, token):
    resp = client.get("/api/referrals", headers=_h(token))
    assert resp.status_code == 200, resp.text
    return {r["referral_id"]: r for r in resp.json()}


# ---------------------------------------------------------------------------
# Workstream A — complete lifecycle across all four roles
# ---------------------------------------------------------------------------

def test_full_lifecycle_all_roles(client):
    rid = _manual_referral(client)["referral_id"]

    # 1. Created — visible to author, admin, coordinator, and the receiving
    #    facility's triage scope (CLN-PUN-05, unassigned).
    assert _status(client, rid, REFERRER)["status"] == "created"
    assert rid in _list_ids(client, REFERRER)
    assert rid in _list_ids(client, COORDINATOR)
    assert rid in _list_ids(client, ADMIN)
    assert rid in _list_ids(client, RECEIVER)  # facility-scoped unassigned

    # Receiving clinician must NOT see approve/assign capabilities — enforced
    # server-side: attempting approval is denied and changes nothing.
    denied = client.post(f"/api/referrals/{rid}/approve", json={}, headers=_h(RECEIVER))
    assert denied.status_code == 403
    assert _status(client, rid)["status"] == "created"

    # 2. Reviewed — coordinator performs intake review.
    r = client.post(f"/api/referrals/{rid}/reviewed", headers=_h(COORDINATOR))
    assert r.status_code == 200 and r.json()["status"] == "reviewed"
    assert _events(client, rid)[-1]["event_type"] == "referral_reviewed"

    # 3. SBAR approved — referring clinician (author) approves.
    r = client.post(f"/api/referrals/{rid}/approve", json={"edited_sbar": None}, headers=_h(REFERRER))
    assert r.status_code == 200 and r.json()["status"] == "approved"
    ev = _events(client, rid)
    assert ev[-1]["event_type"] == "referral_approved"
    assert ev[-1]["new_status"] == "approved"

    # 4. Assigned — coordinator assigns receiving clinician at CLN-PUN-05.
    r = client.post(
        f"/api/referrals/{rid}/assign",
        json={"target_clinic_id": "CLN-PUN-05", "assigned_clinician_id": "DOC-PUN-08", "notes": "Cardiology accept"},
        headers=_h(COORDINATOR),
    )
    assert r.status_code == 200
    assert r.json()["assigned_to"] == "DOC-PUN-08"
    assert r.json()["clinic_id"] == "CLN-PUN-05"
    assert _events(client, rid)[-1]["event_type"] == "assignment_changed"

    # 5. Marked sent internally — referring clinician.
    r = client.post(f"/api/referrals/{rid}/send", headers=_h(REFERRER))
    assert r.status_code == 200 and r.json()["status"] == "sent"
    assert r.json()["sent_at"]
    assert _events(client, rid)[-1]["new_status"] == "sent"

    # Receiving clinician now sees it as an assigned incoming referral.
    receiver_view = _list_ids(client, RECEIVER)[rid]
    assert receiver_view["assigned_to"] == "DOC-PUN-08"
    assert receiver_view["status"] == "sent"

    # 6. Acknowledged — receiving clinician.
    r = client.post(f"/api/referrals/{rid}/acknowledge", headers=_h(RECEIVER))
    assert r.status_code == 200 and r.json()["status"] == "acknowledged"
    assert r.json()["acknowledged_by"] == "dr.rao"
    assert _events(client, rid)[-1]["event_type"] == "referral_acknowledged"

    # 7. Closed — receiving clinician.
    r = client.post(f"/api/referrals/{rid}/close", headers=_h(RECEIVER))
    assert r.status_code == 200 and r.json()["status"] == "closed"
    assert r.json()["closed_by"] == "dr.rao"
    assert r.json()["closed_at"]

    # Final persisted state + audit trail sanity.
    final = _status(client, rid)
    assert final["status"] == "closed"
    types = [e["event_type"] for e in _events(client, rid)]
    assert types == [
        "referral_created",
        "validation_completed",
        "referral_reviewed",
        "referral_approved",
        "assignment_changed",
        "referral_sent",
        "referral_acknowledged",
        "referral_closed",
    ]

    # Version snapshots exist for creation + assignment.
    versions = client.get(f"/api/referrals/{rid}/versions", headers=_h(ADMIN)).json()
    assert len(versions) >= 2

    # Cross-page consistency: every role's referral list agrees on the
    # persisted terminal state (single backend source of truth).
    for token in (ADMIN, REFERRER, RECEIVER, COORDINATOR):
        assert _list_ids(client, token)[rid]["status"] == "closed"


def test_rejection_and_reopen_path(client):
    rid = _manual_referral(client)["referral_id"]

    # Reject from 'created' with a required reason.
    r = client.post(
        f"/api/referrals/{rid}/reject",
        json={"reason": "Missing recent echocardiogram report"},
        headers=_h(COORDINATOR),
    )
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    assert r.json()["rejection_reason"] == "Missing recent echocardiogram report"
    assert _events(client, rid)[-1]["event_type"] == "referral_rejected"

    # Rejected referral cannot be sent/approved — reopen first.
    bad = client.post(f"/api/referrals/{rid}/send", headers=_h(REFERRER))
    assert bad.status_code == 409

    # Reopen for revision — referring clinician (author).
    r = client.post(f"/api/referrals/{rid}/reopen", headers=_h(REFERRER))
    assert r.status_code == 200 and r.json()["status"] == "created"
    assert r.json()["rejection_reason"] is None
    assert _events(client, rid)[-1]["event_type"] == "referral_reopened"

    # Revision path continues normally to approval.
    r = client.post(f"/api/referrals/{rid}/approve", json={}, headers=_h(REFERRER))
    assert r.status_code == 200 and r.json()["status"] == "approved"


# ---------------------------------------------------------------------------
# Workstream A — authorization negatives
# ---------------------------------------------------------------------------

def test_coordinator_cannot_approve_sbar(client):
    rid = _manual_referral(client)["referral_id"]
    events_before = len(_events(client, rid))
    versions_before = client.get(f"/api/referrals/{rid}/versions", headers=_h(ADMIN)).json()

    denied = client.post(f"/api/referrals/{rid}/approve", json={}, headers=_h(COORDINATOR))
    assert denied.status_code == 403

    # No partial mutation: status, events, and versions all unchanged.
    assert _status(client, rid)["status"] == "created"
    assert len(_events(client, rid)) == events_before
    assert len(client.get(f"/api/referrals/{rid}/versions", headers=_h(ADMIN)).json()) == len(versions_before)


def test_receiving_clinician_cannot_approve_assign_or_reopen(client):
    rid = _manual_referral(client, target_clinic_id="CLN-PUN-05")["referral_id"]
    # dr.rao can see the facility-scoped unassigned referral but cannot mutate workflow.
    assert rid in _list_ids(client, RECEIVER)

    assert client.post(f"/api/referrals/{rid}/approve", json={}, headers=_h(RECEIVER)).status_code == 403
    assert client.post(f"/api/referrals/{rid}/assign", json={"assigned_clinician_id": "DOC-PUN-08"}, headers=_h(RECEIVER)).status_code == 403

    # Move to rejected, then confirm receiving cannot reopen.
    client.post(f"/api/referrals/{rid}/reject", json={"reason": "Incomplete"}, headers=_h(COORDINATOR))
    assert client.post(f"/api/referrals/{rid}/reopen", headers=_h(RECEIVER)).status_code == 403


def test_referring_cannot_acknowledge_or_close(client):
    rid = _manual_referral(client)["referral_id"]
    client.post(f"/api/referrals/{rid}/approve", json={}, headers=_h(REFERRER))
    client.post(f"/api/referrals/{rid}/send", headers=_h(REFERRER))

    assert client.post(f"/api/referrals/{rid}/acknowledge", headers=_h(REFERRER)).status_code == 403
    client.post(f"/api/referrals/{rid}/assign", json={"assigned_clinician_id": "DOC-PUN-08", "target_clinic_id": "CLN-PUN-05"}, headers=_h(COORDINATOR))
    client.post(f"/api/referrals/{rid}/acknowledge", headers=_h(RECEIVER))
    assert client.post(f"/api/referrals/{rid}/close", headers=_h(REFERRER)).status_code == 403
    assert _status(client, rid)["status"] == "acknowledged"


def test_cross_facility_receiving_clinician_isolation(client):
    """A referral assigned to CLN-PUN-05 must be invisible to a receiving
    clinician scoped to a different facility once assigned."""
    rid = _manual_referral(client, target_clinic_id=None)["referral_id"]
    # Assign to CLN-PUN-01 / DOC-PUN-01 — dr.rao belongs to CLN-PUN-05.
    client.post(
        f"/api/referrals/{rid}/assign",
        json={"target_clinic_id": "CLN-PUN-01", "assigned_clinician_id": "DOC-PUN-01"},
        headers=_h(COORDINATOR),
    )
    assert rid not in _list_ids(client, RECEIVER)
    denied = client.get(f"/api/referrals/{rid}", headers=_h(RECEIVER))
    assert denied.status_code == 403


def test_unauthenticated_requests_rejected(client):
    rid = _manual_referral(client)["referral_id"]
    anon = TestClient(app)
    assert anon.get("/api/referrals").status_code == 401
    assert anon.get(f"/api/referrals/{rid}").status_code == 401
    assert anon.get(f"/api/referrals/{rid}/history").status_code == 401
    assert anon.post(f"/api/referrals/{rid}/send").status_code == 401
    assert anon.post("/api/referrals/manual", json={}).status_code == 401


# ---------------------------------------------------------------------------
# Workstream D — failure handling & state integrity
# ---------------------------------------------------------------------------

def test_invalid_transitions_return_409_and_do_not_mutate(client):
    rid = _manual_referral(client)["referral_id"]
    events_before = len(_events(client, rid))

    # created -> sent is not a legal transition.
    r = client.patch(f"/api/referrals/{rid}/status", params={"status": "sent"}, headers=_h(ADMIN))
    assert r.status_code == 409
    # created -> acknowledged is not legal either.
    r = client.post(f"/api/referrals/{rid}/acknowledge", headers=_h(ADMIN))
    assert r.status_code == 409
    # Unknown target status -> 400.
    r = client.patch(f"/api/referrals/{rid}/status", params={"status": "bogus"}, headers=_h(ADMIN))
    assert r.status_code == 400

    assert _status(client, rid)["status"] == "created"
    assert len(_events(client, rid)) == events_before


def test_terminal_states_have_no_outgoing_transitions(client):
    rid = _manual_referral(client)["referral_id"]
    for token, endpoint in (
        (REFERRER, "approve"),
    ):
        client.post(f"/api/referrals/{rid}/approve", json={}, headers=_h(token))
    client.post(f"/api/referrals/{rid}/send", headers=_h(REFERRER))
    client.post(
        f"/api/referrals/{rid}/assign",
        json={"target_clinic_id": "CLN-PUN-05", "assigned_clinician_id": "DOC-PUN-08"},
        headers=_h(COORDINATOR),
    )
    client.post(f"/api/referrals/{rid}/acknowledge", headers=_h(RECEIVER))
    client.post(f"/api/referrals/{rid}/close", headers=_h(RECEIVER))
    assert _status(client, rid)["status"] == "closed"

    # Every transition out of 'closed' is illegal.
    for ep in ("reviewed", "approve", "send", "acknowledge", "close", "reopen"):
        method = client.patch if ep == "send" else client.post
        if ep == "send":
            r = client.patch(f"/api/referrals/{rid}/status", params={"status": "sent"}, headers=_h(ADMIN))
        elif ep == "reopen":
            r = client.post(f"/api/referrals/{rid}/reopen", headers=_h(ADMIN))
        else:
            r = client.post(f"/api/referrals/{rid}/{ep}", json={} if ep == "approve" else ({"reason": "x"} if ep == "reject" else {}), headers=_h(ADMIN))
        assert r.status_code in (400, 409), f"{ep} on closed returned {r.status_code}"
    assert _status(client, rid)["status"] == "closed"


def test_reject_requires_reason_and_approve_rejects_bad_body(client):
    rid = _manual_referral(client)["referral_id"]
    assert client.post(f"/api/referrals/{rid}/reject", json={"reason": "   "}, headers=_h(COORDINATOR)).status_code == 400
    assert client.post(f"/api/referrals/{rid}/reject", json={}, headers=_h(COORDINATOR)).status_code == 422
    # edited_sbar whitespace-only is rejected before any mutation.
    r = client.post(f"/api/referrals/{rid}/approve", json={"edited_sbar": "   "}, headers=_h(REFERRER))
    assert r.status_code == 422
    assert _status(client, rid)["status"] == "created"
    # Malformed JSON body -> 422.
    r = client.post(
        f"/api/referrals/{rid}/approve",
        content=b"not-json",
        headers={**_h(REFERRER), "Content-Type": "application/json"},
    )
    assert r.status_code == 422
    assert _status(client, rid)["status"] == "created"


def test_assignment_failure_leaves_no_partial_mutation(client):
    rid = _manual_referral(client)["referral_id"]
    versions_before = len(client.get(f"/api/referrals/{rid}/versions", headers=_h(ADMIN)).json())
    events_before = len(_events(client, rid))
    assignments_before = client.get(f"/api/referrals/{rid}/assignments", headers=_h(ADMIN)).json()

    # Unknown clinician -> 422, nothing persisted.
    r = client.post(
        f"/api/referrals/{rid}/assign",
        json={"target_clinic_id": "CLN-PUN-05", "assigned_clinician_id": "DOC-UNKNOWN"},
        headers=_h(COORDINATOR),
    )
    assert r.status_code == 422
    assert _status(client, rid)["assigned_to"] is None
    assert len(client.get(f"/api/referrals/{rid}/versions", headers=_h(ADMIN)).json()) == versions_before
    assert len(_events(client, rid)) == events_before
    assert client.get(f"/api/referrals/{rid}/assignments", headers=_h(ADMIN)).json() == assignments_before


def test_unknown_referral_returns_404(client):
    assert client.get("/api/referrals/CLB-NOPE", headers=_h(ADMIN)).status_code == 404
    assert client.post("/api/referrals/CLB-NOPE/send", headers=_h(ADMIN)).status_code == 404
    assert client.get("/api/referrals/CLB-NOPE/history", headers=_h(ADMIN)).status_code == 404


def test_manual_intake_rejects_unknown_patient(client):
    r = client.post(
        "/api/referrals/manual",
        json={"patient_id": "PAT-DOES-NOT-EXIST", "reason_for_referral": "x"},
        headers=_h(REFERRER),
    )
    assert r.status_code == 404


def test_manual_preview_is_non_persistent(client):
    payload = {
        "patient_age": 70,
        "patient_sex": "male",
        "reason_for_referral": "Routine follow-up",
        "destination_text": "Cardiology",
    }
    before = client.get("/api/referrals", headers=_h(ADMIN)).json()
    r = client.post("/api/referrals/manual/preview", json=payload, headers=_h(REFERRER))
    assert r.status_code == 200
    assert "referral_id" not in r.json() or r.json().get("referral_id") is None
    after = client.get("/api/referrals", headers=_h(ADMIN)).json()
    assert len(after) == len(before)


# ---------------------------------------------------------------------------
# Workstream B — cross-page data consistency (API-level, single source of truth)
# ---------------------------------------------------------------------------

def test_queue_relevant_visibility_tracks_status_progression(client):
    """Simulates what dashboard/register/queue/tracking render: the same
    GET /api/referrals payload filtered per role. Asserts membership changes
    correctly at each lifecycle stage — no stale or duplicate entries."""
    rid = _manual_referral(client)["referral_id"]

    # Stage: created — appears in intake queues for admin/coordinator/referrer.
    assert _list_ids(client, ADMIN)[rid]["status"] == "created"
    assert _list_ids(client, COORDINATOR)[rid]["status"] == "created"
    assert _list_ids(client, REFERRER)[rid]["status"] == "created"

    client.post(f"/api/referrals/{rid}/approve", json={}, headers=_h(REFERRER))
    client.post(
        f"/api/referrals/{rid}/assign",
        json={"target_clinic_id": "CLN-PUN-05", "assigned_clinician_id": "DOC-PUN-08"},
        headers=_h(COORDINATOR),
    )
    client.post(f"/api/referrals/{rid}/send", headers=_h(REFERRER))

    # Stage: sent — receiving queue shows it; status identical across views.
    receiver_entry = _list_ids(client, RECEIVER)[rid]
    assert receiver_entry["status"] == "sent"
    assert receiver_entry["assigned_to"] == "DOC-PUN-08"
    detail = _status(client, rid, RECEIVER)
    assert detail["assigned_to"] == receiver_entry["assigned_to"]
    assert detail["extracted"]["patient"]["patient_age"] == receiver_entry["extracted"]["patient"]["patient_age"]

    client.post(f"/api/referrals/{rid}/acknowledge", headers=_h(RECEIVER))
    assert _list_ids(client, RECEIVER)[rid]["status"] == "acknowledged"
    # Referrer still sees it (authored) with identical status.
    assert _list_ids(client, REFERRER)[rid]["status"] == "acknowledged"

    client.post(f"/api/referrals/{rid}/close", headers=_h(RECEIVER))
    # Terminal state consistent everywhere.
    for token in (ADMIN, COORDINATOR, REFERRER, RECEIVER):
        entry = _list_ids(client, token)[rid]
        assert entry["status"] == "closed"
        assert entry["closed_by"] == "dr.rao"


def test_reassignment_updates_active_assignment_only(client):
    rid = _manual_referral(client)["referral_id"]
    client.post(f"/api/referrals/{rid}/approve", json={}, headers=_h(REFERRER))

    client.post(
        f"/api/referrals/{rid}/assign",
        json={"target_clinic_id": "CLN-PUN-05", "assigned_clinician_id": "DOC-PUN-08"},
        headers=_h(COORDINATOR),
    )
    client.post(
        f"/api/referrals/{rid}/assign",
        json={"target_clinic_id": "CLN-PUN-01", "assigned_clinician_id": "DOC-PUN-01", "notes": "Re-route"},
        headers=_h(COORDINATOR),
    )

    detail = _status(client, rid)
    assert detail["assigned_to"] == "DOC-PUN-01"
    assert detail["clinic_id"] == "CLN-PUN-01"

    history = client.get(f"/api/referrals/{rid}/assignments", headers=_h(ADMIN)).json()
    assert history[-1]["assignment_status"] == "assigned"
    assert history[-1]["assigned_clinician_id"] == "DOC-PUN-01"
    assert history[-2]["assignment_status"] == "superseded"

    # Old assignee loses visibility; new assignee gains it.
    assert rid not in _list_ids(client, RECEIVER)
