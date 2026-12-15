"""
ClinBridge clinical extraction providers.

Provider implementations receive sanitized referral text only. Raw referral
text and sanitizer metadata must stay outside this module.
"""

from __future__ import annotations

import json
import logging
import os
import time
from abc import ABC, abstractmethod

from dotenv import load_dotenv
from openai import OpenAI, OpenAIError
from pydantic import ValidationError

from app.schemas.referral import ExtractedReferral
from app.services.privacy import sanitize_referral_text

load_dotenv(override=True)

logger = logging.getLogger("clinbridge.extractor")

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
MODEL = os.getenv("OPENROUTER_MODEL", "minimax/minimax-m3")
PLACEHOLDER_KEYS = {"", "your_key_here"}

MAX_RETRIES = 3
INITIAL_BACKOFF = 0.8
BACKOFF_FACTOR = 1.5
REQUEST_TIMEOUT_SECONDS = 5.0

SYSTEM_PROMPT = """You are a clinical referral extraction engine. You extract \
structured data from a referral document. You do not diagnose, treat, or \
interpret. You do not fill in missing information with plausible defaults.

STRICT RULES:
1. Extract only information explicitly present in the referral text.
2. Never infer, assume, or guess a value that isn't stated.
3. Never assume "normal" vitals when a value is not documented.
4. Never invent allergies, medications, urgency, or recommendations.
5. If a field is absent from the text, return null (or [] for lists). \
Do not write "not documented", "none", "N/A", or similar text into the field \
itself -- leave it null/[] and let the caller report absence separately.
6. Do not convert missing allergy information into "No known allergies." \
Absence of a mention is not evidence of absence of allergy.
7. Recognize common clinical shorthand (c/o, Hx, DM, HTN, PCN, ASA) and \
extract the meaning where it is unambiguous, but do not expand abbreviations \
into claims the text doesn't support. Keep the extracted value as written in \
the source (e.g. keep "PCN" as "PCN", do not silently expand to "Penicillin") \
so downstream string-matching stays consistent.
8. Output ONLY valid JSON matching the schema below. No prose, no markdown \
fences, no commentary.

SCHEMA:
{
  "patient": {"patient_age": int|null, "patient_sex": string|null},
  "situation": {
    "reason_for_referral": string|null,
    "urgency_documented": string|null,
    "urgency_source": "document" | "not_documented"
  },
  "background": {
    "history": string|null,
    "medications": [string],
    "allergies": [string]
  },
  "assessment": {
    "vitals": {
      "blood_pressure": string|null,
      "heart_rate": string|null,
      "spo2": string|null,
      "temperature": string|null
    },
    "investigations": [string],
    "diagnosis_documented": string|null,
    "imaging": [string]
  },
  "recommendation": {
    "referred_to": string|null,
    "referring_physician_contact": string|null,
    "treatment_documented": string|null
  }
}"""


class ClinicalExtractionProvider(ABC):
    """Minimal provider interface for sanitized clinical extraction."""

    @abstractmethod
    def extract(self, sanitized_text: str) -> ExtractedReferral:
        """Extract structured referral data from sanitized referral text only."""


class PrivacyBoundaryError(ValueError):
    """Raised when sanitized provider input fails the outbound boundary guard."""


