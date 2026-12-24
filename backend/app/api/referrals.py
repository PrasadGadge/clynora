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
from pydantic import BaseModel, Field, ValidationError, field_validator

from app.schemas.referral import (
    ExtractedReferral,
    ExtractionTelemetry,
    ReferralRecord,
    ReferralPreview,
    SbarEvidenceSet,
    ValidationResult,
)
from app.schemas.entities import ReferralAssignment
from app.services.extractor import extract_clinical_fields_with_telemetry
from app.services.extraction_providers import (
    PROVIDER_NAME,
    ExtractionError,
    build_run_telemetry,
)
from app.services.provenance import generate_evidence_v2
from app.services.sbar_anchor import build_sbar_evidence
from app.services.privacy import sanitize_referral_text
from app.rules.validator import validate_referral
from app.services.handover import generate_handover
from app.rules import workflow
from app.auth import get_current_user, require_role, CurrentUser
from app.security import extraction_limiter
from app import db

router = APIRouter(prefix="/api/referrals", tags=["referrals"])


class NewReferralRequest(BaseModel):
    raw_text: str
    # Phase 2D: optional one-time server-held analysis token from
    # POST /api/referrals/preview. When present, creation reuses the exact
    # previewed analysis instead of re-calling the provider.
    analysis_token: Optional[str] = None


def _record_failed_attempt(exc: ExtractionError, user: CurrentUser) -> None:
    """Persist metadata-only telemetry for a failed extraction (no referral
    is created, so no ReferralRecord exists to carry it)."""
    telemetry = exc.telemetry or build_run_telemetry(
        run_id="unknown",
        extraction_method="provider_llm",
        provider=None,
        model=None,
        attempts=0,
        duration_ms=None,
        outcome=exc.category,
        error_category=exc.category,
    )
    try:
        db.record_extraction_attempt(
            telemetry,
            actor_username=user.username,
            correlation_id=telemetry.run_id,
        )
    except Exception:
        # Telemetry must never mask the original extraction failure.
        pass


def _status_for_outcome(outcome: str) -> str:
    if outcome == "success":
        return "success"
    if outcome in {"malformed_output", "schema_validation_failure"}:
        return "malformed"
    if outcome in {"provider_unavailable", "disabled", "timeout", "rate_limited",
                   "provider_server_error", "provider_auth_error",
                   "provider_config_error", "provider_request_error"}:
        return "unavailable" if outcome in {"provider_unavailable", "disabled"} else "failed"
    return "failed"


def _telemetry_for_method(extraction_method: str) -> ExtractionTelemetry:
    """Truthful not-used telemetry for manual/demo intake — provider/model
    stay null; nothing claims an LLM was involved."""
    return build_run_telemetry(
        run_id=uuid.uuid4().hex,
        extraction_method=extraction_method,
        provider=None,
        model=None,
        attempts=0,
        duration_ms=0.0,
        outcome="not_used",
        started_at=_now_iso(),
        completed_at=_now_iso(),
    )


def _analyze_raw_referral(raw_text: str, user: CurrentUser, intake_source: str) -> ReferralPreview:
    try:
        extracted, telemetry = extract_clinical_fields_with_telemetry(raw_text)
    except ExtractionError as e:
        _record_failed_attempt(e, user)
        if e.category == "disabled":
            raise HTTPException(503, "AI extraction is disabled. Please enter referral details manually.")
        raise HTTPException(502, "AI extraction failed. Please review the referral manually or use Manual Intake.")
    except Exception:
        raise HTTPException(502, "AI extraction failed. Please review the referral manually or use Manual Intake.")
    visible = [r for r in db.list_all_referrals() if _can_view_referral(r, user)]
    validation = validate_referral(raw_text, extracted, existing_referrals=visible)
    # Evidence V2: excerpts/offsets are computed against the SANITIZED
    # representation only — never raw text. The same deterministic
    # sanitization the provider boundary applies is reused here.
    sanitization = sanitize_referral_text(raw_text)
    source_evidence = generate_evidence_v2(
        sanitization.sanitized_text,
        extracted,
        extraction_method="provider_llm",
        provider=telemetry.provider,
        model=telemetry.model,
        extraction_version=telemetry.extraction_version,
        raw_text_for_mask_check=raw_text,
    )
    sbar_text = generate_handover(extracted, validation)
    return ReferralPreview(
        raw_text=raw_text,
        extracted=extracted,
        validation=validation,
        source_evidence=source_evidence,
        evidence_source_text=sanitization.sanitized_text,
        sbar=sbar_text,
        sbar_evidence=build_sbar_evidence(
            extracted, source_evidence, sbar_text, extraction_method="provider_llm"
        ),
        intake_source=intake_source,
        ai_extraction_status=_status_for_outcome(telemetry.outcome),
        extraction_telemetry=telemetry,
        provider_used=telemetry.provider,
    )


