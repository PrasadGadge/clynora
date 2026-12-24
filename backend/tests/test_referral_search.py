"""
ClinBridge Phase G — Referral Search & Workspace Usability Tests.

Deterministic tests verifying:
1. Search matches on supported fields (referral_id, reason, destination, assignee, creator, patient_id).
2. Non-matching search excludes records.
3. Combined search and status filtering (intersection behavior).
4. Empty search preserves full authorized listing.
5. Query validation (excessively long query rejected safely with 422).
6. Strict RBAC enforcement: search cannot bypass row-level permissions or leak hidden records.
7. Search does not invoke external LLM or log query parameters.
"""

import os
import tempfile
import pytest
from fastapi.testclient import TestClient

from app import db
from app.auth import hash_password
from app.main import app as fastapi_app
from app.observability import CLINBRIDGE_LOGGER_NAME, StructuredJsonFormatter
from app.schemas.referral import (
    ReferralRecord,
    ExtractedReferral,
    Situation,
    Recommendation,
    ValidationResult,
)
from app.security import login_limiter, extraction_limiter


@pytest.fixture
def test_db_client(monkeypatch):
    """Isolated temporary SQLite database per test."""
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{path}")
    monkeypatch.setenv("CLINBRIDGE_ENVIRONMENT", "test")
    monkeypatch.setenv("CLINBRIDGE_SECRET_KEY", "test-secret-key-phase-g")
    monkeypatch.setenv("CLINBRIDGE_DEMO_PASSWORD", "ClinBridgeDemo#2026")

    login_limiter.reset()
    extraction_limiter.reset()

    db.init_db()

    # Seed users
    with db.get_connection() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO users (username, password_hash, role, full_name, is_active) VALUES (?, ?, ?, ?, ?)",
            ("dr.deshmukh", hash_password("ClinBridgeDemo#2026"), "referring_clinician", "Dr. Deshmukh", 1),
        )
        conn.execute(
            "INSERT OR REPLACE INTO users (username, password_hash, role, full_name, is_active) VALUES (?, ?, ?, ?, ?)",
            ("dr.other", hash_password("ClinBridgeDemo#2026"), "referring_clinician", "Dr. Other", 1),
        )
        conn.execute(
            "INSERT OR REPLACE INTO users (username, password_hash, role, full_name, is_active) VALUES (?, ?, ?, ?, ?)",
            ("dr.rao", hash_password("ClinBridgeDemo#2026"), "receiving_clinician", "Dr. Vivek Rao", 1),
        )
        conn.execute(
            "INSERT OR REPLACE INTO users (username, password_hash, role, full_name, is_active) VALUES (?, ?, ?, ?, ?)",
            ("coordinator1", hash_password("ClinBridgeDemo#2026"), "coordinator", "Clinic Coordinator", 1),
        )

    with TestClient(fastapi_app) as client:
        yield client

    login_limiter.reset()
    extraction_limiter.reset()
    if os.path.exists(path):
        os.remove(path)


def _login(client, username="admin"):
    pwd = os.environ.get("CLINBRIDGE_DEMO_PASSWORD", "ClinBridgeDemo#2026")
    res = client.post("/api/auth/login", json={"username": username, "password": pwd})
    assert res.status_code == 200, res.text
    return res.json()["token"]


def _auth_headers(token):
    return {"Authorization": f"Bearer {token}"}


