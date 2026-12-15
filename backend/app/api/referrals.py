"""
ClinBridge — Referral API routes

Every endpoint requires authentication. Mutating endpoints additionally
enforce the server-side workflow state machine (app/rules/workflow.py) —
the frontend's disabled buttons are a UX convenience only and are never
trusted on their own. Every meaningful action writes an audit event
(app/db.record_referral_event); edits that change referral content write
a new version snapshot (app/db.save_referral_version) rather than
overwriting history.
"""

import uuid
from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, HTTPException, Depends, Request, Query
from pydantic import BaseModel

from app.schemas.referral import ReferralRecord
from app.services.extractor import extract_clinical_fields
from app.services.provenance import generate_source_evidence
from app.rules.validator import validate_referral
from app.services.handover import generate_handover
from app.rules import workflow
from app.auth import get_current_user, CurrentUser
from app.security import extraction_limiter
from app import db

router = APIRouter(prefix="/api/referrals", tags=["referrals"])


class NewReferralRequest(BaseModel):
    raw_text: str


class ManualReferralRequest(BaseModel):
    patient_id: Optional[str] = None
    patient_age: Optional[int] = None
    patient_sex: Optional[str] = None
    reason_for_referral: Optional[str] = None
    urgency_documented: Optional[str] = None
    urgency_source: Optional[str] = "document"
    clinical_history: Optional[str] = None
    medications: list[str] = []
    allergies: list[str] = []
    vitals: Optional[dict] = None
    investigations: list[str] = []
    diagnosis_documented: Optional[str] = None
    imaging: list[str] = []
    destination_text: Optional[str] = None
    target_clinic_id: Optional[str] = None
    target_department_id: Optional[str] = None
    assigned_clinician_id: Optional[str] = None
    origin_facility_id: Optional[str] = None
    referring_physician_contact: Optional[str] = None
    treatment_documented: Optional[str] = None
    raw_text: Optional[str] = None


class LinkPatientRequest(BaseModel):
    patient_id: str


class AssignReferralRequest(BaseModel):
    target_clinic_id: Optional[str] = None
    target_department_id: Optional[str] = None
    assigned_clinician_id: Optional[str] = None
    notes: Optional[str] = None


class ApproveRequest(BaseModel):
    edited_sbar: str | None = None


class RejectRequest(BaseModel):
    reason: str


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _can_view_referral(record: ReferralRecord, user: CurrentUser) -> bool:
    """
    Evaluates row-level access control based on user identity, role, and database relationships.
    - Admin and coordinator retain operational oversight over all referrals.
    - Referring clinicians see referrals they authored/originated or unassigned creator records.
    - Receiving clinicians see referrals assigned to them or unassigned referrals (pending triage).
    - No hardcoded username substring matching, no destination text bypasses.
    """
    if user.role in ("admin", "coordinator"):
        return True
    if user.role == "referring_clinician":
        if record.created_by == user.username or record.created_by is None:
            return True
        return False
    if user.role == "receiving_clinician":
        if record.assigned_to == user.username:
            return True
        if record.assigned_to is None:
            return True
        # Check if assigned via referral_assignments table
        assignments = db.list_referral_assignments(record.referral_id)
        for assign in assignments:
            if assign.get("assigned_clinician_id") == user.username:
                return True
        return False
    return False


def _apply_transition(
    record: ReferralRecord,
    target_status: str,
    user: CurrentUser,
    event_type: str,
    change_summary: str | None = None,
) -> ReferralRecord:
    """Validates + performs one state-machine transition, with audit logging."""
    if not _can_view_referral(record, user):
        raise HTTPException(403, f"User '{user.username}' is not authorized to access referral '{record.referral_id}'")

    try:
        workflow.assert_valid_transition(record.status, target_status)
        workflow.assert_role_permitted(record.status, target_status, user.role)
    except workflow.InvalidTransitionError as e:
        raise HTTPException(409, str(e))
    except PermissionError as e:
        raise HTTPException(403, str(e))

    old_status = record.status
    record.status = target_status
    db.save_referral(record)
    db.record_referral_event(
        referral_id=record.referral_id,
        event_type=event_type,
        actor_username=user.username,
        actor_role=user.role,
        old_status=old_status,
        new_status=target_status,
        change_summary=change_summary,
    )
    return record