class ManualReferralRequest(BaseModel):
    patient_id: Optional[str] = None
    patient_age: Optional[int] = None
    patient_sex: Optional[str] = None
    reason_for_referral: Optional[str] = None
    urgency_documented: Optional[str] = None
    urgency_source: Optional[str] = "document"
    clinical_history: Optional[str] = None
    medications: list[str] = Field(default_factory=list)
    allergies: list[str] = Field(default_factory=list)
    vitals: Optional[dict] = None
    investigations: list[str] = Field(default_factory=list)
    diagnosis_documented: Optional[str] = None
    imaging: list[str] = Field(default_factory=list)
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
    edited_sbar: str | None = Field(default=None, max_length=10_000)

    @field_validator("edited_sbar")
    @classmethod
    def validate_sbar(cls, value):
        if value is None:
            return value
        if not value.strip():
            raise ValueError("edited_sbar must contain non-whitespace text")
        if len(value) > 10_000:
            raise ValueError("edited_sbar must be at most 10000 characters")
        return value


class RejectRequest(BaseModel):
    reason: str


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _can_view_referral(record: ReferralRecord, user: CurrentUser) -> bool:
    """
    Evaluates row-level access control based on user identity, role, and database relationships.
    - Admin and coordinator retain operational oversight over all referrals.
    - Referring clinicians see referrals they authored.
    - Receiving clinicians see active assignments to them, or unassigned referrals
      targeted to their configured facility.
    - No hardcoded username substring matching, no destination text bypasses.
    """
    # Product policy: admin and coordinator are system-wide operational roles.
    # Clinicians are always scoped to authorship, assignment, or facility.
    if user.role in ("admin", "coordinator"):
        return True
    if user.role == "referring_clinician":
        return record.created_by == user.username
    if user.role == "receiving_clinician":
        assignment = db.get_active_assignment(record.referral_id)
        if assignment:
            assignee = assignment.get("assigned_clinician_id")
            if assignee:
                return assignee in {user.username, user.clinician_id}
            target_clinic = assignment.get("target_clinic_id")
            return bool(user.clinic_id and target_clinic == user.clinic_id)
        # Only unassigned referrals routed to the clinician's own facility
        # may appear in that facility's triage queue.
        return bool(user.clinic_id and record.clinic_id == user.clinic_id and not record.assigned_to)
    return False


def _can_manage_referral(record: ReferralRecord, user: CurrentUser) -> bool:
    """Permission to route or link registry data, separate from read access."""
    return user.role in {"admin", "coordinator"} or (
        user.role == "referring_clinician" and record.created_by == user.username
    )


