"""Deterministic, offline synthetic demo contract; never calls an AI provider."""

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException

from app import db
from app.auth import CurrentUser, get_current_user
from app.api.referrals import _can_view_referral, _telemetry_for_method
from app.rules.validator import validate_referral
from app.schemas.referral import ReferralRecord, ReferralPreview
from app.services.demo_scenarios import get_scenario, list_scenarios
from app.services.handover import generate_handover
from app.services.privacy import sanitize_referral_text
from app.services.provenance import generate_evidence_v2
from app.services.sbar_anchor import build_sbar_evidence

router = APIRouter(prefix="/api/demo", tags=["demo"])


def _require_demo_user(user: CurrentUser) -> None:
    if not user.is_demo:
        raise HTTPException(403, "The deterministic demo is available only to synthetic demo accounts")


@router.get("/scenarios")
def scenarios(user: CurrentUser = Depends(get_current_user)):
    _require_demo_user(user)
    return {"mode": "deterministic synthetic scenario", "scenarios": list_scenarios()}


@router.post("/scenarios/{scenario_id}/run")
def run_scenario(scenario_id: str, user: CurrentUser = Depends(get_current_user)):
    _require_demo_user(user)
    if user.role not in {"admin", "referring_clinician"}:
        raise HTTPException(403, "Only a demo admin or referring clinician can create a demo referral")

    item = get_scenario(scenario_id)
    if item is None:
        raise HTTPException(404, "Demo scenario not found")
    scenario, extracted = item
    raw_text = scenario["raw_text"]
    sanitization = sanitize_referral_text(raw_text)
    visible_referrals = [r for r in db.list_all_referrals() if _can_view_referral(r, user)]
    validation = validate_referral(raw_text, extracted, existing_referrals=visible_referrals)
    source_evidence = generate_evidence_v2(
        sanitization.sanitized_text,
        extracted,
        extraction_method="demo_scenario",
        raw_text_for_mask_check=raw_text,
    )
    sbar_text = generate_handover(extracted, validation)
    record = ReferralRecord(
        referral_id=f"DEMO-{uuid.uuid4().hex[:10].upper()}",
        raw_text=raw_text,
        extracted=extracted,
        validation=validation,
        source_evidence=source_evidence,
        evidence_source_text=sanitization.sanitized_text,
        sbar=sbar_text,
        sbar_evidence=build_sbar_evidence(
            extracted, source_evidence, sbar_text, extraction_method="demo_scenario"
        ),
        status="created",
        created_at=datetime.now(timezone.utc).isoformat(),
        created_by=user.username,
        intake_source="demo",
        ai_extraction_status="not_used",
        extraction_telemetry=_telemetry_for_method("demo_scenario"),
        is_demo=True,
    )

    # Each referral, snapshot, and event is committed as one operation.
    with db.get_connection() as conn:
        db.save_referral(record, connection=conn)
        db.save_referral_version(
            record.referral_id,
            record,
            actor_username=user.username,
            change_summary=f"Deterministic synthetic scenario: {scenario_id}",
            connection=conn,
        )
        for event_type, summary in (
            ("referral_created", "Deterministic synthetic demo intake"),
            ("privacy_processed", "Local identifier masking ran; no external provider was called"),
            ("validation_completed", f"Documentation quality {validation.quality_score}/100"),
        ):
            db.record_referral_event(
                referral_id=record.referral_id,
                event_type=event_type,
                actor_username=user.username,
                actor_role=user.role,
                new_status="created" if event_type == "referral_created" else None,
                change_summary=summary,
                connection=conn,
            )

    return {
        "mode": "deterministic synthetic scenario",
        "scenario_id": scenario_id,
        "scenario_label": scenario["label"],
        "provider_used": None,
        "simulated_delivery": True,
        "privacy": {
            "processed_locally": True,
            "external_transmission": False,
            "masked_identifier_categories": sanitization.detected_identifiers,
            "sanitized_preview": sanitization.sanitized_text,
        },
        "referral": record,
    }


@router.get("/scenarios/{scenario_id}/preview", response_model=ReferralPreview)
def preview_scenario(scenario_id: str, user: CurrentUser = Depends(get_current_user)):
    """Preview a deterministic synthetic case without writing referral or audit data."""
    _require_demo_user(user)
    if user.role not in {"admin", "referring_clinician"}:
        raise HTTPException(403, "Only a demo admin or referring clinician can preview a demo referral")
    item = get_scenario(scenario_id)
    if item is None:
        raise HTTPException(404, "Demo scenario not found")
    scenario, extracted = item
    raw_text = scenario["raw_text"]
    sanitization = sanitize_referral_text(raw_text)
    visible_referrals = [r for r in db.list_all_referrals() if _can_view_referral(r, user)]
    validation = validate_referral(raw_text, extracted, existing_referrals=visible_referrals)
    source_evidence = generate_evidence_v2(
        sanitization.sanitized_text,
        extracted,
        extraction_method="demo_scenario",
        raw_text_for_mask_check=raw_text,
    )
    sbar_text = generate_handover(extracted, validation)
    return {
        "raw_text": raw_text,
        "extracted": extracted,
        "validation": validation,
        "source_evidence": source_evidence,
        "evidence_source_text": sanitization.sanitized_text,
        "sbar": sbar_text,
        "sbar_evidence": build_sbar_evidence(
            extracted, source_evidence, sbar_text, extraction_method="demo_scenario"
        ).model_dump(),
        "intake_source": "demo",
        "ai_extraction_status": "not_used",
        "extraction_telemetry": _telemetry_for_method("demo_scenario").model_dump(),
        "mode": "deterministic synthetic scenario",
        "scenario_id": scenario_id,
        "scenario_label": scenario["label"],
        "provider_used": None,
        "privacy": {
            "processed_locally": True,
            "external_transmission": False,
            "masked_identifier_categories": sanitization.detected_identifiers,
            "sanitized_preview": sanitization.sanitized_text,
        },
    }


@router.post("/reset")
def reset_demo(user: CurrentUser = Depends(get_current_user)):
    _require_demo_user(user)
    deleted = db.reset_demo_referrals(user.username)
    return {
        "mode": "deterministic synthetic scenario",
        "deleted_demo_referrals": deleted,
        "user_records_modified": False,
        "patient_records_modified": False,
    }