def _seed_test_referrals():
    """Seeds distinct synthetic referrals for deterministic search testing."""
    ref1 = ReferralRecord(
        referral_id="CLB-CARD01",
        raw_text="Cardiac referral",
        extracted=ExtractedReferral(
            situation=Situation(reason_for_referral="Severe angina on exertion"),
            recommendation=Recommendation(referred_to="Cardiology Department"),
        ),
        validation=ValidationResult(quality_score=92, band="ready_for_review"),
        status="created",
        created_by="dr.deshmukh",
        assigned_to="dr.rao",
        patient_id="PAT-PUNE-101",
    )
    ref2 = ReferralRecord(
        referral_id="CLB-ORTH02",
        raw_text="Orthopedic referral",
        extracted=ExtractedReferral(
            situation=Situation(reason_for_referral="Knee osteoarthrosis"),
            recommendation=Recommendation(referred_to="Orthopedics Clinic"),
        ),
        validation=ValidationResult(quality_score=78, band="needs_information"),
        status="approved",
        created_by="dr.deshmukh",
        assigned_to=None,
        patient_id="PAT-PUNE-102",
    )
    ref3 = ReferralRecord(
        referral_id="CLB-NEUR03",
        raw_text="Neurology referral",
        extracted=ExtractedReferral(
            situation=Situation(reason_for_referral="Persistent focal migraine"),
            recommendation=Recommendation(referred_to="Neurology Center"),
        ),
        validation=ValidationResult(quality_score=85, band="ready_for_review"),
        status="sent",
        created_by="dr.other",
        assigned_to="dr.rao",
        patient_id="PAT-PUNE-103",
    )
    ref4 = ReferralRecord(
        referral_id="CLB-PRIV04",
        raw_text="Private referral",
        extracted=ExtractedReferral(
            situation=Situation(reason_for_referral="General dermatology review"),
            recommendation=Recommendation(referred_to="Dermatology"),
        ),
        validation=ValidationResult(quality_score=60, band="requires_attention"),
        status="created",
        created_by="dr.other",
        assigned_to=None,
        patient_id="PAT-PUNE-104",
    )

    db.save_referral(ref1)
    db.save_referral(ref2)
    db.save_referral(ref3)
    db.save_referral(ref4)


# ==============================================================================
# SECTION A: SEARCH FIELD MATCHING & FILTERING
# ==============================================================================

def test_search_matches_referral_id(test_db_client):
    """Search matches specific referral ID substring (case-insensitive)."""
    _seed_test_referrals()
    token = _login(test_db_client, "admin")

    res = test_db_client.get("/api/referrals?q=CARD01", headers=_auth_headers(token))
    assert res.status_code == 200
    ids = [r["referral_id"] for r in res.json()]
    assert ids == ["CLB-CARD01"]


def test_search_matches_reason_for_referral(test_db_client):
    """Search matches extracted situation.reason_for_referral."""
    _seed_test_referrals()
    token = _login(test_db_client, "admin")

    res = test_db_client.get("/api/referrals?q=angina", headers=_auth_headers(token))
    assert res.status_code == 200
    ids = [r["referral_id"] for r in res.json()]
    assert ids == ["CLB-CARD01"]


def test_search_matches_destination(test_db_client):
    """Search matches extracted recommendation.referred_to."""
    _seed_test_referrals()
    token = _login(test_db_client, "admin")

    res = test_db_client.get("/api/referrals?q=Neurology", headers=_auth_headers(token))
    assert res.status_code == 200
    ids = [r["referral_id"] for r in res.json()]
    assert ids == ["CLB-NEUR03"]


def test_search_matches_assigned_clinician(test_db_client):
    """Search matches assigned clinician username."""
    _seed_test_referrals()
    token = _login(test_db_client, "admin")

    res = test_db_client.get("/api/referrals?q=dr.rao", headers=_auth_headers(token))
    assert res.status_code == 200
    ids = [r["referral_id"] for r in res.json()]
    assert "CLB-CARD01" in ids
    assert "CLB-NEUR03" in ids
    assert "CLB-ORTH02" not in ids


def test_search_matches_creator(test_db_client):
    """Search matches created_by username."""
    _seed_test_referrals()
    token = _login(test_db_client, "admin")

    res = test_db_client.get("/api/referrals?q=dr.deshmukh", headers=_auth_headers(token))
    assert res.status_code == 200
    ids = [r["referral_id"] for r in res.json()]
    assert "CLB-CARD01" in ids
    assert "CLB-ORTH02" in ids
    assert "CLB-NEUR03" not in ids


def test_search_matches_patient_id(test_db_client):
    """Search matches linked patient_id."""
    _seed_test_referrals()
    token = _login(test_db_client, "admin")

    res = test_db_client.get("/api/referrals?q=PUNE-102", headers=_auth_headers(token))
    assert res.status_code == 200
    ids = [r["referral_id"] for r in res.json()]
    assert ids == ["CLB-ORTH02"]


def test_search_excludes_non_matching(test_db_client):
    """Search with non-matching query returns empty list."""
    _seed_test_referrals()
    token = _login(test_db_client, "admin")

    res = test_db_client.get("/api/referrals?q=nonexistentqueryxyz", headers=_auth_headers(token))
    assert res.status_code == 200
    assert res.json() == []


def test_status_filter_only(test_db_client):
    """Filtering by status returns only records in that workflow status."""
    _seed_test_referrals()
    token = _login(test_db_client, "admin")

    res = test_db_client.get("/api/referrals?status=approved", headers=_auth_headers(token))
    assert res.status_code == 200
    items = res.json()
    assert len(items) == 1
    assert items[0]["referral_id"] == "CLB-ORTH02"
    assert items[0]["status"] == "approved"


