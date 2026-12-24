"""
ClinBridge — Auth / RBAC / Workflow State Machine / Audit / Versioning tests

Uses FastAPI's TestClient (in-process, no live server required) against an
isolated temp SQLite database, so this suite never touches
backend/clinbridge.db and never needs OPENROUTER_API_KEY (the referral
creation endpoint's extraction call IS network/LLM-dependent — those cases
are marked with the same `requires_api_key` skip pattern used in
test_pipeline.py, exactly like the rest of this repo already does).

Per-test isolation is via `monkeypatch.setenv("DATABASE_URL", ...)` only —
app/db.py resolves DATABASE_URL lazily on every connection (see
`_db_path()`), so no module reloading is needed or performed here. An
earlier version of this fixture deleted `app.*` from `sys.modules` and
re-imported everything per test to force a (then module-level) DB_PATH
constant to pick up a new value; that created a real risk of two distinct
`ReferralRecord`/`ExtractedReferral` classes existing simultaneously in the
same process, which can surface as a confusing
`ValidationError: Input should be a valid dictionary or instance of
ExtractedReferral`. That risk no longer exists.

Run with:
    pytest tests/test_auth_and_workflow.py -v
"""

import os
import tempfile
import pytest

from tests import stub_telemetry

requires_api_key = pytest.mark.skipif(
    not os.environ.get("OPENROUTER_API_KEY")
    or os.environ.get("OPENROUTER_API_KEY", "").strip() == "your_key_here"
    or os.environ.get("RUN_OPENROUTER_INTEGRATION_TESTS") != "1",
    reason="OPENROUTER integration tests disabled or OPENROUTER_API_KEY not set",
)


@pytest.fixture()
def client(monkeypatch):
    """
    Fresh app + fresh isolated SQLite file per test.

    Does NOT delete/re-import app.* modules (the previous version of this
    fixture did, to force a module-level DB_PATH constant to pick up a new
    DATABASE_URL -- that constant is gone now; app/db.py resolves the path
    lazily on every connection via `_db_path()`, so setting the env var
    here is sufficient on its own). Keeping a single, stable import of
    every app module for the whole test session avoids a real failure mode
    the old approach had: re-importing `app.schemas.referral` mid-session
    creates a SECOND, distinct `ReferralRecord` class, and a `ReferralRecord`
    instance built against the first class is not a `isinstance` match for
    the second -- surfacing as a confusing
    `ValidationError: Input should be a valid dictionary or instance of
    ExtractedReferral` if a value crosses that boundary. Model identity is
    now stable for the whole test run; only the database file changes.
    """
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{path}")
    monkeypatch.setenv("CLINBRIDGE_ENVIRONMENT", "test")
    monkeypatch.setenv("CLINBRIDGE_SECRET_KEY", "test-secret-key-not-for-production")
    monkeypatch.setenv("CLINBRIDGE_DEMO_PASSWORD", "ClinBridgeDemo#2026")

    from fastapi.testclient import TestClient
    from app.main import app as fastapi_app
    from app.security import login_limiter, extraction_limiter

    login_limiter.reset()
    extraction_limiter.reset()

    with TestClient(fastapi_app) as c:
        yield c

    login_limiter.reset()
    extraction_limiter.reset()
    os.remove(path)


def _login(client, username="admin", password=None):
    password = password or os.environ.get("CLINBRIDGE_DEMO_PASSWORD", "ClinBridgeDemo#2026")
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["token"]


def _auth_headers(token):
    return {"Authorization": f"Bearer {token}"}


# ===== Auth =====

def test_login_succeeds_with_correct_demo_credentials(client):
    token = _login(client, "admin")
    assert token


def test_login_fails_with_wrong_password(client):
    r = client.post("/api/auth/login", json={"username": "admin", "password": "wrong-password"})
    assert r.status_code == 401


def test_login_fails_for_unknown_user(client):
    r = client.post("/api/auth/login", json={"username": "nobody", "password": "x"})
    assert r.status_code == 401


def test_protected_endpoint_rejects_missing_token(client):
    r = client.get("/api/referrals")
    assert r.status_code == 401


def test_protected_endpoint_rejects_garbage_token(client):
    r = client.get("/api/referrals", headers=_auth_headers("not-a-real-token"))
    assert r.status_code == 401