@router.post("", response_model=ReferralRecord)
def create_referral(payload: NewReferralRequest, request: Request, user: CurrentUser = Depends(get_current_user)):
    """AI-assisted intake pipeline: extract -> validate -> generate SBAR."""
    extraction_limiter.check(request)

    if not payload.raw_text or not payload.raw_text.strip():
        raise HTTPException(400, "raw_text is required")
    if len(payload.raw_text) > 20_000:
        raise HTTPException(400, "raw_text exceeds maximum length (20,000 characters)")

    referral_id = f"CLB-{uuid.uuid4().hex[:6].upper()}"

    try:
        extracted = extract_clinical_fields(payload.raw_text)
    except ValueError as e:
        err_msg = str(e)
        if "disabled" in err_msg.lower():
            raise HTTPException(503, "AI extraction is disabled. Please enter referral details manually.")
        raise HTTPException(502, "AI extraction failed. Please review the referral manually or use Manual Intake.")
    except Exception:
        raise HTTPException(502, "AI extraction failed. Please review the referral manually or use Manual Intake.")

    try:
        existing_referrals = db.list_all_referrals()
        validation = validate_referral(payload.raw_text, extracted, existing_referrals=existing_referrals)
        source_evidence = generate_source_evidence(payload.raw_text, extracted)
        sbar = generate_handover(extracted, validation)

        record = ReferralRecord(
            referral_id=referral_id,
            raw_text=payload.raw_text,
            extracted=extracted,
            validation=validation,
            source_evidence=source_evidence,
            sbar=sbar,
            status="created",
            created_at=_now_iso(),
            created_by=user.username,
            assigned_to=None,
        )
        db.save_referral(record)
        db.save_referral_version(referral_id, record, actor_username=user.username, change_summary="Initial AI extraction")
        db.record_referral_event(
            referral_id=referral_id,
            event_type="referral_created",
            actor_username=user.username,
            actor_role=user.role,
            old_status=None,
            new_status="created",
        )
        db.record_referral_event(
            referral_id=referral_id,
            event_type="extraction_completed",
            actor_username=user.username,
            actor_role=user.role,
            change_summary=f"Quality score {validation.quality_score}/100 ({validation.band})",
        )
        return record
    except Exception as e:
        raise HTTPException(500, f"Referral processing failed: {e}")