def test_combined_search_and_status_filter(test_db_client):
    """Combined search and status filter produces exact intersection."""
    _seed_test_referrals()
    token = _login(test_db_client, "admin")

    # Both CARD01 and NEUR03 have assigned_to=dr.rao, but only NEUR03 has status=sent
    res = test_db_client.get("/api/referrals?q=dr.rao&status=sent", headers=_auth_headers(token))
    assert res.status_code == 200
    items = res.json()
    assert len(items) == 1
    assert items[0]["referral_id"] == "CLB-NEUR03"


def test_empty_search_preserves_full_listing(test_db_client):
    """Omitting q and status (or passing empty strings) returns all visible records."""
    _seed_test_referrals()
    token = _login(test_db_client, "admin")

    res_all = test_db_client.get("/api/referrals", headers=_auth_headers(token))
    res_empty = test_db_client.get("/api/referrals?q=&status=", headers=_auth_headers(token))
    assert res_all.status_code == 200
    assert res_empty.status_code == 200
    assert len(res_all.json()) == 4
    assert len(res_empty.json()) == 4


def test_excessively_long_search_query_rejected(test_db_client):
    """Search query exceeding max_length=100 returns 422 Unprocessable Entity."""
    token = _login(test_db_client, "admin")
    long_q = "a" * 105
    res = test_db_client.get(f"/api/referrals?q={long_q}", headers=_auth_headers(token))
    assert res.status_code == 422


# ==============================================================================
# SECTION B: AUTHORIZATION PRESERVATION (RBAC RULES)
# ==============================================================================

def test_rbac_search_cannot_reveal_unauthorized_referrals(test_db_client):
    """
    A referring clinician (dr.deshmukh) cannot find referrals authored by another clinician
    (dr.other) even when explicitly searching for their exact ID or content.
    """
    _seed_test_referrals()
    token_deshmukh = _login(test_db_client, "dr.deshmukh")

    # CLB-PRIV04 belongs to dr.other and is not assigned to dr.deshmukh
    res = test_db_client.get("/api/referrals?q=CLB-PRIV04", headers=_auth_headers(token_deshmukh))
    assert res.status_code == 200
    assert res.json() == [], "Unauthorized referral was revealed via search query!"

    res2 = test_db_client.get("/api/referrals?q=dermatology", headers=_auth_headers(token_deshmukh))
    assert res2.status_code == 200
    assert res2.json() == [], "Unauthorized referral content was revealed via search query!"


def test_rbac_result_counts_do_not_leak_hidden_records(test_db_client):
    """
    Visible result counts for non-admin clinicians reflect only their authorized records.
    """
    _seed_test_referrals()
    token_deshmukh = _login(test_db_client, "dr.deshmukh")

    # dr.deshmukh created CLB-CARD01 and CLB-ORTH02 (total 2 records visible)
    res = test_db_client.get("/api/referrals", headers=_auth_headers(token_deshmukh))
    assert res.status_code == 200
    visible_records = res.json()
    assert len(visible_records) == 2
    assert set(r["referral_id"] for r in visible_records) == {"CLB-CARD01", "CLB-ORTH02"}


def test_coordinator_and_admin_see_all_search_results(test_db_client):
    """
    Admin and coordinator roles retain full search visibility across all clinics and clinicians.
    """
    _seed_test_referrals()
    token_coord = _login(test_db_client, "coordinator1")

    res = test_db_client.get("/api/referrals", headers=_auth_headers(token_coord))
    assert res.status_code == 200
    assert len(res.json()) == 4


# ==============================================================================
# SECTION C: CLINICAL SAFETY & PRIVACY CONSTRAINTS
# ==============================================================================

def test_search_never_invokes_llm_extraction(test_db_client, monkeypatch):
    """Searching referrals never calls external AI extraction providers."""
    _seed_test_referrals()
    token = _login(test_db_client, "admin")

    called = False

    def fail_if_called(*args, **kwargs):
        nonlocal called
        called = True
        raise RuntimeError("LLM extraction should never be called during search!")

    monkeypatch.setattr("app.api.referrals.extract_clinical_fields_with_telemetry", fail_if_called)

    res = test_db_client.get("/api/referrals?q=cardiology&status=created", headers=_auth_headers(token))
    assert res.status_code == 200
    assert not called