def _apply_transition(
    record: ReferralRecord,
    target_status: str,
    user: CurrentUser,
    event_type: str,
    change_summary: str | None = None,
    rejection_reason: str | None = None,
) -> ReferralRecord:
    """Validates + performs one state-machine transition, with audit logging."""
    try:
        workflow.assert_valid_transition(record.status, target_status)
        workflow.assert_role_permitted(record.status, target_status, user.role)
    except workflow.InvalidTransitionError as e:
        raise HTTPException(409, str(e))
    except PermissionError as e:
        raise HTTPException(403, str(e))

    with db.get_connection() as conn:
        current = db.get_referral(record.referral_id, connection=conn)
        if current is None:
            raise HTTPException(404, "Referral not found")
        if not _can_view_referral(current, user):
            raise HTTPException(403, "Access to this referral is not authorized")
        if current.status != record.status:
            raise HTTPException(409, "Referral changed during this request; reload and try again")
        old_status = current.status
        current.status = target_status
        if target_status == "sent":
            current.sent_at = _now_iso()
        elif target_status == "acknowledged":
            current.acknowledged_at = _now_iso()
            current.acknowledged_by = user.username
        elif target_status == "closed":
            current.closed_at = _now_iso()
            current.closed_by = user.username
        elif target_status == "rejected":
            current.rejection_reason = rejection_reason
        elif old_status == "rejected" and target_status == "created":
            current.rejection_reason = None
        db.save_referral(current, connection=conn)
        db.record_referral_event(
            referral_id=current.referral_id,
            event_type=event_type,
            actor_username=user.username,
            actor_role=user.role,
            old_status=old_status,
            new_status=target_status,
            change_summary=change_summary,
            connection=conn,
        )
        record = current
    return record


@router.post("", response_model=ReferralRecord)
def create_referral(payload: NewReferralRequest, request: Request, user: CurrentUser = Depends(require_role("admin", "referring_clinician"))):
    """AI-assisted intake pipeline: extract -> validate -> generate SBAR."""
    extraction_limiter.check(request)

    if not payload.raw_text or not payload.raw_text.strip():
        raise HTTPException(400, "raw_text is required")
    if len(payload.raw_text) > 20_000:
        raise HTTPException(400, "raw_text exceeds maximum length (20,000 characters)")

    referral_id = f"CLB-{uuid.uuid4().hex[:6].upper()}"

    # Phase 2D preview→create consistency: when the client presents a
    # one-time analysis token, the persisted referral is built from the
    # exact server-held preview analysis — the provider is NOT re-called
    # and browser-submitted fields are never trusted.
    if payload.analysis_token:
        try:
            with db.get_connection() as conn:
                data = db.consume_analysis_token(
                    payload.analysis_token, user.username, referral_id, connection=conn
                )
                if data is None:
                    raise HTTPException(
                        409,
                        "Analysis token is invalid, expired, already used, or belongs to another user. "
                        "Run the preview again.",
                    )
                record = _record_from_analysis_payload(data, referral_id, user)
                db.save_referral(record, connection=conn)
                db.save_referral_version(referral_id, record, actor_username=user.username,
                                         change_summary="Initial AI extraction (preview-consistent)", connection=conn)
                db.record_referral_event(
                    referral_id=referral_id, event_type="referral_created",
                    actor_username=user.username, actor_role=user.role,
                    old_status=None, new_status="created", connection=conn,
                )
                db.record_referral_event(
                    referral_id=referral_id, event_type="extraction_completed",
                    actor_username=user.username, actor_role=user.role,
                    change_summary=f"Quality score {record.validation.quality_score}/100 ({record.validation.band})",
                    connection=conn,
                )
            return record
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(500, "Referral processing failed. No partial referral was saved.")

    analysis = _analyze_raw_referral(payload.raw_text, user, "ai")

    try:
        record = ReferralRecord(
            referral_id=referral_id,
            raw_text=payload.raw_text,
            extracted=analysis.extracted,
            validation=analysis.validation,
            source_evidence=analysis.source_evidence,
            evidence_source_text=analysis.evidence_source_text,
            sbar=analysis.sbar,
            status="created",
            created_at=_now_iso(),
            created_by=user.username,
            assigned_to=None,
            intake_source="ai",
            ai_extraction_status=analysis.ai_extraction_status,
            extraction_telemetry=analysis.extraction_telemetry,
            sbar_evidence=analysis.sbar_evidence,
        )
        with db.get_connection() as conn:
            db.save_referral(record, connection=conn)
            db.save_referral_version(referral_id, record, actor_username=user.username, change_summary="Initial AI extraction", connection=conn)
            db.record_referral_event(
                referral_id=referral_id,
                event_type="referral_created",
                actor_username=user.username,
                actor_role=user.role,
                old_status=None,
                new_status="created",
                connection=conn,
            )
            db.record_referral_event(
                referral_id=referral_id,
                event_type="extraction_completed",
                actor_username=user.username,
                actor_role=user.role,
                change_summary=f"Quality score {record.validation.quality_score}/100 ({record.validation.band})",
                connection=conn,
            )
        return record
    except Exception:
        raise HTTPException(500, "Referral processing failed. No partial referral was saved.")


