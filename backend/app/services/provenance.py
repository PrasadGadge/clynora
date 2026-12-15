"""
Deterministic source traceability for extracted referral fields.

This module never calls an external provider. It only attempts conservative
local matching between extracted values and the referral text already available
to the pipeline. If evidence cannot be found, source stays null.
"""

from __future__ import annotations

import re
from typing import Any, Iterable

from app.schemas.referral import ExtractedReferral, SourceEvidence

_NEGATION_PATTERNS = (
    r"\bno\b",
    r"\bnot\b",
    r"\bdenies?\b",
    r"\bdenied\b",
    r"\bwithout\b",
    r"\bnegative\s+for\b",
    r"\babsence\s+of\b",
    r"\bno\s+evidence\s+of\b",
    r"\bruled\s+out\b",
    r"\bfree\s+of\b",
)

_UNCERTAINTY_PATTERNS = (
    r"\bpossible\b",
    r"\bpossibly\b",
    r"\bsuspected\b",
    r"\bsuspicion\s+of\b",
    r"\bquestionable\b",
    r"\buncertain\b",
    r"\bunclear\b",
    r"\brule\s+out\b",
    r"\br/o\b",
    r"\bquery\b",
    r"\bconcern\s+for\b",
    r"\bmay\s+have\b",
    r"\bmight\s+have\b",
    r"\?",
)


def generate_source_evidence(raw_text: str, extracted: ExtractedReferral) -> dict[str, SourceEvidence]:
    spans = _source_spans(raw_text)
    evidence: dict[str, SourceEvidence] = {}

    _add(evidence, spans, "patient.patient_age", extracted.patient.patient_age)
    _add(evidence, spans, "patient.patient_sex", extracted.patient.patient_sex)
    _add(evidence, spans, "situation.reason_for_referral", extracted.situation.reason_for_referral)
    _add(evidence, spans, "situation.urgency_documented", extracted.situation.urgency_documented)
    _add(evidence, spans, "background.history", extracted.background.history)
    _add(evidence, spans, "background.medications", extracted.background.medications)
    _add(evidence, spans, "background.allergies", extracted.background.allergies)
    _add(evidence, spans, "assessment.vitals.blood_pressure", extracted.assessment.vitals.blood_pressure)
    _add(evidence, spans, "assessment.vitals.heart_rate", extracted.assessment.vitals.heart_rate)
    _add(evidence, spans, "assessment.vitals.spo2", extracted.assessment.vitals.spo2)
    _add(evidence, spans, "assessment.vitals.temperature", extracted.assessment.vitals.temperature)
    _add(evidence, spans, "assessment.investigations", extracted.assessment.investigations)
    _add(evidence, spans, "assessment.diagnosis_documented", extracted.assessment.diagnosis_documented)
    _add(evidence, spans, "assessment.imaging", extracted.assessment.imaging)
    _add(evidence, spans, "recommendation.referred_to", extracted.recommendation.referred_to)
    _add(evidence, spans, "recommendation.referring_physician_contact", extracted.recommendation.referring_physician_contact)
    _add(evidence, spans, "recommendation.treatment_documented", extracted.recommendation.treatment_documented)

    return evidence


def _add(
    evidence: dict[str, SourceEvidence],
    spans: list[str],
    field_name: str,
    value: Any,
) -> None:
    evidence[field_name] = SourceEvidence(
        field_name=field_name,
        value=value,
        source=_find_source(spans, value),
    )


def _source_spans(raw_text: str) -> list[str]:
    if not raw_text:
        return []
    spans = []
    for line in raw_text.splitlines():
        for part in re.split(r"(?<=[.!?;])\s+", line):
            cleaned = part.strip()
            if cleaned:
                spans.append(cleaned)
    return spans


def _find_source(spans: list[str], value: Any) -> str | None:
    values = list(_candidate_values(value))
    if not values:
        return None

    if isinstance(value, list):
        matched_spans = [_find_candidate_source(spans, candidate) for candidate in values]
        if any(span is None for span in matched_spans):
            return None
        unique_spans = set(matched_spans)
        if len(unique_spans) == 1:
            return matched_spans[0]
        return None

    return _find_candidate_source(spans, values[0])


def _find_candidate_source(spans: list[str], candidate: str) -> str | None:
    supported_spans = []
    has_conflicting_mention = False

    for span in spans:
        if not _contains_value(span, candidate):
            continue
        if _has_conflicting_context(span, candidate):
            has_conflicting_mention = True
            continue
        supported_spans.append(span)

    if has_conflicting_mention:
        return None
    if supported_spans:
        return supported_spans[0]
    return None


def _candidate_values(value: Any) -> Iterable[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, dict):
        return [str(item).strip() for item in value.values() if str(item).strip()]
    text = str(value).strip()
    return [text] if text else []


def _contains_value(span: str, value: str) -> bool:
    if not value:
        return False
    span_lower = span.lower()
    value_lower = value.lower()

    if value_lower in {"male", "female"}:
        shorthand = "m" if value_lower == "male" else "f"
        if re.search(rf"\b\d{{1,3}}\s*{shorthand}\b", span_lower):
            return True

    return _literal_match(span_lower, value_lower) is not None


def _literal_match(span_lower: str, value_lower: str) -> re.Match[str] | None:
    escaped = re.escape(value_lower)
    if re.fullmatch(r"[a-z0-9][a-z0-9\s-]*[a-z0-9]", value_lower):
        return re.search(rf"(?<![a-z0-9]){escaped}(?![a-z0-9])", span_lower)
    return re.search(escaped, span_lower)


def _has_conflicting_context(span: str, value: str) -> bool:
    span_lower = span.lower()
    value_lower = value.lower()
    match = _literal_match(span_lower, value_lower)
    if match is None:
        if value_lower not in {"male", "female"}:
            return False
        window = span_lower
    else:
        window_start = max(0, match.start() - 60)
        window_end = min(len(span_lower), match.end() + 25)
        window = span_lower[window_start:window_end]

    return any(re.search(pattern, window) for pattern in (*_NEGATION_PATTERNS, *_UNCERTAINTY_PATTERNS))