class OpenRouterExtractionProvider(ClinicalExtractionProvider):
    """OpenRouter-backed clinical extraction provider."""

    def extract(self, sanitized_text: str) -> ExtractedReferral:
        last_exception = None

        for attempt in range(1, MAX_RETRIES + 1):
            start_time = time.time()
            try:
                logger.info(
                    "Extraction attempt %d/%d (model=%s, timeout=%.1fs)",
                    attempt,
                    MAX_RETRIES,
                    MODEL,
                    REQUEST_TIMEOUT_SECONDS,
                    extra={"event": "provider_extraction_attempt"},
                )
                content = self._request_extraction(sanitized_text)

                elapsed = time.time() - start_time
                logger.info(
                    "Attempt %d succeeded in %.2fs",
                    attempt,
                    elapsed,
                    extra={"event": "provider_extraction_succeeded", "duration_ms": round(elapsed * 1000, 2)},
                )

                return self._parse_extraction(content)

            except PrivacyBoundaryError as e:
                logger.warning(
                    "Extraction payload rejected by privacy boundary",
                    extra={"event": "provider_extraction_failed", "error_type": "PrivacyBoundaryError"},
                )
                raise ValueError(str(e)) from e

            except (OpenAIError, ValueError, Exception) as e:
                elapsed = time.time() - start_time
                last_exception = e
                logger.warning(
                    "Extraction attempt %d/%d failed after %.2fs (%s)",
                    attempt,
                    MAX_RETRIES,
                    elapsed,
                    type(e).__name__,
                    extra={
                        "event": "provider_extraction_attempt_failed",
                        "error_type": type(e).__name__,
                        "duration_ms": round(elapsed * 1000, 2),
                    },
                )
                if attempt < MAX_RETRIES:
                    sleep_time = INITIAL_BACKOFF * (BACKOFF_FACTOR ** (attempt - 1))
                    time.sleep(sleep_time)

        detail = _safe_extraction_error_detail(last_exception)
        logger.error(
            "Provider extraction failed after max retries",
            extra={
                "event": "provider_extraction_failed",
                "error_type": type(last_exception).__name__ if last_exception else "UnknownError",
            },
        )
        raise ValueError(f"Extraction failed after {MAX_RETRIES} attempts. {detail}") from last_exception

    def _request_extraction(self, sanitized_text: str) -> str:
        _assert_safe_for_external_llm(sanitized_text)

        api_key = os.getenv("OPENROUTER_API_KEY")
        if not api_key or api_key.strip() in PLACEHOLDER_KEYS:
            raise ValueError("OPENROUTER_API_KEY is not set")

        client = OpenAI(
            base_url=OPENROUTER_BASE_URL,
            api_key=api_key,
            timeout=REQUEST_TIMEOUT_SECONDS,
            default_headers={
                "HTTP-Referer": os.getenv("OPENROUTER_HTTP_REFERER", "http://localhost:8000"),
                "X-Title": os.getenv("OPENROUTER_APP_TITLE", "ClinBridge"),
            },
        )

        response = client.chat.completions.create(
            model=MODEL,
            max_tokens=4000,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": f"Referral text:\n\n{sanitized_text}"},
            ],
        )

        if not response.choices:
            raise ValueError(f"OpenRouter returned empty choices list (model='{MODEL}')")

        choice = response.choices[0]
        if not getattr(choice, "message", None):
            raise ValueError(f"OpenRouter choice missing message attribute (model='{MODEL}')")

        content = choice.message.content
        finish_reason = getattr(choice, "finish_reason", "unknown")

        if not content:
            raise ValueError(
                f"Extraction model returned empty text content "
                f"(finish_reason='{finish_reason}', model='{MODEL}')."
            )

        return content

    def _parse_extraction(self, content: str) -> ExtractedReferral:
        cleaned = content.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.strip("`")
            if cleaned.startswith("json"):
                cleaned = cleaned[4:]
            cleaned = cleaned.strip()

        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError as e:
            raise ValueError("Extraction model returned invalid structured JSON format.") from e

        try:
            return ExtractedReferral.model_validate(parsed)
        except ValidationError as e:
            raise ValueError(f"Extracted data schema validation failed: {e.error_count()} validation error(s).") from e


def get_extraction_provider() -> ClinicalExtractionProvider:
    """Single selection point for D.4 extraction provider configuration."""
    return OpenRouterExtractionProvider()


def _assert_safe_for_external_llm(sanitized_text: str) -> None:
    """
    Deterministic boundary invariant: once text is sanitized, running the
    conservative sanitizer again must not find more supported identifiers.
    """
    boundary_check = sanitize_referral_text(sanitized_text)
    if boundary_check.sanitized_text != sanitized_text or boundary_check.detected_identifiers:
        raise PrivacyBoundaryError("External extraction payload rejected by privacy boundary.")


def _safe_extraction_error_detail(exc: Exception | None) -> str:
    """Return only pre-approved, non-payload-bearing error details."""
    if isinstance(exc, ValueError):
        message = str(exc)
        safe_prefixes = (
            "External AI extraction is disabled",
            "OPENROUTER_API_KEY is not set",
            "OpenRouter returned empty choices list",
            "OpenRouter choice missing message attribute",
            "Extraction model returned empty text content",
            "Extraction model returned invalid structured JSON format.",
            "Extracted data schema validation failed:",
            "External extraction payload rejected by privacy boundary.",
        )
        if message.startswith(safe_prefixes):
            return f"Details: {message}"
    return "Provider request failed with a privacy-safe error."