def _analysis_payload(analysis: ReferralPreview) -> dict:
    """Server-side serialization of a preview for analysis_tokens storage.
    Contains the same clinical content a persisted referral would — it is
    never sent to the browser; only the opaque token is."""
    return {
        "raw_text": analysis.raw_text,
        "extracted": analysis.extracted.model_dump(),
        "validation": analysis.validation.model_dump(),
        "source_evidence": {k: v.model_dump() for k, v in analysis.source_evidence.items()},
        "evidence_source_text": analysis.evidence_source_text,
        "sbar": analysis.sbar,
        "intake_source": analysis.intake_source,
        "ai_extraction_status": analysis.ai_extraction_status,
        "extraction_telemetry": analysis.extraction_telemetry.model_dump() if analysis.extraction_telemetry else None,
        "sbar_evidence": analysis.sbar_evidence.model_dump() if analysis.sbar_evidence else None,
    }


def _record_from_analysis_payload(data: dict, referral_id: str, user: CurrentUser) -> ReferralRecord:
    return ReferralRecord(
        referral_id=referral_id,
        raw_text=data["raw_text"],
        extracted=ExtractedReferral.model_validate(data["extracted"]),
        validation=ValidationResult.model_validate(data["validation"]),
        source_evidence=data.get("source_evidence") or {},
        evidence_source_text=data.get("evidence_source_text"),
        sbar=data.get("sbar"),
        status="created",
        created_at=_now_iso(),
        created_by=user.username,
        assigned_to=None,
        intake_source=data.get("intake_source") or "ai",
        ai_extraction_status=data.get("ai_extraction_status") or "success",
        extraction_telemetry=(
            ExtractionTelemetry.model_validate(data["extraction_telemetry"])
            if data.get("extraction_telemetry") else None
        ),
        sbar_evidence=(
            SbarEvidenceSet.model_validate(data["sbar_evidence"])
            if data.get("sbar_evidence") else None
        ),
    )