@router.post("/manual", response_model=ReferralRecord)
def create_manual_referral(payload: ManualReferralRequest, user: CurrentUser = Depends(get_current_user)):
    """
    Direct structured clinical intake without mandatory LLM extraction.
    Creates canonical normalized record, validates completeness deterministically,
    generates standard SBAR handover, and tracks version/audit history.
    """
    referral_id = f"CLB-{uuid.uuid4().hex[:6].upper()}"

    # Build Pydantic extraction components from structured manual input
    from app.schemas.referral import Vitals, Situation, Background, Assessment, Recommendation, PatientDemographics, ExtractedReferral

    vitals_dict = payload.vitals or {}
    vitals = Vitals(
        blood_pressure=vitals_dict.get("blood_pressure"),
        heart_rate=vitals_dict.get("heart_rate"),
        spo2=vitals_dict.get("spo2"),
        temperature=vitals_dict.get("temperature"),
    )

    patient = PatientDemographics(
        patient_age=payload.patient_age,
        patient_sex=payload.patient_sex,
    )

    situation = Situation(
        reason_for_referral=payload.reason_for_referral,
        urgency_documented=payload.urgency_documented,
        urgency_source=payload.urgency_source or ("document" if payload.urgency_documented else "not_documented"),
    )

    background = Background(
        history=payload.clinical_history,
        medications=payload.medications or [],
        allergies=payload.allergies or [],
    )

    assessment = Assessment(
        vitals=vitals,
        investigations=payload.investigations or [],
        diagnosis_documented=payload.diagnosis_documented,
        imaging=payload.imaging or [],
    )

    recommendation = Recommendation(
        referred_to=payload.destination_text or payload.target_clinic_id,
        referring_physician_contact=payload.referring_physician_contact,
        treatment_documented=payload.treatment_documented,
    )

    extracted = ExtractedReferral(
        patient=patient,
        situation=situation,
        background=background,
        assessment=assessment,
        recommendation=recommendation,
    )

    # If raw_text is not supplied, construct a clean structured narrative
    raw_source = payload.raw_text or f"Manual intake: Patient age {payload.patient_age or 'unspecified'}, sex {payload.patient_sex or 'unspecified'}. Reason: {payload.reason_for_referral or 'None documented'}."

    existing_referrals = db.list_all_referrals()
    validation = validate_referral(raw_source, extracted, existing_referrals=existing_referrals)
    source_evidence = generate_source_evidence(raw_source, extracted)
    sbar = generate_handover(extracted, validation)

    record = ReferralRecord(
        referral_id=referral_id,
        raw_text=raw_source,
        extracted=extracted,
        validation=validation,
        source_evidence=source_evidence,
        sbar=sbar,
        status="created",
        created_at=_now_iso(),
        created_by=user.username,
        assigned_to=payload.assigned_clinician_id,
        clinic_id=payload.origin_facility_id or payload.target_clinic_id,
    )

    db.save_referral(record)

    # Link patient if provided
    if payload.patient_id:
        with db.get_connection() as conn:
            conn.execute("UPDATE referrals SET patient_id = ? WHERE referral_id = ?", (payload.patient_id, referral_id))

    # Link assignment if provided
    if payload.assigned_clinician_id or payload.target_clinic_id or payload.target_department_id:
        with db.get_connection() as conn:
            conn.execute("""
                INSERT INTO referral_assignments (referral_id, target_clinic_id, target_department_id, assigned_clinician_id, assignment_status, assigned_by_user_id, created_at)
                VALUES (?, ?, ?, ?, 'assigned', ?, CURRENT_TIMESTAMP)
            """, (referral_id, payload.target_clinic_id, payload.target_department_id, payload.assigned_clinician_id, user.username))

    db.save_referral_version(referral_id, record, actor_username=user.username, change_summary="Manual clinical intake")
    db.record_referral_event(
        referral_id=referral_id,
        event_type="referral_created",
        actor_username=user.username,
        actor_role=user.role,
        old_status=None,
        new_status="created",
        change_summary="Manual structured clinical intake",
    )
    db.record_referral_event(
        referral_id=referral_id,
        event_type="validation_completed",
        actor_username=user.username,
        actor_role=user.role,
        change_summary=f"Quality score {validation.quality_score}/100 ({validation.band})",
    )

    return db.get_referral(referral_id)



@router.get("/{referral_id}", response_model=ReferralRecord)
def get_referral(referral_id: str, user: CurrentUser = Depends(get_current_user)):
    record = db.get_referral(referral_id)
    if not record:
        raise HTTPException(404, "Referral not found")
    if not _can_view_referral(record, user):
        raise HTTPException(403, "Access to this referral is not authorized for your role/account")
    return record


