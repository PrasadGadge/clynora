"""
ClinBridge — SQLite Database & Entity Persistence Layer

Provides normalized tables & canonical persistence for:
- referrals (AI-assisted clinical referrals with normalized fields + legacy JSON sync)
- departments (Specialties/departments within clinics/facilities)
- referral_assignments (Routing & clinician assignment tracking)
- clinics (Clinics / healthcare facilities in Pune, Maharashtra)
- doctors (Specialists linked to clinics & departments)
- patients (Patient records)
- appointments (Clinical appointments)
- users (Authentication + RBAC credentials)
- referral_events (Immutable audit trail)
- referral_versions (Immutable version history)

CANONICAL SOURCE OF TRUTH RULE (Phase B.2):
- Normalized columns in `referrals` are the primary source of truth for all reads and writes.
- `referrals.data` JSON is preserved as an active dual-write compatibility snapshot so legacy tooling and external integrations never break.
- Missing data is always stored as explicit NULL or empty array, preserving the clinical safety invariant: missing data != negative clinical assertion.
"""

import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Dict, Any
from app.schemas.referral import (
    ReferralRecord,
    ExtractedReferral,
    ValidationResult,
    Vitals,
    Situation,
    Background,
    Assessment,
    Recommendation,
    PatientDemographics,
    REQUIRED_FIELDS,
    ExtractionTelemetry,
    SbarEvidenceSet,
)
from app.schemas.entities import Clinic, Doctor, Patient, Appointment, Department, ReferralAssignment
from app.auth import hash_password, ROLES
from app.config import load_settings


def _db_path() -> str:
    """
    Resolves DATABASE_URL at CALL time, not import time. This matters for
    tests: a module-level `DB_PATH = os.getenv(...)` constant would be
    frozen the first time `app.db` is imported by *any* test in the
    process, so a later test setting `os.environ["DATABASE_URL"]` to its
    own isolated temp file would silently have no effect.
    """
    return load_settings().database_url.replace("sqlite:///", "")


@contextmanager
def get_connection(connection: sqlite3.Connection | None = None):
    """Use an existing transaction connection or own a short transaction."""
    if connection is not None:
        yield connection
        return
    conn = sqlite3.connect(_db_path())
    conn.row_factory = sqlite3.Row
    # Enable foreign keys for SQLite connection
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _add_column_if_not_exists(conn: sqlite3.Connection, table: str, column_name: str, column_type: str, default: Optional[str] = None):
    """Safely adds a column to an existing table if it does not exist (idempotent DDL)."""
    cursor = conn.execute(f"PRAGMA table_info({table})")
    columns = [row["name"] for row in cursor.fetchall()]
    if column_name not in columns:
        default_clause = f" DEFAULT {default}" if default is not None else ""
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column_name} {column_type}{default_clause}")


