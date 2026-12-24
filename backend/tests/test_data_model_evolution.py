"""
ClinBridge — Phase B.2 Data Model Evolution & Backfill Tests

Verifies:
1. Schema initialization and idempotency (running init_db multiple times).
2. Non-destructive migration: existing legacy JSON referral records are safely backfilled.
3. Canonical normalized columns are populated correctly.
4. Reads reconstruct the expected ReferralRecord shape from normalized columns.
5. Clinical safety invariants: missing allergies stay '[]', missing diagnosis stays None.
6. Department and ReferralAssignment relations function correctly.
7. Audit events and version histories remain intact across updates.
"""

import json
import os
import tempfile
import pytest
from app import db
from app.schemas.referral import (
    ReferralRecord,
    ExtractedReferral,
    ValidationResult,
    Situation,
    Background,
    Assessment,
    Recommendation,
    PatientDemographics,
    Vitals,
)
from app.schemas.entities import Department, ReferralAssignment


@pytest.fixture
def isolated_db(monkeypatch):
    """Creates a temporary isolated SQLite database for data model testing."""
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


def test_schema_initialization_and_idempotency(isolated_db):
    """Verify that init_db() creates all tables and can run multiple times without error."""
    # Run init_db a second time to ensure idempotency
    db.init_db()

    with db.get_connection() as conn:
        tables = [
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        ]
        assert "referrals" in tables
        assert "departments" in tables
        assert "referral_assignments" in tables
        assert "referral_events" in tables
        assert "referral_versions" in tables
        assert "clinics" in tables
        assert "doctors" in tables
        assert "patients" in tables
        assert "users" in tables

        # Verify columns in referrals
        cols = [row["name"] for row in conn.execute("PRAGMA table_info(referrals)").fetchall()]
        assert "raw_source_text" in cols
        assert "structured_sbar" in cols
        assert "quality_score" in cols
        assert "allergies_json" in cols
        assert "medications_json" in cols
        assert "diagnosis_documented" in cols
        assert "is_demo" in cols


def test_legacy_json_backfill_and_canonical_columns(isolated_db):
    """
    Verify that an un-normalized legacy row with only 'data' JSON gets cleanly backfilled
    into normalized columns on init_db/backfill without data loss.
    """
    legacy_record = ReferralRecord(
        referral_id="CLB-LEGACY-01",
        raw_text="Patient 55M with acute shortness of breath and cough.",
        extracted=ExtractedReferral(
            patient=PatientDemographics(patient_age=55, patient_sex="male"),
            situation=Situation(reason_for_referral="Acute dyspnea", urgency_documented="urgent", urgency_source="document"),
            background=Background(history="COPD 5y", medications=["Salbutamol inhaler"], allergies=[]),
            assessment=Assessment(vitals=Vitals(spo2="91%", heart_rate="102"), investigations=["Chest X-Ray: Hyperinflation"], diagnosis_documented="COPD Exacerbation"),
            recommendation=Recommendation(referred_to="Pulmonology", referring_physician_contact="Dr. Test (+91 99999 88888)", treatment_documented="Nebulization given"),
        ),
        validation=ValidationResult(
            quality_score=88,
            band="ready_for_review",
            missing_fields=[],
            potential_conflicts=[],
        ),
        sbar="SITUATION: Acute dyspnea... BACKGROUND: COPD...",
        status="reviewed",
        created_at="2026-09-10T10:00:00Z",
        created_by="dr.deshmukh",
        assigned_to="dr.rao",
        clinic_id="CLN-PUN-01",
    )

    with db.get_connection() as conn:
        conn.execute(
            "INSERT INTO referrals (referral_id, data, created_at, status) VALUES (?, ?, ?, NULL)",
            ("CLB-LEGACY-01", legacy_record.model_dump_json(), "2026-09-10T10:00:00Z"),
        )

    with db.get_connection() as conn:
        count = db.backfill_normalized_referrals(conn)
        assert count == 1

    reconstructed = db.get_referral("CLB-LEGACY-01")
    assert reconstructed is not None
    assert reconstructed.referral_id == "CLB-LEGACY-01"
    assert reconstructed.status == "reviewed"
    assert reconstructed.created_by == "dr.deshmukh"
    assert reconstructed.assigned_to == "dr.rao"
    assert reconstructed.extracted.situation.reason_for_referral == "Acute dyspnea"
    assert reconstructed.extracted.assessment.diagnosis_documented == "COPD Exacerbation"
    assert reconstructed.extracted.background.allergies == []
    assert reconstructed.validation.quality_score == 88

    assignments = db.list_referral_assignments("CLB-LEGACY-01")
    assert len(assignments) == 1
    assert assignments[0]["assigned_clinician_id"] == "dr.rao"


def test_clinical_safety_invariant_missing_data_is_never_negative_finding(isolated_db):
    """
    Clinical Safety Invariant:
    If a note does not document allergies or diagnosis, they MUST stay empty list / None,
    never fabricated into negative claims like 'No known allergies' or assumed diagnosis.
    """
    record = ReferralRecord(
        referral_id="CLB-SAFE-01",
        raw_text="Patient with unspecified chest pain.",
        extracted=ExtractedReferral(
            patient=PatientDemographics(patient_age=40, patient_sex="female"),
            situation=Situation(reason_for_referral="Chest pain", urgency_documented=None, urgency_source="not_documented"),
            background=Background(history=None, medications=[], allergies=[]),
            assessment=Assessment(vitals=Vitals(), investigations=[], diagnosis_documented=None),
            recommendation=Recommendation(referred_to="Cardiology", referring_physician_contact=None, treatment_documented=None),
        ),
        validation=ValidationResult(
            quality_score=45,
            band="requires_attention",
            missing_fields=["background.history", "background.allergies", "assessment.vitals"],
        ),
        sbar="SITUATION: Chest pain",
        status="created",
        created_at="2026-09-11T12:00:00Z",
        created_by="dr.deshmukh",
    )

    db.save_referral(record)

    fetched = db.get_referral("CLB-SAFE-01")
    assert fetched is not None
    assert fetched.extracted.background.allergies == []
    assert fetched.extracted.assessment.diagnosis_documented is None
    assert fetched.extracted.situation.urgency_source == "not_documented"

    with db.get_connection() as conn:
        row = conn.execute("SELECT * FROM referrals WHERE referral_id = 'CLB-SAFE-01'").fetchone()
        assert row["allergies_json"] == "[]"
        assert row["diagnosis_documented"] is None
        assert row["urgency_source"] == "not_documented"


def test_departments_and_assignments_crud(isolated_db):
    """Verify Department and ReferralAssignment entities."""
    depts = db.list_departments("CLN-PUN-01")
    assert len(depts) >= 2
    dept_names = [d["name"] for d in depts]
    assert "Cardiology" in dept_names
    assert "Internal Medicine" in dept_names

    new_dept = Department(
        id="DEP-TEST-01",
        clinic_id="CLN-PUN-01",
        name="Neurology",
        specialty_code="NEURO",
        phone="+91 20 2544 9999",
        email="neuro@kothrudcare.in",
        is_active=True,
    )
    saved_dept = db.save_department(new_dept)
    assert saved_dept["name"] == "Neurology"

    retrieved = db.get_department("DEP-TEST-01")
    assert retrieved is not None
    assert retrieved["specialty_code"] == "NEURO"