@router.get("", response_model=list[ReferralRecord])
def list_referrals(
    q: Optional[str] = Query(None, max_length=100, description="Optional search query matching referral ID, reason, destination, assignee, creator, or patient ID"),
    status: Optional[str] = Query(None, max_length=30, description="Optional filter by referral workflow status"),
    user: CurrentUser = Depends(get_current_user),
):
    all_records = db.list_all_referrals()
    # 1. Row-level authorization filtering is strictly applied FIRST
    visible = [r for r in all_records if _can_view_referral(r, user)]

    # 2. Filter by status if specified
    if status and status.strip():
        s_clean = status.strip().lower()
        visible = [r for r in visible if (r.status or "").lower() == s_clean]

    # 3. Filter by search query if specified (matching structured fields only)
    if q and q.strip():
        q_clean = q.strip().lower()
        filtered = []
        for r in visible:
            # Match referral identifier
            if q_clean in (r.referral_id or "").lower():
                filtered.append(r)
                continue
            # Match reason for referral
            reason = (r.extracted.situation.reason_for_referral or "") if r.extracted and r.extracted.situation else ""
            if q_clean in reason.lower():
                filtered.append(r)
                continue
            # Match destination / specialty
            dest = (r.extracted.recommendation.referred_to or "") if r.extracted and r.extracted.recommendation else ""
            if q_clean in dest.lower():
                filtered.append(r)
                continue
            # Match assigned clinician
            if r.assigned_to and q_clean in r.assigned_to.lower():
                filtered.append(r)
                continue
            # Match creator
            if r.created_by and q_clean in r.created_by.lower():
                filtered.append(r)
                continue
            # Match patient ID
            if r.patient_id and q_clean in r.patient_id.lower():
                filtered.append(r)
                continue
        visible = filtered

    return visible


@router.get("/{referral_id}/history")
def get_referral_history(referral_id: str, user: CurrentUser = Depends(get_current_user)):
    record = db.get_referral(referral_id)
    if not record:
        raise HTTPException(404, "Referral not found")
    if not _can_view_referral(record, user):
        raise HTTPException(403, "Access to this referral history is not authorized")
    return db.list_referral_events(referral_id)


@router.get("/{referral_id}/versions")
def get_referral_versions(referral_id: str, user: CurrentUser = Depends(get_current_user)):
    record = db.get_referral(referral_id)
    if not record:
        raise HTTPException(404, "Referral not found")
    if not _can_view_referral(record, user):
        raise HTTPException(403, "Access to this referral versions is not authorized")
    return db.list_referral_versions(referral_id)


@router.get("/{referral_id}/versions/{version_number}")
def get_referral_version_detail(referral_id: str, version_number: int, user: CurrentUser = Depends(get_current_user)):
    record = db.get_referral(referral_id)
    if not record:
        raise HTTPException(404, "Referral not found")
    if not _can_view_referral(record, user):
        raise HTTPException(403, "Access to this referral version is not authorized")
    version = db.get_referral_version(referral_id, version_number)
    if not version:
        raise HTTPException(404, "Version not found")
    return version


@router.post("/{referral_id}/approve", response_model=ReferralRecord)
def approve_referral(referral_id: str, payload: ApproveRequest, user: CurrentUser = Depends(get_current_user)):
    """
    Clinician approval. A clinician approving a referral they have not
    separately clicked "Mark as Reviewed" for is still, substantively,
    reviewing it -- so from `created` this performs created->reviewed->
    approved as one atomic clinician action (both transitions are still
    individually validated and audited). From `reviewed` it performs the
    single reviewed->approved transition.
    """
    record = db.get_referral(referral_id)
    if not record:
        raise HTTPException(404, "Referral not found")
    if record.status not in ("created", "reviewed"):
        raise HTTPException(409, f"Cannot approve a referral in status '{record.status}'")

    if payload.edited_sbar and payload.edited_sbar != record.sbar:
        record.sbar = payload.edited_sbar
        db.save_referral(record)
        db.save_referral_version(referral_id, record, actor_username=user.username, change_summary="Clinician edited SBAR")
        db.record_referral_event(
            referral_id=referral_id,
            event_type="referral_edited",
            actor_username=user.username,
            actor_role=user.role,
            change_summary="SBAR edited by clinician prior to approval",
        )

    if record.status == "created":
        _apply_transition(record, "reviewed", user, "referral_reviewed")
    _apply_transition(record, "approved", user, "referral_approved")
    return record


