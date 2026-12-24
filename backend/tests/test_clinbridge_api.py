"""
ClinBridge backend API tests — in-process edition.

Previously this suite used `requests` against a live server at
REACT_APP_BACKEND_URL (default http://127.0.0.1:8000), which made it
environment-dependent: it errored whenever no server was running and could
never run in CI/sandboxed environments.

It now uses FastAPI's TestClient against an isolated temporary SQLite
database (same fixture pattern as test_auth_and_workflow.py /
test_phase_d_coordination.py), so it runs anywhere `pytest` runs.

Extraction boundary:
- `POST /api/referrals` and `/api/referrals/preview` call the configured
  clinical extraction provider (OpenRouter). Ordinary regression runs must
  NOT make real external calls, so `app.api.referrals.extract_clinical_fields`
  is monkeypatched with a deterministic stub that returns fixed
  ExtractedReferral payloads for the fixed test inputs below. Endpoint
  wiring, validation, persistence, and workflow behavior are still exercised
  end-to-end through HTTP.
- The real provider path is covered separately by
  `test_live_provider_extraction` which is skipped unless
  RUN_OPENROUTER_INTEGRATION_TESTS=1 AND OPENROUTER_API_KEY are set —
  labelled as an environment-dependent integration test.
"""
import os
import tempfile

import pytest
from starlette.testclient import TestClient

from tests import stub_telemetry

from app import db
from app.main import app
from app.schemas.referral import (
    Assessment,
    Background,
    ExtractedReferral,
    PatientDemographics,
    Recommendation,
    Situation,
    Vitals,
)

requires_live_provider = pytest.mark.skipif(
    not os.environ.get("OPENROUTER_API_KEY")
    or os.environ.get("OPENROUTER_API_KEY", "").strip() == "your_key_here"
    or os.environ.get("RUN_OPENROUTER_INTEGRATION_TESTS") != "1",
    reason="Live OpenRouter integration test disabled (set RUN_OPENROUTER_INTEGRATION_TESTS=1 and OPENROUTER_API_KEY)",
)

DEMO_PASSWORD = os.environ.get("CLINBRIDGE_DEMO_PASSWORD", "ClinBridgeDemo#2026")