def _build_manual_preview(payload: ManualReferralRequest, user: CurrentUser) -> ReferralPreview:
    """Build the shared, non-persistent analysis used by manual preview and creation."""
    if payload.patient_id:
        if not db.get_patient(payload.patient_id):
            raise HTTPException(404, "Patient not found")
        if user.role != "admin" and not any(
            existing.patient_id == payload.patient_id and _can_view_referral(existing, user)
            for existing in db.list_all_referrals()
        ):
            raise HTTPException(404, "Patient not found")

    from app.schemas.referral import Vitals, Situation, Background, Assessment, Recommendation, PatientDemographics, ExtractedReferral

    vitals_dict = payload.vitals or {}
    extracted = ExtractedReferral(
        patient=PatientDemographics(patient_age=payload.patient_age, patient_sex=payload.patient_sex),
        situation=Situation(
            reason_for_referral=payload.reason_for_referral,
            urgency_documented=payload.urgency_documented,
            urgency_source=payload.urgency_source or ("document" if payload.urgency_documented else "not_documented"),
        ),
        background=Background(history=payload.clinical_history, medications=payload.medications or [], allergies=payload.allergies or []),
        assessment=Assessment(
            vitals=Vitals(
                blood_pressure=vitals_dict.get("blood_pressure"),
                heart_rate=vitals_dict.get("heart_rate"),
                spo2=vitals_dict.get("spo2"),
                temperature=vitals_dict.get("temperature"),
            ),
            investigations=payload.investigations or [],
            diagnosis_documented=payload.diagnosis_documented,
            imaging=payload.imaging or [],
        ),
        recommendation=Recommendation(
            referred_to=payload.destination_text or payload.target_clinic_id,
            referring_physician_contact=payload.referring_physician_contact,
            treatment_documented=payload.treatment_documented,
        ),
    )
    raw_source = payload.raw_text or (
        f"Manual intake: Patient age {payload.patient_age or 'unspecified'}, "
        f"sex {payload.patient_sex or 'unspecified'}. Reason: {payload.reason_for_referral or 'None documented'}."
    )
    visible = [r for r in db.list_all_referrals() if _can_view_referral(r, user)]
    validation = validate_referral(raw_source, extracted, existing_referrals=visible)
    sanitization = sanitize_referral_text(raw_source)
    source_evidence = generate_evidence_v2(
        sanitization.sanitized_text,
        extracted,
        extraction_method="manual_entry",
        raw_text_for_mask_check=raw_source,
    )
    sbar_text = generate_handover(extracted, validation)
    return ReferralPreview(
        raw_text=raw_source,
        extracted=extracted,
        validation=validation,
        source_evidence=source_evidence,
        evidence_source_text=sanitization.sanitized_text,
        sbar=sbar_text,
        sbar_evidence=build_sbar_evidence(
            extracted, source_evidence, sbar_text, extraction_method="manual_entry"
        ),
        intake_source="manual",
        ai_extraction_status="not_used",
        extraction_telemetry=_telemetry_for_method("manual_entry"),
        provider_used=None,
    )


@router.post("/preview", response_model=ReferralPreview)
def preview_referral(payload: NewReferralRequest, request: Request, user: CurrentUser = Depends(require_role("admin", "referring_clinician"))):
    """Run configured extraction and deterministic checks without persisting a referral."""
    extraction_limiter.check(request)
    if not payload.raw_text or not payload.raw_text.strip():
        raise HTTPException(400, "raw_text is required")
    if len(payload.raw_text) > 20_000:
        raise HTTPException(400, "raw_text exceeds maximum length (20,000 characters)")
    preview = _analyze_raw_referral(payload.raw_text, user, "ai")
    # Issue a one-time, owner-bound, expiring server-held analysis token so
    # creation can reuse this exact analysis instead of re-calling the
    # provider. Only the opaque token reaches the browser.
    preview.analysis_token = db.create_analysis_token(user.username, _analysis_payload(preview))
    return preview


