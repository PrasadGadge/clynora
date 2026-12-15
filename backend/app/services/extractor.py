"""
ClinBridge extraction service.

This module is the application boundary for clinical extraction: raw referral
text is sanitized here, then only sanitized text crosses into a provider.
"""

import logging
import os

from dotenv import load_dotenv

from app.schemas.referral import ExtractedReferral
from app.services.extraction_providers import get_extraction_provider
from app.services.privacy import sanitize_referral_text

load_dotenv(override=True)

logger = logging.getLogger("clinbridge.extractor")


def extract_clinical_fields(raw_text: str) -> ExtractedReferral:
    """
    Sanitizes raw referral text, delegates sanitized text to the configured
    provider, and returns a validated ExtractedReferral.
    """
    enable_external = os.getenv("ENABLE_EXTERNAL_LLM", "true").lower() in ("true", "1", "yes")
    if not enable_external:
        raise ValueError("External AI extraction is disabled by system policy. Please use Manual Intake.")

    sanitization = sanitize_referral_text(raw_text)
    logger.info(
        "Extraction sanitized identifiers=%s",
        bool(sanitization.detected_identifiers),
        extra={"event": "referral_sanitized"},
    )

    provider = get_extraction_provider()
    return provider.extract(sanitization.sanitized_text)
