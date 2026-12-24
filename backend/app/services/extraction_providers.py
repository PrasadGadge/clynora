"""
ClinBridge clinical extraction providers.

Provider implementations receive sanitized referral text only. Raw referral
text and sanitizer metadata must stay outside this module.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
import uuid
from abc import ABC, abstractmethod
from datetime import datetime, timezone

from openai import OpenAI, OpenAIError
from pydantic import ValidationError

from app.config import Settings, load_settings
from app.schemas.referral import ExtractedReferral, ExtractionTelemetry
from app.services.privacy import sanitize_referral_text

logger = logging.getLogger("clinbridge.extractor")

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
PLACEHOLDER_KEYS = {"", "your_key_here"}

# Version identifiers recorded on every extraction run so results can be
# reproduced/investigated later. Bump PROMPT_VERSION when SYSTEM_PROMPT
# changes semantics; prompt_sha256 always reflects the exact prompt text.
EXTRACTION_VERSION = "extraction-v1"
PARSER_VERSION = "schema-parser-v1"
PROMPT_VERSION = "system-prompt-v1"
PROVIDER_NAME = "openrouter"
PROMPT_SHA256 = hashlib.sha256(b"").hexdigest()  # set after SYSTEM_PROMPT below

MAX_RETRIES = 3
INITIAL_BACKOFF = 0.8
BACKOFF_FACTOR = 1.5
MAX_RETRY_AFTER_SECONDS = 5.0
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

PROMPT_SHA256 = hashlib.sha256(SYSTEM_PROMPT.encode("utf-8")).hexdigest()


class ClinicalExtractionProvider(ABC):
    """Minimal provider interface for sanitized clinical extraction."""

    # Telemetry surface: providers may expose `name`, `model` and
    # `last_run` (ExtractionTelemetry) for the most recent extract() call.
    name: str | None = None
    model: str | None = None
    last_run: "ExtractionTelemetry | None" = None

    @abstractmethod
    def extract(self, sanitized_text: str) -> ExtractedReferral:
        """Extract structured referral data from sanitized referral text only."""


class PrivacyBoundaryError(ValueError):
    """Raised when sanitized provider input fails the outbound boundary guard."""


class MalformedOutputError(ValueError):
    """Provider returned content that is not parseable JSON."""


class SchemaValidationError(ValueError):
    """Provider JSON parsed but failed ExtractedReferral schema validation."""


class ExtractionError(ValueError):
    """
    Privacy-safe extraction failure carrying a stable failure category and,
    when available, the telemetry captured for the failed run. The message
    never contains raw referral text or provider payloads.
    """

    def __init__(self, message: str, *, category: str, telemetry: "ExtractionTelemetry | None" = None):
        super().__init__(message)
        self.category = category
        self.telemetry = telemetry


# Stable failure categories recorded on ExtractionTelemetry.outcome.
RETRYABLE_CATEGORIES = {"timeout", "provider_unavailable", "rate_limited", "provider_server_error"}
ALL_CATEGORIES = RETRYABLE_CATEGORIES | {
    "provider_auth_error", "provider_config_error", "provider_request_error",
    "malformed_output", "schema_validation_failure", "privacy_boundary",
    "unexpected_internal",
}


def _classify_provider_error(exc: BaseException) -> str:
    """Map an OpenAI SDK exception to a stable, privacy-safe category."""
    try:
        from openai import (
            APIConnectionError,
            APIStatusError,
            APITimeoutError,
            AuthenticationError,
            BadRequestError,
            InternalServerError,
            RateLimitError,
        )
    except Exception:  # pragma: no cover - openai is a hard dependency
        return "unexpected_internal"

    if isinstance(exc, APITimeoutError):
        return "timeout"
    if isinstance(exc, APIConnectionError):
        return "provider_unavailable"
    if isinstance(exc, RateLimitError):
        return "rate_limited"
    if isinstance(exc, AuthenticationError):
        return "provider_auth_error"
    if isinstance(exc, BadRequestError):
        return "provider_request_error"
    if isinstance(exc, InternalServerError):
        return "provider_server_error"
    if isinstance(exc, APIStatusError):
        status = getattr(exc, "status_code", None)
        if status == 429:
            return "rate_limited"
        if status in (401, 403):
            return "provider_auth_error"
        if isinstance(status, int) and 500 <= status < 600:
            return "provider_server_error"
        return "provider_request_error"
    if isinstance(exc, OpenAIError):
        return "provider_unavailable"
    return "unexpected_internal"


def _retry_after_seconds(exc: BaseException) -> float | None:
    """Bounded Retry-After hint from a rate-limit response, if present."""
    try:
        response = getattr(exc, "response", None)
        headers = getattr(response, "headers", None)
        if headers is None:
            return None
        raw = headers.get("retry-after") or headers.get("Retry-After")
        if raw is None:
            return None
        value = float(raw)
        if value < 0:
            return None
        return min(value, MAX_RETRY_AFTER_SECONDS)
    except Exception:
        return None


def _error_message_for(category: str, exc: BaseException | None) -> str:
    """Privacy-safe human message; only whitelisted prefixes pass through."""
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
            return f"Extraction failed ({category}). Details: {message}"
    return f"Extraction failed ({category}). Provider request failed with a privacy-safe error."


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def build_run_telemetry(
    *,
    run_id: str,
    extraction_method: str,
    provider: str | None,
    model: str | None,
    attempts: int,
    duration_ms: float | None,
    outcome: str,
    error_category: str | None = None,
    started_at: str | None = None,
    completed_at: str | None = None,
) -> ExtractionTelemetry:
    """Single constructor for run telemetry — providers and the extractor
    boundary share it so every run records identical version metadata."""
    return ExtractionTelemetry(
        run_id=run_id,
        extraction_method=extraction_method,
        provider=provider,
        model=model,
        prompt_version=PROMPT_VERSION if provider == PROVIDER_NAME else None,
        prompt_sha256=PROMPT_SHA256 if provider == PROVIDER_NAME else None,
        extraction_version=EXTRACTION_VERSION,
        parser_version=PARSER_VERSION,
        attempts=attempts,
        duration_ms=round(duration_ms, 2) if duration_ms is not None else None,
        outcome=outcome,
        error_category=error_category,
        started_at=started_at,
        completed_at=completed_at,
    )


class OpenRouterExtractionProvider(ClinicalExtractionProvider):
    """OpenRouter-backed clinical extraction provider.

    Model identity is resolved from validated settings once per extract()
    call — never from a module-level import-time binding — so a single run
    always uses one consistent provider/model/prompt configuration.
    """

    name = PROVIDER_NAME

    def extract(self, sanitized_text: str) -> ExtractedReferral:
        settings = load_settings()
        model = settings.openrouter_model
        self.model = model

        run_id = uuid.uuid4().hex
        started_at = _utcnow_iso()
        monotonic_start = time.monotonic()
        attempts = 0
        last_category: str | None = None
        last_exc: BaseException | None = None

        def _telemetry(outcome: str, error_category: str | None = None) -> ExtractionTelemetry:
            return build_run_telemetry(
                run_id=run_id,
                extraction_method="provider_llm",
                provider=PROVIDER_NAME,
                model=model,
                attempts=attempts,
                duration_ms=(time.monotonic() - monotonic_start) * 1000,
                outcome=outcome,
                error_category=error_category,
                started_at=started_at,
                completed_at=_utcnow_iso(),
            )

        try:
            for attempt in range(1, MAX_RETRIES + 1):
                attempts = attempt
                attempt_start = time.monotonic()
                logger.info(
                    "Extraction attempt %d/%d (model=%s, timeout=%.1fs)",
                    attempt,
                    MAX_RETRIES,
                    model,
                    REQUEST_TIMEOUT_SECONDS,
                    extra={"event": "provider_extraction_attempt"},
                )
                try:
                    content = self._request_extraction(sanitized_text, settings=settings, model=model)
                except PrivacyBoundaryError as e:
                    raise ExtractionError(
                        _error_message_for("privacy_boundary", e),
                        category="privacy_boundary",
                    ) from e
                except OpenAIError as e:
                    last_exc = e
                    last_category = _classify_provider_error(e)
                    logger.warning(
                        "Extraction attempt %d/%d transport failure (%s)",
                        attempt, MAX_RETRIES, last_category,
                        extra={
                            "event": "provider_extraction_attempt_failed",
                            "error_type": type(e).__name__,
                            "error_category": last_category,
                            "duration_ms": round((time.monotonic() - attempt_start) * 1000, 2),
                        },
                    )
                    if last_category in RETRYABLE_CATEGORIES and attempt < MAX_RETRIES:
                        backoff = INITIAL_BACKOFF * (BACKOFF_FACTOR ** (attempt - 1))
                        retry_after = _retry_after_seconds(e)
                        if retry_after is not None:
                            backoff = max(backoff, retry_after)
                        time.sleep(backoff)
                        continue
                    raise ExtractionError(
                        _error_message_for(last_category, e),
                        category=last_category,
                    ) from e
                except ValueError as e:
                    # Configuration/request-construction errors raised inside
                    # _request_extraction (missing key, empty provider
                    # response) are permanent — never retried.
                    last_exc = e
                    last_category = "provider_config_error"
                    raise ExtractionError(
                        _error_message_for(last_category, e),
                        category=last_category,
                    ) from e

                # Parse phase: malformed output and schema failures are
                # permanent — retrying cannot fix a bad payload.
                try:
                    result = self._parse_extraction(content)
                except MalformedOutputError as e:
                    raise ExtractionError(str(e), category="malformed_output") from e
                except SchemaValidationError as e:
                    raise ExtractionError(str(e), category="schema_validation_failure") from e

                elapsed = time.monotonic() - monotonic_start
                logger.info(
                    "Extraction succeeded on attempt %d in %.2fs",
                    attempt, elapsed,
                    extra={"event": "provider_extraction_succeeded",
                           "duration_ms": round(elapsed * 1000, 2), "attempts": attempt},
                )
                self.last_run = _telemetry("success")
                return result

            # Unreachable: the loop always returns or raises.
            raise ExtractionError(
                _error_message_for(last_category or "unexpected_internal", last_exc),
                category=last_category or "unexpected_internal",
            )
        except ExtractionError as e:
            telemetry = _telemetry(e.category, error_category=e.category)
            e.telemetry = telemetry
            self.last_run = telemetry
            logger.error(
                "Provider extraction failed",
                extra={
                    "event": "provider_extraction_failed",
                    "error_category": e.category,
                    "attempts": attempts,
                },
            )
            raise
        except Exception as e:  # unexpected internal failure — permanent
            telemetry = _telemetry("unexpected_internal", error_category="unexpected_internal")
            self.last_run = telemetry
            logger.error(
                "Provider extraction failed unexpectedly",
                extra={"event": "provider_extraction_failed",
                       "error_type": type(e).__name__},
            )
            raise ExtractionError(
                _error_message_for("unexpected_internal", e),
                category="unexpected_internal",
                telemetry=telemetry,
            ) from e

    def _request_extraction(self, sanitized_text: str, *, settings: Settings, model: str) -> str:
        _assert_safe_for_external_llm(sanitized_text)

        api_key = settings.openrouter_api_key.get_secret_value() if settings.openrouter_api_key else None
        if not api_key or api_key.strip() in PLACEHOLDER_KEYS:
            raise ValueError("OPENROUTER_API_KEY is not set")

        client = OpenAI(
            base_url=OPENROUTER_BASE_URL,
            api_key=api_key,
            timeout=REQUEST_TIMEOUT_SECONDS,
            default_headers={
            "HTTP-Referer": settings.openrouter_http_referer,
            "X-Title": settings.openrouter_app_title,
            },
        )

        response = client.chat.completions.create(
            model=model,
            max_tokens=4000,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": f"Referral text:\n\n{sanitized_text}"},
            ],
        )

        if not response.choices:
            raise ValueError(f"OpenRouter returned empty choices list (model='{model}')")

        choice = response.choices[0]
        if not getattr(choice, "message", None):
            raise ValueError(f"OpenRouter choice missing message attribute (model='{model}')")

        content = choice.message.content
        finish_reason = getattr(choice, "finish_reason", "unknown")

        if not content:
            raise ValueError(
                f"Extraction model returned empty text content "
                f"(finish_reason='{finish_reason}', model='{model}')."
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
            raise MalformedOutputError("Extraction model returned invalid structured JSON format.") from e

        try:
            return ExtractedReferral.model_validate(parsed)
        except ValidationError as e:
            raise SchemaValidationError(f"Extracted data schema validation failed: {e.error_count()} validation error(s).") from e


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