@router.post("/{referral_id}/reviewed", response_model=ReferralRecord)
def mark_reviewed(referral_id: str, user: CurrentUser = Depends(get_current_user)):
    record = db.get_referral(referral_id)
    if not record:
        raise HTTPException(404, "Referral not found")
    return _apply_transition(record, "reviewed", user, "referral_reviewed")


@router.post("/{referral_id}/send", response_model=ReferralRecord)
def send_referral(referral_id: str, user: CurrentUser = Depends(get_current_user)):
    record = db.get_referral(referral_id)
    if not record:
        raise HTTPException(404, "Referral not found")
    record = _apply_transition(record, "sent", user, "referral_sent")
    record.sent_at = _now_iso()
    db.save_referral(record)
    return record


@router.post("/{referral_id}/acknowledge", response_model=ReferralRecord)
def acknowledge_referral(referral_id: str, user: CurrentUser = Depends(get_current_user)):
    record = db.get_referral(referral_id)
    if not record:
        raise HTTPException(404, "Referral not found")
    record = _apply_transition(record, "acknowledged", user, "referral_acknowledged")
    record.acknowledged_at = _now_iso()
    record.acknowledged_by = user.username
    db.save_referral(record)
    return record


@router.post("/{referral_id}/close", response_model=ReferralRecord)
def close_referral(referral_id: str, user: CurrentUser = Depends(get_current_user)):
    record = db.get_referral(referral_id)
    if not record:
        raise HTTPException(404, "Referral not found")
    record = _apply_transition(record, "closed", user, "referral_closed")
    record.closed_at = _now_iso()
    record.closed_by = user.username
    db.save_referral(record)
    return record


@router.post("/{referral_id}/reject", response_model=ReferralRecord)
def reject_referral(referral_id: str, payload: RejectRequest, user: CurrentUser = Depends(get_current_user)):
    record = db.get_referral(referral_id)
    if not record:
        raise HTTPException(404, "Referral not found")
    if not payload.reason or not payload.reason.strip():
        raise HTTPException(400, "A rejection reason is required")
    record = _apply_transition(record, "rejected", user, "referral_rejected", change_summary=payload.reason)
    record.rejection_reason = payload.reason
    db.save_referral(record)
    return record


@router.post("/{referral_id}/reopen", response_model=ReferralRecord)
def reopen_referral(referral_id: str, user: CurrentUser = Depends(get_current_user)):
    record = db.get_referral(referral_id)
    if not record:
        raise HTTPException(404, "Referral not found")
    record = _apply_transition(record, "created", user, "referral_reopened")
    record.rejection_reason = None
    db.save_referral(record)
    return record


@router.patch("/{referral_id}/status", response_model=ReferralRecord)
def update_status(referral_id: str, status: str, user: CurrentUser = Depends(get_current_user)):
    """
    Generic transition endpoint retained for the existing frontend tracking
    UI (`updateReferralStatus`). Delegates to the same state-machine
    enforcement as every dedicated endpoint above -- an invalid transition
    (e.g. created -> sent) is rejected here exactly as it would be anywhere
    else, per the state-machine requirement.
    """
    record = db.get_referral(referral_id)
    if not record:
        raise HTTPException(404, "Referral not found")
    if status not in workflow.ALL_STATUSES:
        raise HTTPException(400, "Invalid status")
    event_type = {
        "reviewed": "referral_reviewed",
        "approved": "referral_approved",
        "sent": "referral_sent",
        "acknowledged": "referral_acknowledged",
        "closed": "referral_closed",
        "rejected": "referral_rejected",
        "created": "referral_reopened",
    }.get(status, "referral_status_changed")
    record = _apply_transition(record, status, user, event_type)
    if status == "sent":
        record.sent_at = _now_iso()
        db.save_referral(record)
    elif status == "acknowledged":
        record.acknowledged_at = _now_iso()
        record.acknowledged_by = user.username
        db.save_referral(record)
    elif status == "closed":
        record.closed_at = _now_iso()
        record.closed_by = user.username
        db.save_referral(record)
    return record