def test_protected_endpoint_accepts_valid_token(client):
    token = _login(client)
    r = client.get("/api/referrals", headers=_auth_headers(token))
    assert r.status_code == 200
    assert r.json() == []


def test_expired_token_rejected(client, monkeypatch):
    from app import auth
    monkeypatch.setattr(auth, "TOKEN_TTL_SECONDS", -10)  # any token minted now is already expired
    expired_token = auth.create_token("admin", "admin")
    r = client.get("/api/referrals", headers=_auth_headers(expired_token))
    assert r.status_code == 401


def test_inactive_user_rejected_even_with_a_still_valid_token(client):
    """
    Regression test for the get_current_user DB-revalidation fix: a token
    minted before a user is deactivated must stop working immediately, not
    just once it naturally expires.
    """
    token = _login(client, "dr.deshmukh")
    from app import db
    with db.get_connection() as conn:
        conn.execute("UPDATE users SET is_active = 0 WHERE username = ?", ("dr.deshmukh",))
    r = client.get("/api/referrals", headers=_auth_headers(token))
    assert r.status_code == 401


# ===== RBAC =====

def test_non_admin_cannot_create_clinic(client):
    token = _login(client, "coordinator1")
    r = client.post(
        "/api/clinics",
        json={
            "name": "Test Clinic", "address": "1 Test St", "locality": "Test",
            "pincode": "000000", "phone": "0", "email": "a@b.com", "specialities": [],
        },
        headers=_auth_headers(token),
    )
    assert r.status_code == 403


def test_admin_can_create_clinic(client):
    token = _login(client, "admin")
    r = client.post(
        "/api/clinics",
        json={
            "name": "Test Clinic", "address": "1 Test St", "locality": "Test",
            "pincode": "000000", "phone": "0", "email": "a@b.com", "specialities": [],
        },
        headers=_auth_headers(token),
    )
    assert r.status_code == 200, r.text


# ===== Workflow state machine (using a referral seeded directly via db, to
# avoid needing a live LLM call in every test) =====

def _seed_referral(client, token):
    from app import db
    from app.schemas.referral import ReferralRecord, ExtractedReferral, ValidationResult
    import uuid

    referral_id = f"CLB-{uuid.uuid4().hex[:6].upper()}"
    record = ReferralRecord(
        referral_id=referral_id,
        raw_text="test referral",
        extracted=ExtractedReferral(),
        validation=ValidationResult(quality_score=50, band="needs_information"),
        sbar="draft sbar",
        status="created",
        created_by="dr.deshmukh",
        clinic_id="CLN-PUN-05",
    )
    db.save_referral(record)
    return referral_id


def _referral_state(referral_id):
    from app import db
    with db.get_connection() as conn:
        referral = dict(conn.execute("SELECT * FROM referrals WHERE referral_id = ?", (referral_id,)).fetchone())
        versions = [tuple(row) for row in conn.execute(
            "SELECT * FROM referral_versions WHERE referral_id = ? ORDER BY version_number", (referral_id,)
        ).fetchall()]
        events = [tuple(row) for row in conn.execute(
            "SELECT * FROM referral_events WHERE referral_id = ? ORDER BY id", (referral_id,)
        ).fetchall()]
    return referral, versions, events


def test_unauthorized_approval_edit_leaves_all_referral_state_unchanged(client):
    """Critical regression: a visible receiving clinician cannot persist an SBAR edit before 403."""
    owner = _login(client, "dr.deshmukh")
    receiver = _login(client, "dr.rao")
    rid = _seed_referral(client, owner)
    before = _referral_state(rid)

    response = client.post(
        f"/api/referrals/{rid}/approve",
        json={"edited_sbar": "unauthorized replacement"},
        headers=_auth_headers(receiver),
    )

    assert response.status_code == 403
    assert _referral_state(rid) == before


def test_user_without_referral_visibility_cannot_edit_or_approve(client):
    from app import db
    from app.auth import hash_password

    owner = _login(client, "dr.deshmukh")
    db.create_user("dr.other", hash_password("other-password"), "referring_clinician", "Other Clinician")
    other = _login(client, "dr.other", "other-password")
    rid = _seed_referral(client, owner)
    before = _referral_state(rid)

    response = client.post(
        f"/api/referrals/{rid}/approve",
        json={"edited_sbar": "invisible referral edit"},
        headers=_auth_headers(other),
    )

    assert response.status_code == 403
    assert _referral_state(rid) == before