def init_db():
    """
    Creates tables, applies non-destructive schema expansions, runs backfills,
    and seeds default Pune sample data if empty.
    """
    with get_connection() as conn:
        # Base referrals table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS referrals (
                referral_id TEXT PRIMARY KEY,
                data TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Phase B.2 Non-destructive schema expansion: Add normalized columns to referrals
        _add_column_if_not_exists(conn, "referrals", "patient_id", "TEXT")
        _add_column_if_not_exists(conn, "referrals", "referring_user_id", "TEXT")
        _add_column_if_not_exists(conn, "referrals", "origin_facility_id", "TEXT")
        _add_column_if_not_exists(conn, "referrals", "status", "TEXT")
        _add_column_if_not_exists(conn, "referrals", "raw_source_text", "TEXT")
        _add_column_if_not_exists(conn, "referrals", "structured_sbar", "TEXT")
        _add_column_if_not_exists(conn, "referrals", "reason_for_referral", "TEXT")
        _add_column_if_not_exists(conn, "referrals", "urgency_documented", "TEXT")
        _add_column_if_not_exists(conn, "referrals", "urgency_source", "TEXT", default="'not_documented'")
        _add_column_if_not_exists(conn, "referrals", "clinical_history", "TEXT")
        _add_column_if_not_exists(conn, "referrals", "medications_json", "TEXT", default="'[]'")
        _add_column_if_not_exists(conn, "referrals", "allergies_json", "TEXT", default="'[]'")
        _add_column_if_not_exists(conn, "referrals", "vitals_json", "TEXT", default="'{}'")
        _add_column_if_not_exists(conn, "referrals", "investigations_json", "TEXT", default="'[]'")
        _add_column_if_not_exists(conn, "referrals", "diagnosis_documented", "TEXT")
        _add_column_if_not_exists(conn, "referrals", "imaging_json", "TEXT", default="'[]'")
        _add_column_if_not_exists(conn, "referrals", "destination_text", "TEXT")
        _add_column_if_not_exists(conn, "referrals", "origin_contact_text", "TEXT")
        _add_column_if_not_exists(conn, "referrals", "treatment_documented", "TEXT")
        _add_column_if_not_exists(conn, "referrals", "quality_score", "INTEGER")
        _add_column_if_not_exists(conn, "referrals", "quality_band", "TEXT")
        _add_column_if_not_exists(conn, "referrals", "missing_fields_json", "TEXT", default="'[]'")
        _add_column_if_not_exists(conn, "referrals", "conflicts_json", "TEXT", default="'[]'")
        _add_column_if_not_exists(conn, "referrals", "sent_at", "TEXT")
        _add_column_if_not_exists(conn, "referrals", "acknowledged_at", "TEXT")
        _add_column_if_not_exists(conn, "referrals", "closed_at", "TEXT")
        _add_column_if_not_exists(conn, "referrals", "acknowledged_by", "TEXT")
        _add_column_if_not_exists(conn, "referrals", "closed_by", "TEXT")
        _add_column_if_not_exists(conn, "referrals", "rejection_reason", "TEXT")
        _add_column_if_not_exists(conn, "referrals", "is_demo", "INTEGER", default="0")

        # Clinics table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS clinics (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                address TEXT NOT NULL,
                locality TEXT NOT NULL,
                city TEXT DEFAULT 'Pune',
                state TEXT DEFAULT 'Maharashtra',
                pincode TEXT NOT NULL,
                phone TEXT NOT NULL,
                email TEXT NOT NULL,
                specialities TEXT NOT NULL,
                is_demo INTEGER NOT NULL DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        _add_column_if_not_exists(conn, "clinics", "is_demo", "INTEGER", default="0")

        # Departments table (New in Phase B.2)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS departments (
                id TEXT PRIMARY KEY,
                clinic_id TEXT NOT NULL,
                name TEXT NOT NULL,
                specialty_code TEXT,
                phone TEXT,
                email TEXT,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (clinic_id) REFERENCES clinics (id) ON DELETE CASCADE
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_departments_clinic_id ON departments(clinic_id)")

        # Doctors table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS doctors (
                id TEXT PRIMARY KEY,
                clinic_id TEXT NOT NULL,
                name TEXT NOT NULL,
                specialization TEXT NOT NULL,
                qualification TEXT NOT NULL,
                phone TEXT NOT NULL,
                email TEXT NOT NULL,
                availability TEXT NOT NULL,
                is_demo INTEGER NOT NULL DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (clinic_id) REFERENCES clinics (id) ON DELETE CASCADE
            )
        """)
        _add_column_if_not_exists(conn, "doctors", "is_demo", "INTEGER", default="0")

        # Patients table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS patients (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                age INTEGER NOT NULL,
                sex TEXT NOT NULL,
                phone TEXT NOT NULL,
                email TEXT,
                address TEXT NOT NULL,
                medical_history TEXT,
                allergies TEXT,
                is_demo INTEGER NOT NULL DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        _add_column_if_not_exists(conn, "patients", "is_demo", "INTEGER", default="0")

        # Appointments table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS appointments (
                id TEXT PRIMARY KEY,
                clinic_id TEXT NOT NULL,
                doctor_id TEXT NOT NULL,
                patient_name TEXT NOT NULL,
                patient_phone TEXT NOT NULL,
                patient_age INTEGER,
                patient_sex TEXT,
                appointment_date TEXT NOT NULL,
                appointment_time TEXT NOT NULL,
                reason TEXT NOT NULL,
                status TEXT DEFAULT 'scheduled',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (clinic_id) REFERENCES clinics (id) ON DELETE CASCADE,
                FOREIGN KEY (doctor_id) REFERENCES doctors (id) ON DELETE CASCADE
            )
        """)

        # Users table (authentication + RBAC)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                username TEXT PRIMARY KEY,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL,
                full_name TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                is_demo INTEGER NOT NULL DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        _add_column_if_not_exists(conn, "users", "is_demo", "INTEGER", default="0")
        _add_column_if_not_exists(conn, "users", "clinician_id", "TEXT")
        _add_column_if_not_exists(conn, "users", "clinic_id", "TEXT")

        # Referral Assignments table (New in Phase B.2)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS referral_assignments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                referral_id TEXT NOT NULL,
                target_clinic_id TEXT,
                target_department_id TEXT,
                assigned_clinician_id TEXT,
                assignment_status TEXT DEFAULT 'assigned',
                assigned_by_user_id TEXT,
                notes TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (referral_id) REFERENCES referrals (referral_id) ON DELETE CASCADE
            )
        """)

        # Referral audit trail — one immutable row per meaningful action.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS referral_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                referral_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                actor_username TEXT,
                actor_role TEXT,
                old_status TEXT,
                new_status TEXT,
                change_summary TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (referral_id) REFERENCES referrals (referral_id) ON DELETE CASCADE
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_referral_events_referral_id ON referral_events(referral_id)")
        _add_column_if_not_exists(conn, "referral_events", "metadata_json", "TEXT")

        # Referral version history — a full snapshot per edit, never overwritten.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS referral_versions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                referral_id TEXT NOT NULL,
                version_number INTEGER NOT NULL,
                data TEXT NOT NULL,
                actor_username TEXT,
                change_summary TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (referral_id) REFERENCES referrals (referral_id) ON DELETE CASCADE,
                UNIQUE(referral_id, version_number)
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_referral_versions_referral_id ON referral_versions(referral_id)")

        # Extraction attempt telemetry (Phase 2D) — metadata ONLY for
        # extraction runs that fail before a referral can be persisted.
        # Never stores raw referral text or provider payloads.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS extraction_attempts (
                attempt_id TEXT PRIMARY KEY,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                actor_username TEXT,
                extraction_method TEXT,
                provider TEXT,
                model TEXT,
                prompt_version TEXT,
                prompt_sha256 TEXT,
                extraction_version TEXT,
                parser_version TEXT,
                attempts INTEGER DEFAULT 0,
                duration_ms REAL,
                outcome TEXT,
                error_category TEXT,
                correlation_id TEXT
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_extraction_attempts_created ON extraction_attempts(created_at)")

        # Short-lived server-held analysis tokens (Phase 2D preview→create
        # consistency). Stores the full analysis payload server-side; the
        # client receives only the opaque token. One-time consumption,
        # owner-bound, expiring — content never enters browser storage.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS analysis_tokens (
                token_id TEXT PRIMARY KEY,
                token_hash TEXT NOT NULL UNIQUE,
                owner_username TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                expires_at TEXT NOT NULL,
                consumed_at TEXT,
                referral_id TEXT
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_analysis_tokens_owner ON analysis_tokens(owner_username)")

        # Additional query performance indexes for normalized schema
        conn.execute("CREATE INDEX IF NOT EXISTS idx_referrals_status ON referrals(status)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_referrals_created_at ON referrals(created_at)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_referrals_patient_id ON referrals(patient_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_referrals_referring_user ON referrals(referring_user_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_referrals_quality_band ON referrals(quality_band)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_assignments_referral_id ON referral_assignments(referral_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_assignments_clinician ON referral_assignments(assigned_clinician_id)")

        # Seed initial Pune clinics and doctors if table is empty
        clinic_count = conn.execute("SELECT COUNT(*) as count FROM clinics").fetchone()["count"]
        if clinic_count == 0:
            seed_pune_data(conn)

        # Seed demo accounts (one per role) if the users table is empty.
        user_count = conn.execute("SELECT COUNT(*) as count FROM users").fetchone()["count"]
        if user_count == 0 and load_settings().environment in {"development", "test"}:
            seed_demo_users(conn)
        else:
            _link_demo_user_relationships(conn)

        # Execute non-destructive backfill for legacy JSON rows if any exist
        backfill_normalized_referrals(conn)


def backfill_normalized_referrals(conn: sqlite3.Connection) -> int:
    """
    Non-destructive backfill routine:
    For every referral row where the normalized 'status' is NULL,
    deserializes the legacy JSON data, maps the attributes to canonical normalized
    columns, and preserves the original JSON snapshot in the data column.
    """
    rows = conn.execute("SELECT referral_id, data, status FROM referrals").fetchall()
    backfilled_count = 0

    for row in rows:
        if row["status"] is not None:
            continue

        raw_json = row["data"]
        if not raw_json:
            continue

        try:
            d = json.loads(raw_json)
            rec = ReferralRecord.model_validate(d)
        except Exception:
            continue

        extracted = rec.extracted
        val = rec.validation

        # Safely resolve patient_id if matching a known patient without guessing
        patient_id = None
        if extracted.patient.patient_age is not None and extracted.patient.patient_sex is not None:
            pat_matches = conn.execute(
                "SELECT id, name FROM patients WHERE age = ? AND LOWER(sex) = LOWER(?)",
                (extracted.patient.patient_age, extracted.patient.patient_sex)
            ).fetchall()
            for p in pat_matches:
                if p["name"].lower() in rec.raw_text.lower():
                    patient_id = p["id"]
                    break

        meds_json = json.dumps(extracted.background.medications) if extracted.background.medications else "[]"
        allergies_json = json.dumps(extracted.background.allergies) if extracted.background.allergies else "[]"
        vitals_json = json.dumps(extracted.assessment.vitals.model_dump()) if extracted.assessment.vitals else "{}"
        investigations_json = json.dumps(extracted.assessment.investigations) if extracted.assessment.investigations else "[]"
        imaging_json = json.dumps(extracted.assessment.imaging) if extracted.assessment.imaging else "[]"
        missing_fields_json = json.dumps(val.missing_fields) if val.missing_fields else "[]"
        conflicts_json = json.dumps(val.potential_conflicts) if val.potential_conflicts else "[]"

        is_demo_val = 1 if getattr(rec, "is_demo", False) or (rec.referral_id or "").startswith("DEMO") else 0

        conn.execute("""
            UPDATE referrals SET
                patient_id = ?,
                referring_user_id = ?,
                origin_facility_id = ?,
                status = ?,
                raw_source_text = ?,
                structured_sbar = ?,
                reason_for_referral = ?,
                urgency_documented = ?,
                urgency_source = ?,
                clinical_history = ?,
                medications_json = ?,
                allergies_json = ?,
                vitals_json = ?,
                investigations_json = ?,
                diagnosis_documented = ?,
                imaging_json = ?,
                destination_text = ?,
                origin_contact_text = ?,
                treatment_documented = ?,
                quality_score = ?,
                quality_band = ?,
                missing_fields_json = ?,
                conflicts_json = ?,
                sent_at = ?,
                acknowledged_at = ?,
                closed_at = ?,
                acknowledged_by = ?,
                closed_by = ?,
                rejection_reason = ?,
                is_demo = ?
            WHERE referral_id = ?
        """, (
            patient_id,
            rec.created_by,
            rec.clinic_id,
            rec.status,
            rec.raw_text,
            rec.sbar,
            extracted.situation.reason_for_referral,
            extracted.situation.urgency_documented,
            extracted.situation.urgency_source,
            extracted.background.history,
            meds_json,
            allergies_json,
            vitals_json,
            investigations_json,
            extracted.assessment.diagnosis_documented,
            imaging_json,
            extracted.recommendation.referred_to,
            extracted.recommendation.referring_physician_contact,
            extracted.recommendation.treatment_documented,
            val.quality_score,
            val.band,
            missing_fields_json,
            conflicts_json,
            rec.sent_at,
            rec.acknowledged_at,
            rec.closed_at,
            rec.acknowledged_by,
            rec.closed_by,
            rec.rejection_reason,
            is_demo_val,
            rec.referral_id,
        ))

        # Backfill assignment where assigned_to was set
        if rec.assigned_to:
            existing_assign = conn.execute(
                "SELECT id FROM referral_assignments WHERE referral_id = ?",
                (rec.referral_id,)
            ).fetchone()
            if not existing_assign:
                conn.execute("""
                    INSERT INTO referral_assignments (referral_id, assigned_clinician_id, assignment_status, created_at)
                    VALUES (?, ?, 'assigned', COALESCE(?, CURRENT_TIMESTAMP))
                """, (rec.referral_id, rec.assigned_to, rec.created_at))

        backfilled_count += 1

    return backfilled_count


def seed_pune_data(conn: sqlite3.Connection):
    """Seeds clinics, departments, doctors, patients, and initial appointments in Pune, Maharashtra."""
    clinics_data = [
        ("CLN-PUN-01", "Kothrud Care Speciality Clinic", "Plot 42, Paud Road, Near Vanaz Metro Station, Kothrud, Pune, Maharashtra 411038", "Kothrud", "Pune", "Maharashtra", "411038", "+91 20 2544 1234", "kothrud.care@clinics.in", json.dumps(["Cardiology", "Internal Medicine", "General Medicine"]), 1),
        ("CLN-PUN-02", "Baner Multi-Speciality Health Center", "S.No 84/1, Baner-Pashan Link Road, Baner, Pune, Maharashtra 411045", "Baner", "Pune", "Maharashtra", "411045", "+91 20 2729 5678", "contact@banerhealth.in", json.dumps(["Cardiology", "Orthopedics", "Pulmonology"]), 1),
        ("CLN-PUN-03", "Hinjewadi Tech-City Medicare", "Phase 1, Near Infosys Circle, Hinjewadi IT Park, Pune, Maharashtra 411057", "Hinjewadi", "Pune", "Maharashtra", "411057", "+91 20 6699 4321", "hinjewadi.medicare@clinics.in", json.dumps(["Internal Medicine", "Endocrinology", "General Surgery"]), 1),
        ("CLN-PUN-04", "Viman Nagar Medical Center", "Symbiosis Road, Near Phoenix Mall, Viman Nagar, Pune, Maharashtra 411014", "Viman Nagar", "Pune", "Maharashtra", "411014", "+91 20 4123 7890", "care@vimannagar-med.in", json.dumps(["Pulmonology", "General Medicine", "Cardiology"]), 1),
        ("CLN-PUN-05", "Shivajinagar Heart & Multi-Care Hospital", "FC Road, Deccan Gymkhana, Shivajinagar, Pune, Maharashtra 411005", "Shivajinagar", "Pune", "Maharashtra", "411005", "+91 20 2553 9000", "info@shivajinagarheart.in", json.dumps(["Cardiology", "General Surgery", "Internal Medicine"]), 1),
        ("CLN-PUN-06", "Kalyani Nagar Wellness & Endocrine Clinic", "East Avenue, Near Jogger's Park, Kalyani Nagar, Pune, Maharashtra 411006", "Kalyani Nagar", "Pune", "Maharashtra", "411006", "+91 20 2665 1122", "wellness@kalyaninagar.in", json.dumps(["Endocrinology", "Diabetology", "Internal Medicine"]), 1),
    ]

    conn.executemany("""
        INSERT INTO clinics (id, name, address, locality, city, state, pincode, phone, email, specialities, is_demo)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, clinics_data)

    departments_data = [
        ("DEP-PUN-01-CARD", "CLN-PUN-01", "Cardiology", "CARD", "+91 20 2544 1235", "cardiology@kothrudcare.in", 1),
        ("DEP-PUN-01-MED", "CLN-PUN-01", "Internal Medicine", "MED", "+91 20 2544 1236", "medicine@kothrudcare.in", 1),
        ("DEP-PUN-02-CARD", "CLN-PUN-02", "Cardiology", "CARD", "+91 20 2729 5679", "cardiology@banerhealth.in", 1),
        ("DEP-PUN-02-ORTHO", "CLN-PUN-02", "Orthopedics", "ORTHO", "+91 20 2729 5680", "ortho@banerhealth.in", 1),
        ("DEP-PUN-03-ENDO", "CLN-PUN-03", "Endocrinology", "ENDO", "+91 20 6699 4322", "endo@hinjewadi.in", 1),
        ("DEP-PUN-03-SURG", "CLN-PUN-03", "General Surgery", "SURG", "+91 20 6699 4323", "surgery@hinjewadi.in", 1),
        ("DEP-PUN-04-PULM", "CLN-PUN-04", "Pulmonology", "PULM", "+91 20 4123 7891", "pulm@vimannagar-med.in", 1),
        ("DEP-PUN-05-CARD", "CLN-PUN-05", "Cardiology", "CARD", "+91 20 2553 9001", "cardiology@shivajinagarheart.in", 1),
        ("DEP-PUN-06-ENDO", "CLN-PUN-06", "Endocrinology", "ENDO", "+91 20 2665 1123", "endo@kalyaninagar.in", 1),
    ]

    conn.executemany("""
        INSERT INTO departments (id, clinic_id, name, specialty_code, phone, email, is_active)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, departments_data)

    doctors_data = [
        ("DOC-PUN-01", "CLN-PUN-01", "Dr. Aarti Deshmukh", "Cardiology", "MBBS, MD (Medicine), DM (Cardiology) — Gold Medalist, BJ Medical College", "+91 98220 11234", "dr.aarti.deshmukh@kothrudcare.in", "Mon-Fri 09:00 - 13:00", 1),
        ("DOC-PUN-02", "CLN-PUN-01", "Dr. Rajesh Kulkarni", "Internal Medicine", "MBBS, MD (Internal Medicine), FACP", "+91 98220 22345", "dr.rajesh.kulkarni@kothrudcare.in", "Mon-Sat 10:00 - 16:00", 1),
        ("DOC-PUN-03", "CLN-PUN-02", "Dr. Vikram Joshi", "Orthopedics", "MBBS, MS (Orthopedics), M.Ch (Joint Replacement)", "+91 98220 33456", "dr.vikram.joshi@banerhealth.in", "Tue-Sat 11:00 - 18:00", 1),
        ("DOC-PUN-04", "CLN-PUN-02", "Dr. Sunita Patil", "Cardiology", "MBBS, MD, DNB (Cardiology)", "+91 98220 44567", "dr.sunita.patil@banerhealth.in", "Mon-Fri 14:00 - 19:00", 1),
        ("DOC-PUN-05", "CLN-PUN-03", "Dr. Amit Shinde", "Endocrinology", "MBBS, MD, DM (Endocrinology & Diabetology)", "+91 98220 55678", "dr.amit.shinde@hinjewadi.in", "Mon-Fri 09:30 - 15:30", 1),
        ("DOC-PUN-06", "CLN-PUN-03", "Dr. Meera Gokhale", "General Surgery", "MBBS, MS (General & Laparoscopic Surgery)", "+91 98220 66789", "dr.meera.gokhale@hinjewadi.in", "Mon-Sat 11:00 - 17:00", 1),
        ("DOC-PUN-07", "CLN-PUN-04", "Dr. Anand Kute", "Pulmonology", "MBBS, MD (Chest & Pulmonary Medicine)", "+91 98220 77890", "dr.anand.kute@vimannagar.in", "Mon-Sat 10:00 - 16:00", 1),
        ("DOC-PUN-08", "CLN-PUN-05", "Dr. Vivek Rao", "Cardiology", "MBBS, MD, DM (Interventional Cardiology)", "+91 98220 88901", "dr.vivek.rao@shivajinagarheart.in", "Mon-Fri 08:30 - 14:00", 1),
        ("DOC-PUN-09", "CLN-PUN-06", "Dr. Neha Bapat", "Endocrinology", "MBBS, MD, DNB (Endocrinology)", "+91 98220 99012", "dr.neha.bapat@kalyaninagar.in", "Mon-Fri 10:00 - 16:00", 1),
    ]

    conn.executemany("""
        INSERT INTO doctors (id, clinic_id, name, specialization, qualification, phone, email, availability, is_demo)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, doctors_data)

    patients_data = [
        ("PAT-PUN-01", "Suresh Tendulkar", 67, "male", "+91 98220 99887", "suresh.t@gmail.com", "Paud Road, Kothrud, Pune", "Hypertension (10 yrs)", "Penicillin", 1),
        ("PAT-PUN-02", "Anjali Kulkarni", 54, "female", "+91 98220 88776", "anjali.k@yahoo.com", "Phase 1, Hinjewadi, Pune", "Type 2 Diabetes", "None documented", 1),
        ("PAT-PUN-03", "Prakash Deshpande", 45, "male", "+91 98220 77665", "prakash.d@outlook.com", "Deccan Gymkhana, Pune", "Asthma, GERD", "Sulfa drugs", 1),
    ]

    conn.executemany("""
        INSERT INTO patients (id, name, age, sex, phone, email, address, medical_history, allergies, is_demo)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, patients_data)

    appointments_data = [
        ("APT-PUN-01", "CLN-PUN-01", "DOC-PUN-01", "Suresh Tendulkar", "+91 98220 99887", 67, "male", "2026-09-05", "10:30 AM", "Cardiac Evaluation - Chest Pain Followup", "scheduled"),
        ("APT-PUN-02", "CLN-PUN-03", "DOC-PUN-05", "Anjali Kulkarni", "+91 98220 88776", 54, "female", "2026-09-06", "11:00 AM", "Endocrine Consultation - Glycemic Control", "scheduled"),
    ]

    conn.executemany("""
        INSERT INTO appointments (id, clinic_id, doctor_id, patient_name, patient_phone, patient_age, patient_sex, appointment_date, appointment_time, reason, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, appointments_data)


def seed_demo_users(conn: sqlite3.Connection):
    """
    Seeds one demo account per role for the SIH demo/local dev. These are
    NOT production credentials — DEMO_PASSWORD is read from the environment.
    """
    demo_password = load_settings().demo_password.get_secret_value()
    demo_accounts = [
        ("admin", "admin", "Admin User", 1, None, None),
        ("dr.deshmukh", "referring_clinician", "Dr. Aarti Deshmukh", 1, "DOC-PUN-01", "CLN-PUN-01"),
        ("dr.rao", "receiving_clinician", "Dr. Vivek Rao", 1, "DOC-PUN-08", "CLN-PUN-05"),
        ("coordinator1", "coordinator", "Priya Coordinator", 1, None, None),
    ]
    rows = [
        (username, hash_password(demo_password), role, full_name, is_demo, clinician_id, clinic_id)
        for username, role, full_name, is_demo, clinician_id, clinic_id in demo_accounts
    ]
    conn.executemany(
        "INSERT INTO users (username, password_hash, role, full_name, is_demo, clinician_id, clinic_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
        rows,
    )


def _link_demo_user_relationships(conn: sqlite3.Connection) -> None:
    """Non-destructive: attach clinician/clinic IDs to known demo accounts if missing."""
    links = [
        ("dr.deshmukh", "DOC-PUN-01", "CLN-PUN-01"),
        ("dr.rao", "DOC-PUN-08", "CLN-PUN-05"),
    ]
    for username, clinician_id, clinic_id in links:
        conn.execute(
            """
            UPDATE users
            SET clinician_id = COALESCE(clinician_id, ?),
                clinic_id = COALESCE(clinic_id, ?)
            WHERE username = ?
            """,
            (clinician_id, clinic_id, username),
        )


# ===== User / Auth Operations =====

def get_user(username: str) -> Optional[Dict[str, Any]]:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        return dict(row) if row else None


def create_user(
    username: str,
    password_hash: str,
    role: str,
    full_name: str,
    is_demo: int = 0,
    clinician_id: Optional[str] = None,
    clinic_id: Optional[str] = None,
) -> Dict[str, Any]:
    if role not in ROLES:
        raise ValueError(f"Invalid role '{role}'. Must be one of {ROLES}")
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO users (username, password_hash, role, full_name, is_demo, clinician_id, clinic_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (username, password_hash, role, full_name, is_demo, clinician_id, clinic_id),
        )
        row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        return dict(row)


# ===== Referral Audit Trail =====

def record_referral_event(
    referral_id: str,
    event_type: str,
    actor_username: Optional[str] = None,
    actor_role: Optional[str] = None,
    old_status: Optional[str] = None,
    new_status: Optional[str] = None,
    change_summary: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
    connection: sqlite3.Connection | None = None,
) -> None:
    with get_connection(connection) as conn:
        conn.execute(
            """
            INSERT INTO referral_events
                (referral_id, event_type, actor_username, actor_role, old_status, new_status, change_summary, metadata_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                referral_id,
                event_type,
                actor_username,
                actor_role,
                old_status,
                new_status,
                change_summary,
                json.dumps(metadata) if metadata is not None else None,
            ),
        )


def list_referral_events(referral_id: str) -> List[Dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM referral_events WHERE referral_id = ? ORDER BY id ASC",
            (referral_id,),
        ).fetchall()
        events = []
        for r in rows:
            d = dict(r)
            if d.get("metadata_json"):
                try:
                    d["metadata"] = json.loads(d["metadata_json"])
                except Exception:
                    d["metadata"] = None
            else:
                d["metadata"] = None
            events.append(d)
        return events


# ===== Extraction Telemetry & Analysis Tokens (Phase 2D) =====

def record_extraction_attempt(
    telemetry: "ExtractionTelemetry",
    actor_username: Optional[str] = None,
    correlation_id: Optional[str] = None,
    connection: sqlite3.Connection | None = None,
) -> None:
    """
    Persists metadata-only telemetry for an extraction attempt that failed
    before a referral could be created. Stores NO raw referral text and NO
    provider payloads — only provider/model/version/latency/outcome fields.
    """
    with get_connection(connection) as conn:
        conn.execute(
            """
            INSERT INTO extraction_attempts
                (attempt_id, actor_username, extraction_method, provider, model,
                 prompt_version, prompt_sha256, extraction_version, parser_version,
                 attempts, duration_ms, outcome, error_category, correlation_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                telemetry.run_id,
                actor_username,
                telemetry.extraction_method,
                telemetry.provider,
                telemetry.model,
                telemetry.prompt_version,
                telemetry.prompt_sha256,
                telemetry.extraction_version,
                telemetry.parser_version,
                telemetry.attempts,
                telemetry.duration_ms,
                telemetry.outcome,
                telemetry.error_category,
                correlation_id,
            ),
        )


def list_extraction_attempts(limit: int = 100) -> List[Dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM extraction_attempts ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]


ANALYSIS_TOKEN_TTL_SECONDS = 900  # 15 minutes


def create_analysis_token(
    owner_username: str,
    payload: Dict[str, Any],
    connection: sqlite3.Connection | None = None,
) -> str:
    """
    Stores a preview analysis server-side and returns the opaque token.
    Only the SHA-256 of the token is persisted; the raw token is returned
    once to the caller. Expired tokens are opportunistically purged.
    """
    import hashlib
    import secrets

    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    token_id = uuid.uuid4().hex
    now = datetime.now(timezone.utc)
    expires = now + timedelta(seconds=ANALYSIS_TOKEN_TTL_SECONDS)

    with get_connection(connection) as conn:
        conn.execute(
            "DELETE FROM analysis_tokens WHERE expires_at < ?",
            (now.isoformat(),),
        )
        conn.execute(
            """
            INSERT INTO analysis_tokens
                (token_id, token_hash, owner_username, payload_json, expires_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (token_id, token_hash, owner_username, json.dumps(payload), expires.isoformat()),
        )
    return token


def consume_analysis_token(
    token: str,
    owner_username: str,
    referral_id: str,
    connection: sqlite3.Connection | None = None,
) -> Optional[Dict[str, Any]]:
    """
    Atomically consumes a token for its owner: verifies hash, ownership,
    expiry and single-use, then marks it consumed in the SAME transaction
    as the caller's referral write. Returns the stored payload dict, or
    None when the token is unknown/expired/consumed/foreign.
    """
    import hashlib

    if not token:
        return None
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = datetime.now(timezone.utc).isoformat()

    with get_connection(connection) as conn:
        row = conn.execute(
            """
            SELECT token_id, payload_json FROM analysis_tokens
            WHERE token_hash = ? AND owner_username = ? AND consumed_at IS NULL
              AND expires_at > ?
            """,
            (token_hash, owner_username, now),
        ).fetchone()
        if row is None:
            return None
        # Atomic single-consume: only one concurrent request can win.
        cur = conn.execute(
            """
            UPDATE analysis_tokens
            SET consumed_at = ?, referral_id = ?
            WHERE token_id = ? AND consumed_at IS NULL
            """,
            (now, referral_id, row["token_id"]),
        )
        if cur.rowcount != 1:
            return None
        try:
            return json.loads(row["payload_json"])
        except Exception:
            return None


# ===== Referral Version History =====

def save_referral_version(
    referral_id: str,
    record: ReferralRecord,
    actor_username: Optional[str] = None,
    change_summary: Optional[str] = None,
    connection: sqlite3.Connection | None = None,
) -> int:
    """Snapshots the current record as a new immutable version. Returns the version number."""
    with get_connection(connection) as conn:
        last = conn.execute(
            "SELECT MAX(version_number) as v FROM referral_versions WHERE referral_id = ?",
            (referral_id,),
        ).fetchone()["v"]
        next_version = (last or 0) + 1
        conn.execute(
            """
            INSERT INTO referral_versions (referral_id, version_number, data, actor_username, change_summary)
            VALUES (?, ?, ?, ?, ?)
            """,
            (referral_id, next_version, record.model_dump_json(), actor_username, change_summary),
        )
        return next_version


def list_referral_versions(referral_id: str) -> List[Dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, referral_id, version_number, actor_username, change_summary, created_at "
            "FROM referral_versions WHERE referral_id = ? ORDER BY version_number ASC",
            (referral_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def get_referral_version(referral_id: str, version_number: int) -> Optional[Dict[str, Any]]:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM referral_versions WHERE referral_id = ? AND version_number = ?",
            (referral_id, version_number),
        ).fetchone()
        if not row:
            return None
        d = dict(row)
        d["data"] = json.loads(d["data"])
        return d


# ===== Canonical Serialization / Deserialization Helpers =====

def _row_to_referral_record(row: sqlite3.Row) -> ReferralRecord:
    """
    Reconstructs ReferralRecord from database row.
    CANONICAL RULE: Normalized columns are the primary source of truth.
    Legacy JSON in `data` column is used only as fallback if normalized columns are absent.
    """
    # Check if normalized columns are populated
    if row["status"] is None and "data" in row.keys() and row["data"]:
        return ReferralRecord.model_validate(json.loads(row["data"]))

    vitals_dict = json.loads(row["vitals_json"]) if row["vitals_json"] else {}
    vitals = Vitals(**vitals_dict)

    situation = Situation(
        reason_for_referral=row["reason_for_referral"],
        urgency_documented=row["urgency_documented"],
        urgency_source=row["urgency_source"] or "not_documented",
    )
    background = Background(
        history=row["clinical_history"],
        medications=json.loads(row["medications_json"]) if row["medications_json"] else [],
        allergies=json.loads(row["allergies_json"]) if row["allergies_json"] else [],
    )
    assessment = Assessment(
        vitals=vitals,
        investigations=json.loads(row["investigations_json"]) if row["investigations_json"] else [],
        diagnosis_documented=row["diagnosis_documented"],
        imaging=json.loads(row["imaging_json"]) if row["imaging_json"] else [],
    )
    recommendation = Recommendation(
        referred_to=row["destination_text"],
        referring_physician_contact=row["origin_contact_text"],
        treatment_documented=row["treatment_documented"],
    )

    # Patient demographics (retained from legacy or normalized record)
    patient_age = None
    patient_sex = None
    if "data" in row.keys() and row["data"]:
        try:
            legacy_d = json.loads(row["data"])
            p_dem = legacy_d.get("extracted", {}).get("patient", {})
            patient_age = p_dem.get("patient_age")
            patient_sex = p_dem.get("patient_sex")
        except Exception:
            pass

    patient = PatientDemographics(
        patient_age=patient_age,
        patient_sex=patient_sex,
    )

    extracted = ExtractedReferral(
        patient=patient,
        situation=situation,
        background=background,
        assessment=assessment,
        recommendation=recommendation,
    )

    missing_fields = json.loads(row["missing_fields_json"]) if row["missing_fields_json"] else []
    conflicts = json.loads(row["conflicts_json"]) if row["conflicts_json"] else []

    missing_crit = sum(1 for f in missing_fields if f in REQUIRED_FIELDS)
    missing_opt = len(missing_fields) - missing_crit

    validation = ValidationResult(
        missing_fields=missing_fields,
        potential_conflicts=conflicts,
        quality_score=row["quality_score"] if row["quality_score"] is not None else 0,
        band=row["quality_band"] or "requires_attention",
        missing_critical_count=missing_crit,
        missing_optional_count=missing_opt,
        conflict_count=len(conflicts),
        base_score=100,
        possible_duplicates=[],
    )

    assigned_to = None
    if "assigned_to" in row.keys() and row["assigned_to"] is not None:
        assigned_to = row["assigned_to"]
    elif "data" in row.keys() and row["data"]:
        try:
            legacy_d = json.loads(row["data"])
            assigned_to = legacy_d.get("assigned_to")
        except Exception:
            pass

    intake_source = "manual"
    ai_extraction_status = None
    source_evidence = {}
    evidence_source_text = None
    extraction_telemetry = None
    sbar_evidence = None
    is_demo_flag = bool(row["is_demo"]) if "is_demo" in row.keys() and row["is_demo"] is not None else False
    if "data" in row.keys() and row["data"]:
        try:
            legacy_d = json.loads(row["data"])
            intake_source = legacy_d.get("intake_source") or intake_source
            ai_extraction_status = legacy_d.get("ai_extraction_status")
            source_evidence = legacy_d.get("source_evidence") or {}
            evidence_source_text = legacy_d.get("evidence_source_text")
            telemetry_raw = legacy_d.get("extraction_telemetry")
            if isinstance(telemetry_raw, dict):
                try:
                    extraction_telemetry = ExtractionTelemetry.model_validate(telemetry_raw)
                except Exception:
                    extraction_telemetry = None  # invalid telemetry never breaks referral reads
            sbar_evidence_raw = legacy_d.get("sbar_evidence")
            if isinstance(sbar_evidence_raw, dict):
                try:
                    sbar_evidence = SbarEvidenceSet.model_validate(sbar_evidence_raw)
                except Exception:
                    sbar_evidence = None  # invalid anchors never break referral reads
            if legacy_d.get("is_demo") is True:
                is_demo_flag = True
        except Exception:
            pass

    return ReferralRecord(
        referral_id=row["referral_id"],
        raw_text=row["raw_source_text"] or "",
        extracted=extracted,
        validation=validation,
        source_evidence=source_evidence if isinstance(source_evidence, dict) else {},
        evidence_source_text=evidence_source_text,
        sbar=row["structured_sbar"],
        status=row["status"] or "created",
        created_at=row["created_at"],
        sent_at=row["sent_at"],
        acknowledged_at=row["acknowledged_at"],
        closed_at=row["closed_at"],
        acknowledged_by=row["acknowledged_by"],
        closed_by=row["closed_by"],
        rejection_reason=row["rejection_reason"],
        created_by=row["referring_user_id"],
        assigned_to=assigned_to,
        clinic_id=row["origin_facility_id"],
        patient_id=row["patient_id"] if "patient_id" in row.keys() else None,
        intake_source=intake_source if intake_source in ("manual", "ai", "ai_fallback", "demo") else "manual",
        ai_extraction_status=ai_extraction_status,
        extraction_telemetry=extraction_telemetry,
        sbar_evidence=sbar_evidence,
        is_demo=is_demo_flag,
    )


# ===== Referral Operations =====

def save_referral(
    record: ReferralRecord,
    connection: sqlite3.Connection | None = None,
    sync_initial_assignment: bool = True,
) -> None:
    """
    Saves referral to canonical normalized columns and synchronizes compatibility
    JSON to 'data' column (dual-write). Also synchronizes referral_assignments.
    """
    extracted = record.extracted
    val = record.validation

    meds_json = json.dumps(extracted.background.medications) if extracted.background.medications else "[]"
    allergies_json = json.dumps(extracted.background.allergies) if extracted.background.allergies else "[]"
    vitals_json = json.dumps(extracted.assessment.vitals.model_dump()) if extracted.assessment.vitals else "{}"
    investigations_json = json.dumps(extracted.assessment.investigations) if extracted.assessment.investigations else "[]"
    imaging_json = json.dumps(extracted.assessment.imaging) if extracted.assessment.imaging else "[]"
    missing_fields_json = json.dumps(val.missing_fields) if val.missing_fields else "[]"
    conflicts_json = json.dumps(val.potential_conflicts) if val.potential_conflicts else "[]"

    is_demo_val = 1 if getattr(record, "is_demo", False) or (record.referral_id or "").startswith("DEMO") else 0

    with get_connection(connection) as conn:
        existing = conn.execute(
            "SELECT patient_id FROM referrals WHERE referral_id = ?",
            (record.referral_id,),
        ).fetchone()
        patient_id = record.patient_id if record.patient_id is not None else (existing["patient_id"] if existing else None)

        conn.execute("""
            INSERT INTO referrals (
                referral_id, data, created_at, updated_at,
                patient_id, referring_user_id, origin_facility_id, status,
                raw_source_text, structured_sbar, reason_for_referral,
                urgency_documented, urgency_source, clinical_history,
                medications_json, allergies_json, vitals_json, investigations_json,
                diagnosis_documented, imaging_json, destination_text, origin_contact_text,
                treatment_documented, quality_score, quality_band, missing_fields_json,
                conflicts_json, sent_at, acknowledged_at, closed_at,
                acknowledged_by, closed_by, rejection_reason, is_demo
            ) VALUES (
                ?, ?, COALESCE(?, CURRENT_TIMESTAMP), CURRENT_TIMESTAMP,
                ?, ?, ?, ?,
                ?, ?, ?,
                ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?, ?
            )
            ON CONFLICT(referral_id) DO UPDATE SET
                data = excluded.data,
                updated_at = CURRENT_TIMESTAMP,
                patient_id = COALESCE(excluded.patient_id, referrals.patient_id),
                referring_user_id = excluded.referring_user_id,
                origin_facility_id = excluded.origin_facility_id,
                status = excluded.status,
                raw_source_text = excluded.raw_source_text,
                structured_sbar = excluded.structured_sbar,
                reason_for_referral = excluded.reason_for_referral,
                urgency_documented = excluded.urgency_documented,
                urgency_source = excluded.urgency_source,
                clinical_history = excluded.clinical_history,
                medications_json = excluded.medications_json,
                allergies_json = excluded.allergies_json,
                vitals_json = excluded.vitals_json,
                investigations_json = excluded.investigations_json,
                diagnosis_documented = excluded.diagnosis_documented,
                imaging_json = excluded.imaging_json,
                destination_text = excluded.destination_text,
                origin_contact_text = excluded.origin_contact_text,
                treatment_documented = excluded.treatment_documented,
                quality_score = excluded.quality_score,
                quality_band = excluded.quality_band,
                missing_fields_json = excluded.missing_fields_json,
                conflicts_json = excluded.conflicts_json,
                sent_at = excluded.sent_at,
                acknowledged_at = excluded.acknowledged_at,
                closed_at = excluded.closed_at,
                acknowledged_by = excluded.acknowledged_by,
                closed_by = excluded.closed_by,
                rejection_reason = excluded.rejection_reason,
                is_demo = excluded.is_demo
        """, (
            record.referral_id,
            record.model_dump_json(),
            record.created_at,
            patient_id,
            record.created_by,
            record.clinic_id,
            record.status,
            record.raw_text,
            record.sbar,
            extracted.situation.reason_for_referral,
            extracted.situation.urgency_documented,
            extracted.situation.urgency_source,
            extracted.background.history,
            meds_json,
            allergies_json,
            vitals_json,
            investigations_json,
            extracted.assessment.diagnosis_documented,
            imaging_json,
            extracted.recommendation.referred_to,
            extracted.recommendation.referring_physician_contact,
            extracted.recommendation.treatment_documented,
            val.quality_score,
            val.band,
            missing_fields_json,
            conflicts_json,
            record.sent_at,
            record.acknowledged_at,
            record.closed_at,
            record.acknowledged_by,
            record.closed_by,
            record.rejection_reason,
            is_demo_val,
        ))

        # Initial assignment only — never overwrite assignment history in place.
        if sync_initial_assignment and record.assigned_to:
            existing_assign = conn.execute(
                "SELECT id FROM referral_assignments WHERE referral_id = ?",
                (record.referral_id,)
            ).fetchone()
            if not existing_assign:
                conn.execute(
                    "INSERT INTO referral_assignments (referral_id, assigned_clinician_id, assignment_status, created_at) VALUES (?, ?, 'assigned', CURRENT_TIMESTAMP)",
                    (record.referral_id, record.assigned_to)
                )


def get_referral(referral_id: str, connection: sqlite3.Connection | None = None) -> ReferralRecord | None:
    """Retrieves referral from canonical normalized columns (with fallback to JSON)."""
    with get_connection(connection) as conn:
        row = conn.execute(
            """
            SELECT r.*, a.assigned_clinician_id as assigned_to
            FROM referrals r
            LEFT JOIN referral_assignments a
              ON a.id = (
                SELECT MAX(a2.id) FROM referral_assignments a2
                WHERE a2.referral_id = r.referral_id
                  AND COALESCE(a2.assignment_status, 'assigned') NOT IN ('removed', 'superseded')
              )
            WHERE r.referral_id = ?
            """,
            (referral_id,)
        ).fetchone()
        if row is None:
            return None
        return _row_to_referral_record(row)


def list_all_referrals() -> list[ReferralRecord]:
    """Lists all referrals using canonical normalized columns ordered by created_at."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT r.*, a.assigned_clinician_id as assigned_to
            FROM referrals r
            LEFT JOIN referral_assignments a
              ON a.id = (
                SELECT MAX(a2.id) FROM referral_assignments a2
                WHERE a2.referral_id = r.referral_id
                  AND COALESCE(a2.assignment_status, 'assigned') NOT IN ('removed', 'superseded')
              )
            ORDER BY r.created_at ASC
            """
        ).fetchall()
        return [_row_to_referral_record(row) for row in rows]


def reset_demo_referrals(created_by: str) -> int:
    """Delete only demo referrals owned by one demo account and their history."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT referral_id FROM referrals WHERE is_demo = 1 AND referring_user_id = ?",
            (created_by,),
        ).fetchall()
        referral_ids = [row["referral_id"] for row in rows]
        for referral_id in referral_ids:
            conn.execute("DELETE FROM referral_events WHERE referral_id = ?", (referral_id,))
            conn.execute("DELETE FROM referral_versions WHERE referral_id = ?", (referral_id,))
            conn.execute("DELETE FROM referral_assignments WHERE referral_id = ?", (referral_id,))
            conn.execute("DELETE FROM referrals WHERE referral_id = ? AND is_demo = 1", (referral_id,))
        return len(referral_ids)


# ===== Clinic Operations =====

def list_clinics(locality: Optional[str] = None) -> List[Dict[str, Any]]:
    with get_connection() as conn:
        if locality:
            rows = conn.execute("SELECT * FROM clinics WHERE locality LIKE ? ORDER BY name ASC", (f"%{locality}%",)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM clinics ORDER BY name ASC").fetchall()

        result = []
        for r in rows:
            d = dict(r)
            d["specialities"] = json.loads(d["specialities"]) if d["specialities"] else []
            result.append(d)
        return result


def get_clinic(clinic_id: str) -> Optional[Dict[str, Any]]:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM clinics WHERE id = ?", (clinic_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["specialities"] = json.loads(d["specialities"]) if d["specialities"] else []
        return d


def save_clinic(clinic: Clinic) -> Dict[str, Any]:
    with get_connection() as conn:
        conn.execute("""
            INSERT INTO clinics (id, name, address, locality, city, state, pincode, phone, email, specialities, is_demo)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name=excluded.name, address=excluded.address, locality=excluded.locality,
                city=excluded.city, state=excluded.state, pincode=excluded.pincode,
                phone=excluded.phone, email=excluded.email, specialities=excluded.specialities
        """, (clinic.id, clinic.name, clinic.address, clinic.locality, clinic.city, clinic.state, clinic.pincode, clinic.phone, clinic.email, json.dumps(clinic.specialities), 0))
        row = conn.execute("SELECT * FROM clinics WHERE id = ?", (clinic.id,)).fetchone()
        d = dict(row)
        d["specialities"] = json.loads(d["specialities"]) if d["specialities"] else []
        return d


def delete_clinic(clinic_id: str) -> bool:
    with get_connection() as conn:
        cursor = conn.execute("DELETE FROM clinics WHERE id = ?", (clinic_id,))
        return cursor.rowcount > 0


# ===== Department Operations (New in Phase B.2) =====

def list_departments(clinic_id: Optional[str] = None) -> List[Dict[str, Any]]:
    with get_connection() as conn:
        if clinic_id:
            rows = conn.execute("SELECT * FROM departments WHERE clinic_id = ? ORDER BY name ASC", (clinic_id,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM departments ORDER BY name ASC").fetchall()
        return [dict(r) for r in rows]


def get_department(dept_id: str) -> Optional[Dict[str, Any]]:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM departments WHERE id = ?", (dept_id,)).fetchone()
        return dict(row) if row else None


def save_department(dept: Department) -> Dict[str, Any]:
    with get_connection() as conn:
        conn.execute("""
            INSERT INTO departments (id, clinic_id, name, specialty_code, phone, email, is_active)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                clinic_id=excluded.clinic_id, name=excluded.name, specialty_code=excluded.specialty_code,
                phone=excluded.phone, email=excluded.email, is_active=excluded.is_active
        """, (dept.id, dept.clinic_id, dept.name, dept.specialty_code, dept.phone, dept.email, 1 if dept.is_active else 0))
        row = conn.execute("SELECT * FROM departments WHERE id = ?", (dept.id,)).fetchone()
        return dict(row) if row else None


# ===== Referral Assignments Operations =====

def list_referral_assignments(referral_id: str) -> List[Dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM referral_assignments WHERE referral_id = ? ORDER BY id ASC",
            (referral_id,)
        ).fetchall()
        return [dict(r) for r in rows]


def get_active_assignment(referral_id: str) -> Optional[Dict[str, Any]]:
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT * FROM referral_assignments
            WHERE referral_id = ?
              AND COALESCE(assignment_status, 'assigned') NOT IN ('removed', 'superseded')
            ORDER BY id DESC
            LIMIT 1
            """,
            (referral_id,),
        ).fetchone()
        return dict(row) if row else None


def insert_referral_assignment(
    referral_id: str,
    target_clinic_id: Optional[str] = None,
    target_department_id: Optional[str] = None,
    assigned_clinician_id: Optional[str] = None,
    assigned_by_user_id: Optional[str] = None,
    notes: Optional[str] = None,
    assignment_status: str = "assigned",
    connection: sqlite3.Connection | None = None,
) -> Dict[str, Any]:
    """Appends a new assignment row after superseding any active row (history-preserving)."""
    with get_connection(connection) as conn:
        conn.execute(
            """
            UPDATE referral_assignments
            SET assignment_status = 'superseded', updated_at = CURRENT_TIMESTAMP
            WHERE referral_id = ?
              AND COALESCE(assignment_status, 'assigned') NOT IN ('removed', 'superseded')
            """,
            (referral_id,),
        )
        conn.execute(
            """
            INSERT INTO referral_assignments (
                referral_id, target_clinic_id, target_department_id, assigned_clinician_id,
                assignment_status, assigned_by_user_id, notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """,
            (
                referral_id,
                target_clinic_id,
                target_department_id,
                assigned_clinician_id,
                assignment_status,
                assigned_by_user_id,
                notes,
            ),
        )
        row = conn.execute(
            "SELECT * FROM referral_assignments WHERE referral_id = ? ORDER BY id DESC LIMIT 1",
            (referral_id,),
        ).fetchone()
        return dict(row)


def remove_active_assignment(referral_id: str) -> Optional[Dict[str, Any]]:
    with get_connection() as conn:
        current = conn.execute(
            """
            SELECT * FROM referral_assignments
            WHERE referral_id = ?
              AND COALESCE(assignment_status, 'assigned') NOT IN ('removed', 'superseded')
            ORDER BY id DESC LIMIT 1
            """,
            (referral_id,),
        ).fetchone()
        if not current:
            return None
        conn.execute(
            """
            UPDATE referral_assignments
            SET assignment_status = 'removed', updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (current["id"],),
        )
        return dict(current)


def search_patients(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    q = (query or "").strip()
    if not q:
        return []
    like = f"%{q}%"
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM patients
            WHERE id LIKE ? OR name LIKE ? OR phone LIKE ?
            ORDER BY name ASC
            LIMIT ?
            """,
            (like, like, like, limit),
        ).fetchall()
        return [dict(r) for r in rows]


def set_referral_patient_id(referral_id: str, patient_id: Optional[str]) -> None:
    with get_connection() as conn:
        conn.execute(
            "UPDATE referrals SET patient_id = ?, updated_at = CURRENT_TIMESTAMP WHERE referral_id = ?",
            (patient_id, referral_id),
        )


# ===== Doctor Operations =====

def list_doctors(clinic_id: Optional[str] = None, specialization: Optional[str] = None) -> List[Dict[str, Any]]:
    with get_connection() as conn:
        query = "SELECT d.*, c.name as clinic_name, c.locality as clinic_locality FROM doctors d JOIN clinics c ON d.clinic_id = c.id WHERE 1=1"
        params = []
        if clinic_id:
            query += " AND d.clinic_id = ?"
            params.append(clinic_id)
        if specialization:
            query += " AND d.specialization LIKE ?"
            params.append(f"%{specialization}%")
        query += " ORDER BY d.name ASC"
        rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]


def get_doctor(doctor_id: str) -> Optional[Dict[str, Any]]:
    with get_connection() as conn:
        row = conn.execute("""
            SELECT d.*, c.name as clinic_name, c.locality as clinic_locality 
            FROM doctors d JOIN clinics c ON d.clinic_id = c.id 
            WHERE d.id = ?
        """, (doctor_id,)).fetchone()
        return dict(row) if row else None


def save_doctor(doctor: Doctor) -> Dict[str, Any]:
    with get_connection() as conn:
        conn.execute("""
            INSERT INTO doctors (id, clinic_id, name, specialization, qualification, phone, email, availability, is_demo)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                clinic_id=excluded.clinic_id, name=excluded.name, specialization=excluded.specialization,
                qualification=excluded.qualification, phone=excluded.phone, email=excluded.email, availability=excluded.availability
        """, (doctor.id, doctor.clinic_id, doctor.name, doctor.specialization, doctor.qualification, doctor.phone, doctor.email, doctor.availability, 0))
        row = conn.execute("""
            SELECT d.*, c.name as clinic_name, c.locality as clinic_locality
            FROM doctors d JOIN clinics c ON d.clinic_id = c.id
            WHERE d.id = ?
        """, (doctor.id,)).fetchone()
        return dict(row) if row else None


def delete_doctor(doctor_id: str) -> bool:
    with get_connection() as conn:
        cursor = conn.execute("DELETE FROM doctors WHERE id = ?", (doctor_id,))
        return cursor.rowcount > 0


# ===== Patient Operations =====

def list_patients() -> List[Dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM patients ORDER BY name ASC").fetchall()
        return [dict(r) for r in rows]


def get_patient(patient_id: str) -> Optional[Dict[str, Any]]:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM patients WHERE id = ?", (patient_id,)).fetchone()
        return dict(row) if row else None


def save_patient(patient: Patient) -> Dict[str, Any]:
    with get_connection() as conn:
        conn.execute("""
            INSERT INTO patients (id, name, age, sex, phone, email, address, medical_history, allergies, is_demo)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name=excluded.name, age=excluded.age, sex=excluded.sex, phone=excluded.phone,
                email=excluded.email, address=excluded.address, medical_history=excluded.medical_history, allergies=excluded.allergies
        """, (patient.id, patient.name, patient.age, patient.sex, patient.phone, patient.email, patient.address, patient.medical_history, patient.allergies, 0))
        row = conn.execute("SELECT * FROM patients WHERE id = ?", (patient.id,)).fetchone()
        return dict(row) if row else None


# ===== Appointment Operations =====

def list_appointments(clinic_id: Optional[str] = None, doctor_id: Optional[str] = None) -> List[Dict[str, Any]]:
    with get_connection() as conn:
        query = """
            SELECT a.*, c.name as clinic_name, c.locality as clinic_locality, d.name as doctor_name, d.specialization as doctor_specialization
            FROM appointments a
            LEFT JOIN clinics c ON a.clinic_id = c.id
            LEFT JOIN doctors d ON a.doctor_id = d.id
            WHERE 1=1
        """
        params = []
        if clinic_id:
            query += " AND a.clinic_id = ?"
            params.append(clinic_id)
        if doctor_id:
            query += " AND a.doctor_id = ?"
            params.append(doctor_id)
        query += " ORDER BY a.appointment_date ASC, a.appointment_time ASC"
        rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]


def get_appointment(appointment_id: str) -> Optional[Dict[str, Any]]:
    with get_connection() as conn:
        row = conn.execute("""
            SELECT a.*, c.name as clinic_name, c.locality as clinic_locality, d.name as doctor_name, d.specialization as doctor_specialization
            FROM appointments a
            LEFT JOIN clinics c ON a.clinic_id = c.id
            LEFT JOIN doctors d ON a.doctor_id = d.id
            WHERE a.id = ?
        """, (appointment_id,)).fetchone()
        return dict(row) if row else None


def save_appointment(appointment: Appointment) -> Dict[str, Any]:
    with get_connection() as conn:
        conn.execute("""
            INSERT INTO appointments (id, clinic_id, doctor_id, patient_name, patient_phone, patient_age, patient_sex, appointment_date, appointment_time, reason, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                clinic_id=excluded.clinic_id, doctor_id=excluded.doctor_id, patient_name=excluded.patient_name,
                patient_phone=excluded.patient_phone, patient_age=excluded.patient_age, patient_sex=excluded.patient_sex,
                appointment_date=excluded.appointment_date, appointment_time=excluded.appointment_time,
                reason=excluded.reason, status=excluded.status
        """, (appointment.id, appointment.clinic_id, appointment.doctor_id, appointment.patient_name, appointment.patient_phone, appointment.patient_age, appointment.patient_sex, appointment.appointment_date, appointment.appointment_time, appointment.reason, appointment.status))
        row = conn.execute("""
            SELECT a.*, c.name as clinic_name, c.locality as clinic_locality, d.name as doctor_name, d.specialization as doctor_specialization
            FROM appointments a
            LEFT JOIN clinics c ON a.clinic_id = c.id
            LEFT JOIN doctors d ON a.doctor_id = d.id
            WHERE a.id = ?
        """, (appointment.id,)).fetchone()
        return dict(row) if row else None


def update_appointment_status(appointment_id: str, status: str) -> Optional[Dict[str, Any]]:
    with get_connection() as conn:
        conn.execute("UPDATE appointments SET status = ? WHERE id = ?", (status, appointment_id))
        row = conn.execute("""
            SELECT a.*, c.name as clinic_name, c.locality as clinic_locality, d.name as doctor_name, d.specialization as doctor_specialization
            FROM appointments a
            LEFT JOIN clinics c ON a.clinic_id = c.id
            LEFT JOIN doctors d ON a.doctor_id = d.id
            WHERE a.id = ?
        """, (appointment_id,)).fetchone()
        return dict(row) if row else None