@router.post("/{referral_id}/link-patient", response_model=ReferralRecord)
def link_patient(referral_id: str, payload: LinkPatientRequest, user: CurrentUser = Depends(get_current_user)):
    """Links an existing registered patient to an open referral with audit event."""
    record = db.get_referral(referral_id)
    if not record:
        raise HTTPException(404, "Referral not found")
    if not _can_view_referral(record, user):
        raise HTTPException(403, "Access not authorized")

    patient = db.get_patient(payload.patient_id)
    if not patient:
        raise HTTPException(404, f"Patient with ID '{payload.patient_id}' not found")

    with db.get_connection() as conn:
        conn.execute("UPDATE referrals SET patient_id = ?, updated_at = CURRENT_TIMESTAMP WHERE referral_id = ?", (payload.patient_id, referral_id))

    updated_record = db.get_referral(referral_id)
    db.save_referral_version(referral_id, updated_record, actor_username=user.username, change_summary=f"Linked patient: {patient['name']} ({payload.patient_id})")
    db.record_referral_event(
        referral_id=referral_id,
        event_type="patient_linked",
        actor_username=user.username,
        actor_role=user.role,
        change_summary=f"Linked to patient {patient['name']} (ID: {payload.patient_id})",
    )
    return updated_record


@router.post("/{referral_id}/unlink-patient", response_model=ReferralRecord)
def unlink_patient(referral_id: str, user: CurrentUser = Depends(get_current_user)):
    """Unlinks a patient from a referral with audit event."""
    record = db.get_referral(referral_id)
    if not record:
        raise HTTPException(404, "Referral not found")
    if not _can_view_referral(record, user):
        raise HTTPException(403, "Access not authorized")

    with db.get_connection() as conn:
        conn.execute("UPDATE referrals SET patient_id = NULL, updated_at = CURRENT_TIMESTAMP WHERE referral_id = ?", (referral_id,))

    updated_record = db.get_referral(referral_id)
    db.save_referral_version(referral_id, updated_record, actor_username=user.username, change_summary="Patient unlinked")
    db.record_referral_event(
        referral_id=referral_id,
        event_type="patient_unlinked",
        actor_username=user.username,
        actor_role=user.role,
        change_summary="Patient unlinked from referral",
    )
    return updated_record


@router.post("/{referral_id}/assign", response_model=ReferralRecord)
def assign_referral(referral_id: str, payload: AssignReferralRequest, user: CurrentUser = Depends(get_current_user)):
    """Assigns or transfers a referral to a target clinic, department, or clinician with full audit trail."""
    record = db.get_referral(referral_id)
    if not record:
        raise HTTPException(404, "Referral not found")
    if not _can_view_referral(record, user):
        raise HTTPException(403, "Access not authorized")

    old_assignee = record.assigned_to
    record.assigned_to = payload.assigned_clinician_id
    if payload.target_clinic_id:
        record.clinic_id = payload.target_clinic_id
    db.save_referral(record)

    with db.get_connection() as conn:
        conn.execute("""
            INSERT INTO referral_assignments (referral_id, target_clinic_id, target_department_id, assigned_clinician_id, assignment_status, assigned_by_user_id, notes, created_at)
            VALUES (?, ?, ?, ?, 'assigned', ?, ?, CURRENT_TIMESTAMP)
        """, (referral_id, payload.target_clinic_id, payload.target_department_id, payload.assigned_clinician_id, user.username, payload.notes))

    change_desc = f"Assigned from '{old_assignee or 'Unassigned'}' to '{payload.assigned_clinician_id or 'Unassigned'}'"
    db.save_referral_version(referral_id, record, actor_username=user.username, change_summary=change_desc)
    db.record_referral_event(
        referral_id=referral_id,
        event_type="assignment_changed",
        actor_username=user.username,
        actor_role=user.role,
        change_summary=change_desc,
    )
    return record