@router.post("/manual", response_model=ReferralRecord)
def create_manual_referral(payload: ManualReferralRequest, user: CurrentUser = Depends(require_role("admin", "referring_clinician"))):
    """
    Direct structured clinical intake without mandatory LLM extraction.
    Creates canonical normalized record, validates completeness deterministically,
    generates standard SBAR handover, and tracks version/audit history.
    """
    referral_id = f"CLB-{uuid.uuid4().hex[:6].upper()}"

    analysis = _build_manual_preview(payload, user)

    record = ReferralRecord(
        referral_id=referral_id,
        raw_text=analysis.raw_text,
        extracted=analysis.extracted,
        validation=analysis.validation,
        source_evidence=analysis.source_evidence,
        evidence_source_text=analysis.evidence_source_text,
        sbar=analysis.sbar,
        status="created",
        created_at=_now_iso(),
        created_by=user.username,
        assigned_to=payload.assigned_clinician_id,
        clinic_id=payload.origin_facility_id or payload.target_clinic_id,
        patient_id=payload.patient_id,
        intake_source="manual",
        ai_extraction_status="not_used",
        extraction_telemetry=analysis.extraction_telemetry,
        sbar_evidence=analysis.sbar_evidence,
    )

    with db.get_connection() as conn:
        db.save_referral(record, connection=conn, sync_initial_assignment=False)
        if payload.assigned_clinician_id or payload.target_clinic_id or payload.target_department_id:
            conn.execute("""
                INSERT INTO referral_assignments (referral_id, target_clinic_id, target_department_id, assigned_clinician_id, assignment_status, assigned_by_user_id, created_at)
                VALUES (?, ?, ?, ?, 'assigned', ?, CURRENT_TIMESTAMP)
            """, (referral_id, payload.target_clinic_id, payload.target_department_id, payload.assigned_clinician_id, user.username))
        db.save_referral_version(referral_id, record, actor_username=user.username, change_summary="Manual clinical intake", connection=conn)
        db.record_referral_event(
            referral_id=referral_id,
            event_type="referral_created",
            actor_username=user.username,
            actor_role=user.role,
            old_status=None,
            new_status="created",
            change_summary="Manual structured clinical intake",
            connection=conn,
        )
        db.record_referral_event(
            referral_id=referral_id,
            event_type="validation_completed",
            actor_username=user.username,
            actor_role=user.role,
            change_summary=f"Quality score {analysis.validation.quality_score}/100 ({analysis.validation.band})",
            connection=conn,
        )

    return db.get_referral(referral_id)


@router.post("/manual/preview", response_model=ReferralPreview)
def preview_manual_referral(payload: ManualReferralRequest, user: CurrentUser = Depends(require_role("admin", "referring_clinician"))):
    """Run the manual intake validator without creating records or audit events."""
    return _build_manual_preview(payload, user)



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
async def approve_referral(referral_id: str, request: Request, user: CurrentUser = Depends(get_current_user)):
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
    if not _can_view_referral(record, user):
        raise HTTPException(403, "Access to this referral is not authorized")
    if record.status not in ("created", "reviewed"):
        raise HTTPException(409, f"Cannot approve a referral in status '{record.status}'")
    transitions = [("created", "reviewed"), ("reviewed", "approved")] if record.status == "created" else [("reviewed", "approved")]
    try:
        for current_status, next_status in transitions:
            workflow.assert_role_permitted(current_status, next_status, user.role)
    except PermissionError as e:
        raise HTTPException(403, str(e))

    # Parse/validate the edit only after authentication, visibility, and action
    # permissions have been established. Invalid requests cannot disclose or
    # change referral state.
    try:
        payload_data = await request.json()
        payload = ApproveRequest.model_validate(payload_data)
    except ValidationError as e:
        raise HTTPException(422, detail=e.errors(include_context=False))
    except (ValueError, TypeError):
        raise HTTPException(422, "Invalid approval request body")

    edited_sbar = payload.edited_sbar
    with db.get_connection() as conn:
        current = db.get_referral(referral_id, connection=conn)
        if current is None:
            raise HTTPException(404, "Referral not found")
        if not _can_view_referral(current, user):
            raise HTTPException(403, "Access to this referral is not authorized")
        if current.status != record.status:
            raise HTTPException(409, "Referral changed during this request; reload and try again")
        try:
            for current_status, next_status in transitions:
                workflow.assert_valid_transition(current_status, next_status)
                workflow.assert_role_permitted(current_status, next_status, user.role)
        except workflow.InvalidTransitionError as e:
            raise HTTPException(409, str(e))
        except PermissionError as e:
            raise HTTPException(403, str(e))

        if edited_sbar is not None and edited_sbar != current.sbar:
            current.sbar = edited_sbar
            db.save_referral(current, connection=conn)
            db.save_referral_version(
                referral_id,
                current,
                actor_username=user.username,
                change_summary="Clinician edited SBAR",
                connection=conn,
            )
            db.record_referral_event(
                referral_id=referral_id,
                event_type="referral_edited",
                actor_username=user.username,
                actor_role=user.role,
                change_summary="SBAR edited by clinician prior to approval",
                connection=conn,
            )

        if current.status == "created":
            db.record_referral_event(
                referral_id=referral_id,
                event_type="referral_reviewed",
                actor_username=user.username,
                actor_role=user.role,
                old_status="created",
                new_status="reviewed",
                connection=conn,
            )
        old_status = current.status
        current.status = "approved"
        db.save_referral(current, connection=conn)
        db.record_referral_event(
            referral_id=referral_id,
            event_type="referral_approved",
            actor_username=user.username,
            actor_role=user.role,
            old_status=old_status if old_status == "reviewed" else "reviewed",
            new_status="approved",
            connection=conn,
        )
        return current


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
    return _apply_transition(record, "sent", user, "referral_sent")


