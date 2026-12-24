"""
ClinBridge extraction service.

This module is the application boundary for clinical extraction: raw referral
text is sanitized here, then only sanitized text crosses into a provider.
"""

import logging
import time
import uuid
from datetime import datetime, timezone

from app.config import load_settings
from app.schemas.referral import ExtractedReferral, ExtractionTelemetry
from app.services.extraction_providers import (
    ClinicalExtractionProvider,
    ExtractionError,
    build_run_telemetry,
    get_extraction_provider,
)
from app.services.privacy import sanitize_referral_text

logger = logging.getLogger("clinbridge.extractor")


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _provider_label(provider: ClinicalExtractionProvider) -> str | None:
    return getattr(provider, "name", None) or type(provider).__name__


def _provider_model(provider: ClinicalExtractionProvider) -> str | None:
    return getattr(provider, "model", None)


def _provider_run(provider: ClinicalExtractionProvider) -> ExtractionTelemetry | None:
    run = getattr(provider, "last_run", None)
    return run if isinstance(run, ExtractionTelemetry) else None


def _telemetry_for_injected(
    provider: ClinicalExtractionProvider,
    *,
    extraction_method: str,
    run_id: str,
    started_at: str,
    monotonic_start: float,
    outcome: str,
    error_category: str | None = None,
) -> ExtractionTelemetry:
    """Telemetry for injected providers (eval fixtures, test doubles).

    Real provider runs already carry full telemetry via provider.last_run;
    injected providers get truthful minimal metadata — provider identity is
    the class name, model/prompt fields stay null rather than fabricated.
    """
    inner = _provider_run(provider)
    attempts = getattr(inner, "attempts", None) if inner is not None else None
    if attempts is None:
        attempts = 1 if outcome == "success" else 0
    return build_run_telemetry(
        run_id=run_id,
        extraction_method=extraction_method,
        provider=_provider_label(provider),
        model=_provider_model(provider),
        attempts=int(attempts),
        duration_ms=(time.monotonic() - monotonic_start) * 1000,
        outcome=outcome,
        error_category=error_category,
        started_at=started_at,
        completed_at=_utcnow_iso(),
    )


def extract_clinical_fields_with_telemetry(
    raw_text: str,
    provider: ClinicalExtractionProvider | None = None,
    *,
    extraction_method: str = "provider_llm",
) -> tuple[ExtractedReferral, ExtractionTelemetry]:
    """
    Sanitizes raw referral text, delegates sanitized text to the configured
    provider, and returns (ExtractedReferral, ExtractionTelemetry).

    `provider` is an optional dependency-injection point used by the offline
    evaluation harness (backend/eval). When omitted, the production path is
    unchanged: the ENABLE_EXTERNAL_LLM policy gate applies and the configured
    provider is selected. An injected provider always receives sanitized text
    only; the privacy boundary is identical either way.

    Raises ExtractionError (a ValueError) on failure; the attached
    .telemetry describes the failed run without raw text or payloads.
    """
    settings = load_settings()
    run_id = uuid.uuid4().hex
    started_at = _utcnow_iso()
    monotonic_start = time.monotonic()

    if provider is None:
        if not settings.enable_external_llm:
            telemetry = build_run_telemetry(
                run_id=run_id,
                extraction_method=extraction_method,
                provider=None,
                model=None,
                attempts=0,
                duration_ms=(time.monotonic() - monotonic_start) * 1000,
                outcome="disabled",
                error_category="disabled",
                started_at=started_at,
                completed_at=_utcnow_iso(),
            )
            raise ExtractionError(
                "External AI extraction is disabled by system policy. Please use Manual Intake.",
                category="disabled",
                telemetry=telemetry,
            )
        provider = get_extraction_provider()

    sanitization = sanitize_referral_text(raw_text)
    logger.info(
        "Extraction sanitized identifiers=%s",
        bool(sanitization.detected_identifiers),
        extra={"event": "referral_sanitized"},
    )

    try:
        extracted = provider.extract(sanitization.sanitized_text)
    except ExtractionError as e:
        # Production provider already attached full telemetry; injected
        # providers get minimal truthful telemetry.
        if e.telemetry is None:
            e.telemetry = _telemetry_for_injected(
                provider,
                extraction_method=extraction_method,
                run_id=run_id,
                started_at=started_at,
                monotonic_start=monotonic_start,
                outcome=e.category,
                error_category=e.category,
            )
        raise
    except Exception as e:
        telemetry = _telemetry_for_injected(
            provider,
            extraction_method=extraction_method,
            run_id=run_id,
            started_at=started_at,
            monotonic_start=monotonic_start,
            outcome="unexpected_internal",
            error_category=type(e).__name__,
        )
        raise ExtractionError(
            "Extraction failed (unexpected_internal). Provider request failed with a privacy-safe error.",
            category="unexpected_internal",
            telemetry=telemetry,
        ) from e

    inner = _provider_run(provider)
    if inner is not None:
        # Provider-reported run: keep its run_id/attempts/duration truth,
        # normalized to this boundary's method label.
        telemetry = inner.model_copy(update={
            "extraction_method": extraction_method,
            "run_id": run_id,
        })
    else:
        telemetry = _telemetry_for_injected(
            provider,
            extraction_method=extraction_method,
            run_id=run_id,
            started_at=started_at,
            monotonic_start=monotonic_start,
            outcome="success",
        )
    return extracted, telemetry


def extract_clinical_fields(
    raw_text: str,
    provider: ClinicalExtractionProvider | None = None,
) -> ExtractedReferral:
    """
    Backward-compatible wrapper returning only the extracted referral.
    Telemetry-aware callers should use extract_clinical_fields_with_telemetry.
    """
    extracted, _telemetry = extract_clinical_fields_with_telemetry(
        raw_text, provider=provider
    )
    return extracted