@pytest.fixture(scope="module")
def api():
    """In-process API client on an isolated temp database."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        temp_path = f.name

    old_env = {
        key: os.environ.get(key)
        for key in ("DATABASE_URL", "CLINBRIDGE_ENVIRONMENT", "CLINBRIDGE_DEMO_PASSWORD")
    }
    os.environ["DATABASE_URL"] = f"sqlite:///{temp_path}"
    os.environ["CLINBRIDGE_ENVIRONMENT"] = "test"
    os.environ["CLINBRIDGE_DEMO_PASSWORD"] = DEMO_PASSWORD
    try:
        db.init_db()
        with TestClient(app) as client:
            login_resp = client.post(
                "/api/auth/login",
                json={"username": "admin", "password": DEMO_PASSWORD},
            )
            assert login_resp.status_code == 200, f"Demo login failed: {login_resp.text}"
            token = login_resp.json()["token"]
            client.headers.update({"Authorization": f"Bearer {token}"})
            yield client
    finally:
        for key, value in old_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        try:
            os.unlink(temp_path)
        except OSError:
            pass


def _ex(
    age=None,
    sex=None,
    reason=None,
    history=None,
    medications=None,
    allergies=None,
    bp=None,
    spo2=None,
    referred_to=None,
    contact=None,
):
    return ExtractedReferral(
        patient=PatientDemographics(patient_age=age, patient_sex=sex),
        situation=Situation(reason_for_referral=reason, urgency_source="not_documented"),
        background=Background(history=history, medications=medications or [], allergies=allergies or []),
        assessment=Assessment(vitals=Vitals(blood_pressure=bp, spo2=spo2)),
        recommendation=Recommendation(referred_to=referred_to, referring_physician_contact=contact),
    )


# Deterministic extraction stubs keyed to the fixed raw_text payloads used by
# this suite. Anything unmatched returns an empty extraction (all fields
# absent) so unknown inputs still exercise the missing-field path honestly.
_EXTRACTION_STUBS = {
    "67-year-old female referred for chest pain. History of hypertension. Refer to cardiology.": _ex(
        age=67, sex="female", reason="chest pain", history="hypertension", referred_to="cardiology"
    ),
    "54-year-old male, community-acquired pneumonia. Penicillin allergy documented. Current medication: amoxicillin 500mg TDS. Refer to internal medicine — Dr. Rao, +91-98xxxxxx.": _ex(
        age=54, sex="male", reason="community-acquired pneumonia",
        medications=["amoxicillin 500mg TDS"], allergies=["Penicillin"],
        referred_to="internal medicine", contact="Dr. Rao, +91-98xxxxxx",
    ),
    "Patient aged 67 presenting with fatigue and unintentional weight loss. BP 138/86, on levothyroxine. Later documented age 61, referred to endocrinology.": _ex(
        age=67, reason="fatigue and unintentional weight loss", history=None,
        medications=["levothyroxine"], bp="138/86", referred_to="endocrinology",
    ),
    "67F c/o CP. Hx HTN + DM. BP 160/100, SpO2 91%. On ASA + metformin. Allergy: PCN. Refer cardio.": _ex(
        age=67, sex="female", reason="CP", history="HTN + DM",
        medications=["ASA", "metformin"], allergies=["PCN"],
        bp="160/100", spo2="91%", referred_to="cardio",
    ),
    "45-year-old male with abdominal pain. Refer to general surgery.": _ex(
        age=45, sex="male", reason="abdominal pain", referred_to="general surgery"
    ),
}


@pytest.fixture(autouse=True)
def stub_extraction(monkeypatch):
    """Keep ordinary regression runs offline: no real provider calls."""
    import app.api.referrals as referral_api

    def fake_extract(raw_text: str):
        extracted = _EXTRACTION_STUBS.get(raw_text.strip(), ExtractedReferral())
        return extracted, stub_telemetry()

    monkeypatch.setattr(referral_api, "extract_clinical_fields_with_telemetry", fake_extract)


def test_health(api):
    r = api.get("/api/health")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "ok"
    assert data["service"] == "ClinBridge"


def test_list_referrals_returns_list(api):
    r = api.get("/api/referrals")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


def test_create_basic_missing_info(api):
    payload = {"raw_text": "67-year-old female referred for chest pain. History of hypertension. Refer to cardiology."}
    r = api.post("/api/referrals", json=payload)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["referral_id"].startswith("CLB-")
    ex = d["extracted"]
    assert ex["patient"]["patient_age"] == 67
    v = d["validation"]
    for f in ["vitals", "medications", "allergies", "investigations", "referring_physician_contact"]:
        assert f in v["missing_fields"], f"expected {f} in missing_fields, got {v['missing_fields']}"
    assert v["potential_conflicts"] == []
    assert isinstance(v["quality_score"], int) and 0 <= v["quality_score"] <= 100
    assert v["band"] == "needs_information"
    assert d["sbar"] and len(d["sbar"]) > 20
    assert d["status"] == "created"
    # persistence check
    lst = api.get("/api/referrals").json()
    assert any(x["referral_id"] == d["referral_id"] for x in lst)


def test_medication_allergy_conflict(api):
    payload = {"raw_text": "54-year-old male, community-acquired pneumonia. Penicillin allergy documented. Current medication: amoxicillin 500mg TDS. Refer to internal medicine — Dr. Rao, +91-98xxxxxx."}
    r = api.post("/api/referrals", json=payload)
    assert r.status_code == 200, r.text
    conflicts = r.json()["validation"]["potential_conflicts"]
    joined = " ".join(conflicts).lower()
    assert "penicillin" in joined and "amoxicillin" in joined and "clinician verification" in joined, f"conflicts={conflicts}"


def test_demographic_conflict(api):
    payload = {"raw_text": "Patient aged 67 presenting with fatigue and unintentional weight loss. BP 138/86, on levothyroxine. Later documented age 61, referred to endocrinology."}
    r = api.post("/api/referrals", json=payload)
    assert r.status_code == 200, r.text
    conflicts = r.json()["validation"]["potential_conflicts"]
    joined = " ".join(conflicts).lower()
    assert "demographic" in joined, f"conflicts={conflicts}"


def test_shorthand_extraction(api):
    payload = {"raw_text": "67F c/o CP. Hx HTN + DM. BP 160/100, SpO2 91%. On ASA + metformin. Allergy: PCN. Refer cardio."}
    r = api.post("/api/referrals", json=payload)
    assert r.status_code == 200, r.text
    ex = r.json()["extracted"]
    assert ex["patient"]["patient_age"] == 67
    assert ex["assessment"]["vitals"]["blood_pressure"] is not None
    allergies_joined = " ".join(ex["background"]["allergies"]).lower()
    assert "pcn" in allergies_joined or "penicillin" in allergies_joined, f"allergies={ex['background']['allergies']}"


def test_get_approve_and_status_flow(api):
    payload = {"raw_text": "45-year-old male with abdominal pain. Refer to general surgery."}
    r = api.post("/api/referrals", json=payload)
    assert r.status_code == 200
    rid = r.json()["referral_id"]

    g = api.get(f"/api/referrals/{rid}")
    assert g.status_code == 200
    assert g.json()["referral_id"] == rid

    ap = api.post(f"/api/referrals/{rid}/approve", json={"edited_sbar": "EDITED"})
    assert ap.status_code == 200

    g2 = api.get(f"/api/referrals/{rid}").json()
    assert g2["status"] == "approved"
    assert g2["sbar"] == "EDITED"

    ps = api.patch(f"/api/referrals/{rid}/status", params={"status": "sent"})
    assert ps.status_code == 200
    assert ps.json()["status"] == "sent"

    bad = api.patch(f"/api/referrals/{rid}/status", params={"status": "invalid"})
    assert bad.status_code == 400


def test_preview_does_not_persist(api):
    """Preview endpoint must run analysis without creating referral rows."""
    before = api.get("/api/referrals").json()
    payload = {"raw_text": "67-year-old female referred for chest pain. History of hypertension. Refer to cardiology."}
    r = api.post("/api/referrals/preview", json=payload)
    assert r.status_code == 200, r.text
    after = api.get("/api/referrals").json()
    assert len(after) == len(before)
    assert r.json()["raw_text"] == payload["raw_text"]


def test_manual_intake_endpoints(api):
    """Manual intake creates a persisted referral without any provider call."""
    payload = {
        "patient_age": 58,
        "patient_sex": "male",
        "reason_for_referral": "Persistent cough and weight loss",
        "clinical_history": "20 pack-year smoking history",
        "medications": ["budesonide inhaler"],
        "allergies": [],
        "destination_text": "Pulmonology",
        "referring_physician_contact": "Dr. Test, +91-90000-00000",
    }
    r = api.post("/api/referrals/manual", json=payload)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["status"] == "created"
    assert d["extracted"]["patient"]["patient_age"] == 58
    assert "pulmonology" in (d["extracted"]["recommendation"]["referred_to"] or "").lower()

    prev = api.post("/api/referrals/manual/preview", json=payload)
    assert prev.status_code == 200
    # preview must not persist
    lst = api.get("/api/referrals").json()
    assert sum(1 for x in lst if x["referral_id"] == d["referral_id"]) == 1


def test_requires_authentication(api):
    anon = TestClient(app)
    assert anon.get("/api/referrals").status_code == 401
    assert anon.post("/api/referrals/manual", json={}).status_code == 401


@requires_live_provider
def test_live_provider_extraction(api):
    """
    Environment-dependent integration test: exercises the REAL OpenRouter
    extraction provider through the in-process app. Only runs when
    RUN_OPENROUTER_INTEGRATION_TESTS=1 and a real OPENROUTER_API_KEY is set.
    """
    import app.api.referrals as referral_api
    from app.services.extractor import extract_clinical_fields_with_telemetry as real_extract

    # Undo the autouse stub for this test only.
    referral_api.extract_clinical_fields_with_telemetry = real_extract
    try:
        r = api.post("/api/referrals", json={"raw_text": "45-year-old male with abdominal pain. Refer to general surgery."})
        assert r.status_code == 200, r.text
        assert r.json()["extracted"]["patient"]["patient_age"] == 45
    finally:
        # Re-apply the deterministic stub so later tests stay offline.
        referral_api.extract_clinical_fields_with_telemetry = lambda _t: (_EXTRACTION_STUBS.get(_t.strip(), ExtractedReferral()), stub_telemetry())