@router.post("/{referral_id}/acknowledge", response_model=ReferralRecord)
def acknowledge_referral(referral_id: str, user: CurrentUser = Depends(get_current_user)):
    record = db.get_referral(referral_id)
    if not record:
        raise HTTPException(404, "Referral not found")
    return _apply_transition(record, "acknowledged", user, "referral_acknowledged")


@router.post("/{referral_id}/close", response_model=ReferralRecord)
def close_referral(referral_id: str, user: CurrentUser = Depends(get_current_user)):
    record = db.get_referral(referral_id)
    if not record:
        raise HTTPException(404, "Referral not found")
    return _apply_transition(record, "closed", user, "referral_closed")


@router.post("/{referral_id}/reject", response_model=ReferralRecord)
def reject_referral(referral_id: str, payload: RejectRequest, user: CurrentUser = Depends(get_current_user)):
    record = db.get_referral(referral_id)
    if not record:
        raise HTTPException(404, "Referral not found")
    if not payload.reason or not payload.reason.strip():
        raise HTTPException(400, "A rejection reason is required")
    return _apply_transition(
        record,
        "rejected",
        user,
        "referral_rejected",
        change_summary=payload.reason,
        rejection_reason=payload.reason,
    )


@router.post("/{referral_id}/reopen", response_model=ReferralRecord)
def reopen_referral(referral_id: str, user: CurrentUser = Depends(get_current_user)):
    record = db.get_referral(referral_id)
    if not record:
        raise HTTPException(404, "Referral not found")
    return _apply_transition(record, "created", user, "referral_reopened")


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
    return _apply_transition(record, status, user, event_type)