def test_invalid_sbar_is_rejected_without_mutation(client):
    owner = _login(client, "dr.deshmukh")
    rid = _seed_referral(client, owner)
    before = _referral_state(rid)

    response = client.post(
        f"/api/referrals/{rid}/approve",
        json={"edited_sbar": "   "},
        headers=_auth_headers(owner),
    )

    assert response.status_code == 422
    assert _referral_state(rid) == before


def test_approval_transaction_rolls_back_edit_versions_and_events(client, monkeypatch):
    from app import db

    owner = _login(client, "dr.deshmukh")
    rid = _seed_referral(client, owner)
    before = _referral_state(rid)
    original_record_event = db.record_referral_event

    def fail_on_approval(**kwargs):
        if kwargs.get("event_type") == "referral_approved":
            raise RuntimeError("simulated audit storage failure")
        return original_record_event(**kwargs)

    monkeypatch.setattr(db, "record_referral_event", fail_on_approval)
    response = client.post(
        f"/api/referrals/{rid}/approve",
        json={"edited_sbar": "authorized edited draft"},
        headers=_auth_headers(owner),
    )

    assert response.status_code == 500
    assert _referral_state(rid) == before


def test_synthetic_directory_routes_require_authentication(client):
    for path in ("/api/clinics", "/api/doctors"):
        assert client.get(path).status_code == 401
    admin = _login(client, "admin")
    assert client.get("/api/clinics", headers=_auth_headers(admin)).status_code == 200
    assert client.get("/api/doctors", headers=_auth_headers(admin)).status_code == 200


def test_patient_records_are_limited_to_linked_visible_referrals(client):
    admin = _login(client, "admin")
    referring = _login(client, "dr.deshmukh")
    patient_response = client.post(
        "/api/patients",
        json={"name": "Synthetic Patient", "age": 50, "sex": "female", "phone": "+91 90000 00001", "address": "Synthetic Demo"},
        headers=_auth_headers(admin),
    )
    assert patient_response.status_code == 200
    patient_id = patient_response.json()["id"]

    assert all(p["id"] != patient_id for p in client.get("/api/patients", headers=_auth_headers(referring)).json())
    assert client.get(f"/api/patients/{patient_id}", headers=_auth_headers(referring)).status_code == 404

    rid = _seed_referral(client, referring)
    from app import db
    with db.get_connection() as conn:
        conn.execute("UPDATE referrals SET patient_id = ? WHERE referral_id = ?", (patient_id, rid))
    assert any(p["id"] == patient_id for p in client.get("/api/patients", headers=_auth_headers(referring)).json())
    assert client.get(f"/api/patients/{patient_id}", headers=_auth_headers(referring)).status_code == 200


def test_appointments_are_authenticated_and_facility_scoped(client):
    from app import db
    assert client.get("/api/appointments").status_code == 401
    admin = _login(client, "admin")
    referring = _login(client, "dr.deshmukh")
    all_appointments = client.get("/api/appointments", headers=_auth_headers(admin))
    assert all_appointments.status_code == 200
    scoped = client.get("/api/appointments", headers=_auth_headers(referring))
    assert scoped.status_code == 200
    assert all(a["clinic_id"] == "CLN-PUN-01" for a in scoped.json())
    assert client.get("/api/appointments/APT-PUN-02", headers=_auth_headers(referring)).status_code == 404
    assert client.get("/api/appointments?clinic_id=CLN-PUN-03", headers=_auth_headers(referring)).status_code == 403


def test_receiving_clinician_cannot_see_unassigned_referral_outside_facility(client):
    from app import db
    from app.auth import hash_password
    owner = _login(client, "dr.deshmukh")
    db.create_user("dr.other", hash_password("other-password"), "receiving_clinician", "Other Receiver", clinic_id="CLN-PUN-01")
    other_receiver = _login(client, "dr.other", "other-password")
    rid = _seed_referral(client, owner)  # unassigned and routed to CLN-PUN-05
    assert client.get(f"/api/referrals/{rid}", headers=_auth_headers(other_receiver)).status_code == 403


