"""
Deterministic source traceability for extracted referral fields.

This module never calls an external provider. It only attempts conservative
local matching between extracted values and the referral text already available
to the pipeline. If evidence cannot be found, source stays null.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any, Iterable

from app.schemas.referral import (
    EvidenceSpan,
    ExtractedReferral,
    FieldEvidence,
    ItemEvidence,
    SourceEvidence,
)
from app.services.privacy import SANITIZER_VERSION, sanitize_referral_text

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


# ---------------------------------------------------------------------------
# Evidence V2 (Phase 2B)
#
# Privacy contract: excerpts are ALWAYS verbatim slices of the named source
# representation passed in — callers pass the SANITIZED referral text, never
# raw text. Offsets are character offsets into exactly that representation.
# Every excerpt is re-checked against the sanitizer before being emitted
# (fail closed): if a second sanitization pass would change it, the span is
# dropped and the field reports an explicit unavailable reason instead.
# ---------------------------------------------------------------------------

SOURCE_REPRESENTATION_SANITIZED = "sanitized_referral_v1"
EVIDENCE_VERSION = "evidence-v2"
_MAX_SPANS_PER_FIELD = 10


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _spans_with_offsets(text: str) -> list[tuple[int, int, str]]:
    """
    Sentence/line spans with character offsets into `text`. Span strings are
    the same cleaned segments the legacy matcher uses; offsets are located by
    sequential search so repeated identical spans stay ordered.
    """
    result: list[tuple[int, int, str]] = []
    cursor = 0
    for span in _source_spans(text):
        idx = text.find(span, cursor)
        if idx == -1:
            continue
        result.append((idx, idx + len(span), span))
        cursor = idx + len(span)
    return result


def _excerpt_is_safe(excerpt: str) -> bool:
    """
    Fail-closed excerpt check: re-running the sanitizer on the excerpt must
    be a no-op. If it would mask anything, the excerpt is withheld.
    """
    check = sanitize_referral_text(excerpt)
    return check.sanitized_text == excerpt and not check.detected_identifiers


def _match_method(span: str, candidate: str) -> str:
    """exact = literal (case-insensitive) substring; normalized = shorthand/alias."""
    if candidate.lower() in span.lower():
        return "exact"
    return "normalized"


def _value_spans(
    spans: list[tuple[int, int, str]],
    candidate: str,
    *,
    source_id: str,
    source_hash: str,
    source_text: str,
) -> tuple[list[EvidenceSpan], list[EvidenceSpan]]:
    """Return (supporting, conflicting) EvidenceSpans for one candidate value."""
    supporting: list[EvidenceSpan] = []
    conflicting: list[EvidenceSpan] = []
    for start, end, span_text in spans:
        if not _contains_value(span_text, candidate):
            continue
        excerpt = span_text.strip()
        if not _excerpt_is_safe(excerpt):
            continue  # fail closed — never emit a possibly-unredacted excerpt
        ev = EvidenceSpan(
            source_id=source_id,
            source_hash=source_hash,
            source_representation=SOURCE_REPRESENTATION_SANITIZED,
            start=start,
            end=end,
            excerpt=excerpt,
            match_method=_match_method(span_text, candidate),
            sanitization_version=SANITIZER_VERSION,
        )
        if _has_conflicting_context(span_text, candidate):
            conflicting.append(ev)
        else:
            supporting.append(ev)
        if len(supporting) + len(conflicting) >= _MAX_SPANS_PER_FIELD * 2:
            break
    return supporting[:_MAX_SPANS_PER_FIELD], conflicting[:_MAX_SPANS_PER_FIELD]


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


def _masked_only_in_raw(candidate: str, raw_text: str | None) -> bool:
    """
    True when the candidate is present in the raw referral text but could
    not be matched in the sanitized source — i.e. its only mentions sit in
    masked identifier regions. Used to report masked_identifier honestly
    WITHOUT ever returning the raw excerpt.
    """
    if not raw_text:
        return False
    cand = _norm(candidate)
    if not cand:
        return False
    return cand in _norm(raw_text)


def _field_evidence_for_value(
    field_path: str,
    value: Any,
    spans: list[tuple[int, int, str]],
    *,
    source_id: str,
    source_hash: str,
    source_text: str,
    extraction_method: str | None,
    provider: str | None,
    model: str | None,
    extraction_version: str | None,
    raw_text_for_mask_check: str | None,
) -> FieldEvidence:
    base = dict(
        field_path=field_path,
        extracted_value=value,
        extraction_method=extraction_method,
        provider=provider,
        model=model,
        extraction_version=extraction_version,
        validation_state="not_validated",
        clinician_state="unreviewed",
    )

    if is_blank(value):
        return FieldEvidence(**base)

    if isinstance(value, list):
        items: list[ItemEvidence] = []
        all_supporting: list[EvidenceSpan] = []
        all_conflicting: list[EvidenceSpan] = []
        seen_support: set[tuple] = set()
        seen_conflict: set[tuple] = set()
        any_support = any_conflict_only = False
        for item in value:
            item_str = str(item).strip()
            if not item_str:
                continue
            sup, con = _value_spans(
                spans, item_str,
                source_id=source_id, source_hash=source_hash, source_text=source_text,
            )
            reason = None
            if sup:
                any_support = True
            elif con:
                any_conflict_only = True
                reason = "conflicting_mentions"
            elif _masked_only_in_raw(item_str, raw_text_for_mask_check):
                reason = "masked_identifier"
            else:
                reason = "no_match"
            items.append(ItemEvidence(value=item_str, supporting=sup,
                                      conflicting=con, unavailable_reason=reason))
            for ev in sup:
                key = (ev.start, ev.end, ev.excerpt)
                if key not in seen_support:
                    seen_support.add(key)
                    all_supporting.append(ev)
            for ev in con:
                key = (ev.start, ev.end, ev.excerpt)
                if key not in seen_conflict:
                    seen_conflict.add(key)
                    all_conflicting.append(ev)
        reason = None
        if not any_support:
            reason = "conflicting_mentions" if any_conflict_only else "no_match"
        return FieldEvidence(
            **base,
            supporting=all_supporting,
            conflicting=all_conflicting,
            unavailable_reason=reason,
            items=items or None,
        )

    # scalar value
    candidate = str(value).strip()
    sup, con = _value_spans(
        spans, candidate,
        source_id=source_id, source_hash=source_hash, source_text=source_text,
    )
    reason = None
    if not sup:
        if con:
            reason = "conflicting_mentions"
        elif _masked_only_in_raw(candidate, raw_text_for_mask_check):
            reason = "masked_identifier"
        else:
            reason = "no_match"
    return FieldEvidence(
        **base,
        supporting=sup,
        conflicting=con,
        unavailable_reason=reason,
    )


def verify_evidence_span(span: EvidenceSpan, source_text: str) -> bool:
    """
    Verify a span against a candidate source representation: hash must
    match, offsets must be in range, and the excerpt must equal the exact
    slice. Returns False on any mismatch — callers must fail closed.
    """
    if span.source_hash != _sha256_text(source_text or ""):
        return False
    if span.start is None or span.end is None:
        return span.excerpt in (source_text or "")
    if span.start < 0 or span.end > len(source_text or "") or span.start >= span.end:
        return False
    return source_text[span.start:span.end].strip() == span.excerpt.strip()


def is_blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, list):
        return len(value) == 0
    if isinstance(value, str):
        return value.strip() == ""
    return False


def generate_evidence_v2(
    source_text: str,
    extracted: ExtractedReferral,
    *,
    source_id: str = "referral_source",
    extraction_method: str | None = None,
    provider: str | None = None,
    model: str | None = None,
    extraction_version: str | None = None,
    raw_text_for_mask_check: str | None = None,
) -> dict[str, FieldEvidence]:
    """
    Evidence V2 generator. `source_text` MUST be the sanitized source
    representation (sanitized_referral_v1) — callers pass the output of
    sanitize_referral_text, never raw referral text. `raw_text_for_mask_check`
    is optional raw text used ONLY to detect masked_identifier cases; it is
    never excerpted or returned.
    """
    source_hash = _sha256_text(source_text or "")
    spans = _spans_with_offsets(source_text or "")
    source_available = bool((source_text or "").strip())

    evidence: dict[str, FieldEvidence] = {}
    field_specs = [
        ("patient.patient_age", extracted.patient.patient_age),
        ("patient.patient_sex", extracted.patient.patient_sex),
        ("situation.reason_for_referral", extracted.situation.reason_for_referral),
        ("situation.urgency_documented", extracted.situation.urgency_documented),
        ("background.history", extracted.background.history),
        ("background.medications", extracted.background.medications),
        ("background.allergies", extracted.background.allergies),
        ("assessment.vitals.blood_pressure", extracted.assessment.vitals.blood_pressure),
        ("assessment.vitals.heart_rate", extracted.assessment.vitals.heart_rate),
        ("assessment.vitals.spo2", extracted.assessment.vitals.spo2),
        ("assessment.vitals.temperature", extracted.assessment.vitals.temperature),
        ("assessment.investigations", extracted.assessment.investigations),
        ("assessment.diagnosis_documented", extracted.assessment.diagnosis_documented),
        ("assessment.imaging", extracted.assessment.imaging),
        ("recommendation.referred_to", extracted.recommendation.referred_to),
        ("recommendation.referring_physician_contact", extracted.recommendation.referring_physician_contact),
        ("recommendation.treatment_documented", extracted.recommendation.treatment_documented),
    ]

    for field_path, value in field_specs:
        if not source_available:
            evidence[field_path] = FieldEvidence(
                field_path=field_path,
                extracted_value=value,
                unavailable_reason="source_unavailable",
                extraction_method=extraction_method,
                provider=provider,
                model=model,
                extraction_version=extraction_version,
                validation_state="not_validated",
                clinician_state="unreviewed",
            )
            continue
        evidence[field_path] = _field_evidence_for_value(
            field_path, value, spans,
            source_id=source_id,
            source_hash=source_hash,
            source_text=source_text,
            extraction_method=extraction_method,
            provider=provider,
            model=model,
            extraction_version=extraction_version,
            raw_text_for_mask_check=raw_text_for_mask_check,
        )

    return evidence