@router.post("/{referral_id}/link-patient", response_model=ReferralRecord)
def link_patient(referral_id: str, payload: LinkPatientRequest, user: CurrentUser = Depends(get_current_user)):
    """Links an existing registered patient to an open referral with audit event."""
    record = db.get_referral(referral_id)
    if not record:
        raise HTTPException(404, "Referral not found")
    if not _can_view_referral(record, user):
        raise HTTPException(403, "Access not authorized")
    if not _can_manage_referral(record, user):
        raise HTTPException(403, "Only the referring clinician or an operational administrator may link a patient")

    patient = db.get_patient(payload.patient_id)
    if not patient:
        raise HTTPException(404, f"Patient with ID '{payload.patient_id}' not found")
    if user.role not in {"admin", "coordinator"} and not any(
        r.patient_id == payload.patient_id and _can_view_referral(r, user)
        for r in db.list_all_referrals()
    ):
        raise HTTPException(404, "Patient not found")

    with db.get_connection() as conn:
        conn.execute("UPDATE referrals SET patient_id = ?, updated_at = CURRENT_TIMESTAMP WHERE referral_id = ?", (payload.patient_id, referral_id))
        updated_record = db.get_referral(referral_id, connection=conn)
        db.save_referral_version(referral_id, updated_record, actor_username=user.username, change_summary="Patient linked", connection=conn)
        db.record_referral_event(
            referral_id=referral_id,
            event_type="patient_linked",
            actor_username=user.username,
            actor_role=user.role,
            change_summary="Patient linked to referral",
            connection=conn,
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
    if not _can_manage_referral(record, user):
        raise HTTPException(403, "Only the referring clinician or an operational administrator may unlink a patient")

    with db.get_connection() as conn:
        conn.execute("UPDATE referrals SET patient_id = NULL, updated_at = CURRENT_TIMESTAMP WHERE referral_id = ?", (referral_id,))
        updated_record = db.get_referral(referral_id, connection=conn)
        db.save_referral_version(referral_id, updated_record, actor_username=user.username, change_summary="Patient unlinked", connection=conn)
        db.record_referral_event(
            referral_id=referral_id,
            event_type="patient_unlinked",
            actor_username=user.username,
            actor_role=user.role,
            change_summary="Patient unlinked from referral",
            connection=conn,
        )
    return updated_record


@router.get("/{referral_id}/assignments", response_model=list[ReferralAssignment])
def get_referral_assignments(referral_id: str, user: CurrentUser = Depends(get_current_user)):
    record = db.get_referral(referral_id)
    if not record:
        raise HTTPException(404, "Referral not found")
    if not _can_view_referral(record, user):
        raise HTTPException(403, "Access to this referral assignments is not authorized")
    return db.list_referral_assignments(referral_id)


@router.post("/{referral_id}/assign", response_model=ReferralRecord)
def assign_referral(referral_id: str, payload: AssignReferralRequest, user: CurrentUser = Depends(get_current_user)):
    """Assigns or transfers a referral to a target clinic, department, or clinician with full audit trail."""
    record = db.get_referral(referral_id)
    if not record:
        raise HTTPException(404, "Referral not found")
    if not _can_view_referral(record, user):
        raise HTTPException(403, "Access not authorized")
    if not _can_manage_referral(record, user):
        raise HTTPException(403, "Only the referring clinician or an operational administrator may assign a referral")

    resolved_clinic_id = payload.target_clinic_id
    if payload.assigned_clinician_id:
        doctor = db.get_doctor(payload.assigned_clinician_id)
        assignee_user = db.get_user(payload.assigned_clinician_id)
        if not doctor and (not assignee_user or not assignee_user.get("is_active", 1)):
            raise HTTPException(422, "Assigned clinician not found in directory or active user accounts")
        clinician_clinic_id = (
            doctor.get("clinic_id")
            if doctor
            else (assignee_user.get("clinic_id") if assignee_user else None)
        )
        if payload.target_clinic_id:
            target_clinic = db.get_clinic(payload.target_clinic_id)
            if target_clinic and clinician_clinic_id and clinician_clinic_id != payload.target_clinic_id:
                raise HTTPException(422, "Selected clinician does not belong to the selected facility")
        elif clinician_clinic_id:
            resolved_clinic_id = clinician_clinic_id

    old_assignee = record.assigned_to
    with db.get_connection() as conn:
        current = db.get_referral(referral_id, connection=conn)
        if not current:
            raise HTTPException(404, "Referral not found")
        current.assigned_to = payload.assigned_clinician_id
        if resolved_clinic_id:
            current.clinic_id = resolved_clinic_id
        db.save_referral(current, connection=conn, sync_initial_assignment=False)
        db.insert_referral_assignment(
            referral_id,
            target_clinic_id=resolved_clinic_id,
            target_department_id=payload.target_department_id,
            assigned_clinician_id=payload.assigned_clinician_id,
            assigned_by_user_id=user.username,
            notes=payload.notes,
            connection=conn,
        )
        change_desc = f"Assigned from '{old_assignee or 'Unassigned'}' to '{payload.assigned_clinician_id or 'Unassigned'}'"
        db.save_referral_version(referral_id, current, actor_username=user.username, change_summary=change_desc, connection=conn)
        db.record_referral_event(
            referral_id=referral_id,
            event_type="assignment_changed",
            actor_username=user.username,
            actor_role=user.role,
            change_summary=change_desc,
            connection=conn,
        )
        record = current
    return record