def test_receiving_viewer_cannot_assign_referral(client):
    owner = _login(client, "dr.deshmukh")
    receiver = _login(client, "dr.rao")
    rid = _seed_referral(client, owner)
    before = _referral_state(rid)
    response = client.post(
        f"/api/referrals/{rid}/assign",
        json={"assigned_clinician_id": "dr.other"},
        headers=_auth_headers(receiver),
    )
    assert response.status_code == 403
    assert _referral_state(rid) == before


def test_duplicate_similarity_does_not_expose_inaccessible_referral_ids(client, monkeypatch):
    from app import db
    from app.api import referrals as referral_api
    from app.auth import hash_password
    from app.schemas.referral import (
        Assessment, Background, ExtractedReferral, PatientDemographics,
        Recommendation, ReferralRecord, Situation, ValidationResult,
    )

    db.create_user("dr.other", hash_password("other-password"), "referring_clinician", "Other Clinician")
    other = _login(client, "dr.other", "other-password")
    hidden_id = "CLB-HIDDEN-DUP"
    hidden = ExtractedReferral(
        patient=PatientDemographics(patient_age=62, patient_sex="female"),
        situation=Situation(reason_for_referral="review", urgency_source="not_documented"),
        background=Background(),
        assessment=Assessment(),
        recommendation=Recommendation(referred_to="Cardiology"),
    )
    db.save_referral(ReferralRecord(
        referral_id=hidden_id,
        raw_text="hidden referral",
        extracted=hidden,
        validation=ValidationResult(),
        created_by="dr.deshmukh",
        clinic_id="CLN-PUN-05",
    ))
    monkeypatch.setattr(referral_api, "extract_clinical_fields_with_telemetry", lambda _raw: (hidden, stub_telemetry()))

    response = client.post(
        "/api/referrals",
        json={"raw_text": "new synthetic referral with the same broad demographics"},
        headers=_auth_headers(other),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert hidden_id not in body["validation"]["possible_duplicates"]
    assert hidden_id not in str(body)


def test_deterministic_demo_scenario_runs_without_external_provider(client, monkeypatch):
    from app.api import referrals as referral_api

    def fail_if_external_called(*_args, **_kwargs):
        raise AssertionError("deterministic scenario must not call extraction provider")

    monkeypatch.setattr(referral_api, "extract_clinical_fields_with_telemetry", fail_if_external_called)
    demo_admin = _login(client, "admin")
    catalog = client.get("/api/demo/scenarios", headers=_auth_headers(demo_admin))
    assert catalog.status_code == 200
    assert catalog.json()["mode"] == "deterministic synthetic scenario"
    assert len(catalog.json()["scenarios"]) == 6

    result = client.post("/api/demo/scenarios/med-allergy/run", headers=_auth_headers(demo_admin))
    assert result.status_code == 200, result.text
    body = result.json()
    referral = body["referral"]
    assert body["provider_used"] is None
    assert body["simulated_delivery"] is True
    assert body["privacy"]["processed_locally"] is True
    assert body["privacy"]["external_transmission"] is False
    assert referral["is_demo"] is True
    assert referral["intake_source"] == "demo"
    assert referral["ai_extraction_status"] == "not_used"
    assert referral["status"] == "created"
    assert "Penicillin" in referral["extracted"]["background"]["allergies"]
    assert referral["validation"]["potential_conflicts"]


def test_demo_reset_removes_only_callers_demo_referrals(client):
    from app import db
    from app.schemas.referral import ReferralRecord, ExtractedReferral, ValidationResult

    admin = _login(client, "admin")
    demo_result = client.post("/api/demo/scenarios/missing-info/run", headers=_auth_headers(admin))
    assert demo_result.status_code == 200
    demo_id = demo_result.json()["referral"]["referral_id"]
    referring_demo = _login(client, "dr.deshmukh")
    other_demo_result = client.post("/api/demo/scenarios/clean-cardio/run", headers=_auth_headers(referring_demo))
    assert other_demo_result.status_code == 200
    other_demo_id = other_demo_result.json()["referral"]["referral_id"]

    regular_record = ReferralRecord(
        referral_id="CLB-REAL-KEEP",
        raw_text="synthetic test record",
        extracted=ExtractedReferral(),
        validation=ValidationResult(),
        created_by="admin",
        is_demo=False,
    )
    db.save_referral(regular_record)
    with db.get_connection() as conn:
        users_before = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        patients_before = conn.execute("SELECT COUNT(*) FROM patients").fetchone()[0]

    reset = client.post("/api/demo/reset", headers=_auth_headers(admin))
    assert reset.status_code == 200
    assert reset.json()["deleted_demo_referrals"] == 1
    assert reset.json()["user_records_modified"] is False
    assert reset.json()["patient_records_modified"] is False
    assert db.get_referral(demo_id) is None
    assert db.get_referral(other_demo_id) is not None
    assert db.get_referral("CLB-REAL-KEEP") is not None
    with db.get_connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == users_before
        assert conn.execute("SELECT COUNT(*) FROM patients").fetchone()[0] == patients_before

    other_reset = client.post("/api/demo/reset", headers=_auth_headers(referring_demo))
    assert other_reset.status_code == 200
    assert other_reset.json()["deleted_demo_referrals"] == 1
    assert db.get_referral(other_demo_id) is None


def test_non_demo_user_cannot_run_or_reset_demo_state(client):
    from app import db
    from app.auth import hash_password

    db.create_user("regular.user", hash_password("regular-password"), "referring_clinician", "Regular User", is_demo=0)
    regular = _login(client, "regular.user", "regular-password")
    assert client.get("/api/demo/scenarios", headers=_auth_headers(regular)).status_code == 403
    assert client.post("/api/demo/reset", headers=_auth_headers(regular)).status_code == 403


def test_valid_transition_created_to_reviewed(client):
    token = _login(client, "dr.deshmukh")
    rid = _seed_referral(client, token)
    r = client.post(f"/api/referrals/{rid}/reviewed", headers=_auth_headers(token))
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "reviewed"


def test_invalid_transition_created_to_sent_is_rejected(client):
    token = _login(client, "dr.deshmukh")
    rid = _seed_referral(client, token)
    r = client.post(f"/api/referrals/{rid}/send", headers=_auth_headers(token))
    assert r.status_code == 409


def test_invalid_transition_created_to_closed_is_rejected(client):
    token = _login(client, "dr.deshmukh")
    rid = _seed_referral(client, token)
    r = client.post(f"/api/referrals/{rid}/close", headers=_auth_headers(token))
    assert r.status_code == 409


def test_full_happy_path_lifecycle(client):
    referring = _login(client, "dr.deshmukh")
    receiving = _login(client, "dr.rao")
    rid = _seed_referral(client, referring)

    r = client.post(f"/api/referrals/{rid}/approve", json={}, headers=_auth_headers(referring))
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "approved"

    r = client.post(f"/api/referrals/{rid}/send", headers=_auth_headers(referring))
    assert r.status_code == 200
    assert r.json()["status"] == "sent"
    assert r.json()["sent_at"] is not None

    r = client.post(f"/api/referrals/{rid}/acknowledge", headers=_auth_headers(receiving))
    assert r.status_code == 200
    assert r.json()["status"] == "acknowledged"
    assert r.json()["acknowledged_by"] == "dr.rao"

    r = client.post(f"/api/referrals/{rid}/close", headers=_auth_headers(receiving))
    assert r.status_code == 200
    assert r.json()["status"] == "closed"


def test_receiving_clinician_cannot_approve(client):
    """RBAC: approving is a referring-clinician action, not a receiving-clinician one."""
    referring = _login(client, "dr.deshmukh")
    receiving = _login(client, "dr.rao")
    rid = _seed_referral(client, referring)
    r = client.post(f"/api/referrals/{rid}/approve", json={}, headers=_auth_headers(receiving))
    assert r.status_code == 403


# ===== Audit trail =====

def test_audit_events_recorded_across_lifecycle(client):
    token = _login(client, "dr.deshmukh")
    rid = _seed_referral(client, token)
    client.post(f"/api/referrals/{rid}/reviewed", headers=_auth_headers(token))
    client.post(f"/api/referrals/{rid}/approve", json={}, headers=_auth_headers(token))

    r = client.get(f"/api/referrals/{rid}/history", headers=_auth_headers(token))
    assert r.status_code == 200
    events = r.json()
    event_types = [e["event_type"] for e in events]
    assert "referral_reviewed" in event_types
    assert "referral_approved" in event_types
    for e in events:
        assert e["actor_username"] == "dr.deshmukh"


# ===== Versioning =====

def test_sbar_edit_before_approval_creates_new_version(client):
    token = _login(client, "dr.deshmukh")
    rid = _seed_referral(client, token)

    r = client.get(f"/api/referrals/{rid}/versions", headers=_auth_headers(token))
    assert r.status_code == 200
    assert r.json() == []  # seeded directly via db, not through create_referral, so no version yet

    r = client.post(
        f"/api/referrals/{rid}/approve",
        json={"edited_sbar": "clinician-edited handover text"},
        headers=_auth_headers(token),
    )
    assert r.status_code == 200
    assert r.json()["sbar"] == "clinician-edited handover text"

    r = client.get(f"/api/referrals/{rid}/versions", headers=_auth_headers(token))
    versions = r.json()
    assert len(versions) == 1
    assert versions[0]["version_number"] == 1
    assert versions[0]["change_summary"] == "Clinician edited SBAR"


# ===== Rate Limiting & Security (Phase 2) =====

def test_login_rate_limiting(client):
    from app.security import login_limiter
    login_limiter.reset()

    # Max is 10 per minute; 10 should succeed or fail with 401, 11th must 429
    for _ in range(10):
        r = client.post("/api/auth/login", json={"username": "admin", "password": "wrong-password"})
        assert r.status_code == 401

    r = client.post("/api/auth/login", json={"username": "admin", "password": "wrong-password"})
    assert r.status_code == 429
    assert "Rate limit exceeded" in r.json()["detail"]
    login_limiter.reset()


def test_security_headers_present_on_responses(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.headers.get("X-Content-Type-Options") == "nosniff"
    assert r.headers.get("X-Frame-Options") == "DENY"
    assert r.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"


# ===== Referral Ownership & Visibility Scoping (Phase 3) =====

def test_referral_ownership_visibility_scoping(client):
    from app import db
    from app.auth import hash_password
    from app.schemas.referral import ReferralRecord, ExtractedReferral, ValidationResult
    import uuid

    # Create a secondary referring clinician
    with db.get_connection() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO users (username, password_hash, role, full_name, is_active) VALUES (?, ?, ?, ?, ?)",
            ("dr.other", hash_password("ClinBridgeDemo#2026"), "referring_clinician", "Dr. Other Clinician", 1),
        )

    token_deshmukh = _login(client, "dr.deshmukh")
    token_other = _login(client, "dr.other")
    token_admin = _login(client, "admin")
    token_rao = _login(client, "dr.rao")

    # Seed referral owned by dr.deshmukh and assigned to dr.rao
    rid = f"CLB-{uuid.uuid4().hex[:6].upper()}"
    record = ReferralRecord(
        referral_id=rid,
        raw_text="Test cardiac referral for Dr. Vivek Rao",
        extracted=ExtractedReferral(),
        validation=ValidationResult(quality_score=90, band="ready_for_review"),
        sbar="draft sbar",
        status="created",
        created_by="dr.deshmukh",
        assigned_to="dr.rao",
    )
    db.save_referral(record)

    # 1. Creator (dr.deshmukh) can view it
    r = client.get(f"/api/referrals/{rid}", headers=_auth_headers(token_deshmukh))
    assert r.status_code == 200

    # 2. Admin can view it
    r = client.get(f"/api/referrals/{rid}", headers=_auth_headers(token_admin))
    assert r.status_code == 200

    # 3. Assigned receiving clinician (dr.rao) can view it
    r = client.get(f"/api/referrals/{rid}", headers=_auth_headers(token_rao))
    assert r.status_code == 200

    # 4. Another unrelated referring clinician (dr.other) CANNOT view it -> 403
    r = client.get(f"/api/referrals/{rid}", headers=_auth_headers(token_other))
    assert r.status_code == 403

    # 5. List referrals filters out unauthorized records
    r_list = client.get("/api/referrals", headers=_auth_headers(token_other))
    assert r_list.status_code == 200
    ids = [item["referral_id"] for item in r_list.json()]
    assert rid not in ids
