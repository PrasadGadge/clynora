"""ClinBridge Phase 2A evaluation metrics.

All metrics are SOFTWARE-CORRECTNESS measurements of the extraction
pipeline against the synthetic ground-truth dataset. They are NOT clinical
accuracy measures and must never be reported as such.

Definitions (documented in backend/eval/README.md):

- Field-level precision/recall use NORMALIZED matching as "correct".
- Exact-match accuracy: raw Python equality (lists order-sensitive).
- Normalized-match accuracy: documented conservative normalization only
  (case, whitespace, trailing punctuation). No medical equivalence.
- Unsupported extraction: predicted non-empty value that is neither
  normalized-equal to the expected value nor grounded in the raw text or
  the example's annotated supporting spans.
- Omission: expected non-empty but predicted empty.
- Missing-information detection: set comparison of validator
  missing_fields vs expected missing_fields.
- Negation handling: on explicit_negative / negated_statement examples,
  fraction of guard fields (expected-empty clinical content fields) that
  remain empty in the prediction.
- Conflict detection: category-level set comparison using the documented
  conflict-string -> category mapping.
- Evidence attribution precision: predicted values that the production
  provenance matcher itself can find inside the returned excerpt.
- Evidence coverage: fraction of predicted non-empty provenance-mapped
  fields that received a non-null source excerpt.
"""

from __future__ import annotations

import re
from typing import Any

from app.services.provenance import _contains_value  # production matcher, reused

# All leaf field paths compared by the harness (19 fields).
FIELD_PATHS = [
    "patient.patient_age",
    "patient.patient_sex",
    "situation.reason_for_referral",
    "situation.urgency_documented",
    "situation.urgency_source",
    "background.history",
    "background.medications",
    "background.allergies",
    "assessment.vitals.blood_pressure",
    "assessment.vitals.heart_rate",
    "assessment.vitals.spo2",
    "assessment.vitals.temperature",
    "assessment.investigations",
    "assessment.diagnosis_documented",
    "assessment.imaging",
    "recommendation.referred_to",
    "recommendation.referring_physician_contact",
    "recommendation.treatment_documented",
]

# Fields the production provenance generator attempts to evidence (18).
PROVENANCE_PATHS = [
    "patient.patient_age",
    "patient.patient_sex",
    "situation.reason_for_referral",
    "situation.urgency_documented",
    "background.history",
    "background.medications",
    "background.allergies",
    "assessment.vitals.blood_pressure",
    "assessment.vitals.heart_rate",
    "assessment.vitals.spo2",
    "assessment.vitals.temperature",
    "assessment.investigations",
    "assessment.diagnosis_documented",
    "assessment.imaging",
    "recommendation.referred_to",
    "recommendation.referring_physician_contact",
    "recommendation.treatment_documented",
]

# Clinical content fields used as negation guards: expected-empty in
# negated/explicit-negative examples must remain empty.
NEGATION_GUARD_PATHS = [
    "background.history",
    "background.medications",
    "background.allergies",
    "assessment.diagnosis_documented",
    "assessment.investigations",
    "assessment.imaging",
]

NEGATION_CATEGORIES = {"explicit_negative", "negated_statement"}

_TRAILING_PUNCT = re.compile(r"[\s.,;:]+$")
_WS = re.compile(r"\s+")


def normalize_text(value: Any) -> str:
    """Conservative documented normalization: case + whitespace + trailing punctuation."""
    if value is None:
        return ""
    text = str(value).strip().lower()
    text = _WS.sub(" ", text)
    return _TRAILING_PUNCT.sub("", text)


def is_empty(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, list):
        return len(value) == 0
    if isinstance(value, str):
        return value.strip() == ""
    return False


def flatten_extracted(extracted: Any) -> dict[str, Any]:
    """Flatten an ExtractedReferral (or its model_dump) to leaf paths."""
    data = extracted.model_dump() if hasattr(extracted, "model_dump") else extracted
    flat: dict[str, Any] = {}
    for path in FIELD_PATHS:
        node: Any = data
        for part in path.split("."):
            if isinstance(node, dict):
                node = node.get(part)
            else:
                node = None
                break
        flat[path] = node
    return flat


def _exact_equal(pred: Any, exp: Any) -> bool:
    """Exact match: raw Python equality; lists are order-sensitive."""
    if is_empty(pred) and is_empty(exp):
        return True
    if is_empty(pred) != is_empty(exp):
        return False
    if isinstance(pred, list) and isinstance(exp, list):
        return [str(x) for x in pred] == [str(x) for x in exp]
    if isinstance(pred, (int, float)) and isinstance(exp, (int, float)):
        return pred == exp
    return str(pred) == str(exp)


def _normalized_equal(pred: Any, exp: Any) -> bool:
    """Normalized match: documented conservative normalization only."""
    if is_empty(pred) and is_empty(exp):
        return True
    if is_empty(pred) != is_empty(exp):
        return False
    if isinstance(pred, list) and isinstance(exp, list):
        p = sorted(normalize_text(x) for x in pred)
        e = sorted(normalize_text(x) for x in exp)
        return p == e
    return normalize_text(pred) == normalize_text(exp)


def _evidence_excerpt(entry: Any) -> str | None:
    """Best available excerpt for coverage/precision scoring, V2 or legacy."""
    if entry is None:
        return None
    get = (lambda k: entry.get(k)) if isinstance(entry, dict) else (lambda k: getattr(entry, k, None))
    supporting = get("supporting")
    if supporting:
        first = supporting[0]
        return first.get("excerpt") if isinstance(first, dict) else getattr(first, "excerpt", None)
    return get("source")


def _candidates(value: Any) -> list[str]:
    if is_empty(value):
        return []
    if isinstance(value, list):
        return [str(x) for x in value]
    return [str(value)]


def _grounded(candidate: str, raw_text_norm: str, spans_norm: list[str]) -> bool:
    cand = normalize_text(candidate)
    if not cand:
        return False
    if cand in raw_text_norm:
        return True
    return any(cand in span for span in spans_norm)


def conflict_categories(conflict_strings: list[str]) -> list[str]:
    """Documented mapping from validator conflict prose to categories."""
    categories = set()
    for text in conflict_strings:
        lower = text.lower()
        if "medication-allergy" in lower or "medication_allergy" in lower:
            categories.add("medication_allergy")
        if "demographic" in lower:
            categories.add("demographic")
        if "outside expected" in lower or "not in expected" in lower:
            categories.add("range_format")
        if "duplicate" in lower:
            categories.add("duplicate")
    return sorted(categories)


def _prf1(tp: int, fp: int, fn: int) -> dict[str, Any]:
    precision = tp / (tp + fp) if (tp + fp) else None
    recall = tp / (tp + fn) if (tp + fn) else None
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision is not None and recall is not None and (precision + recall) > 0
        else None
    )
    return {
        "tp": tp, "fp": fp, "fn": fn,
        "precision": precision, "recall": recall, "f1": f1,
    }


def score_example(
    raw_text: str,
    category: str,
    expected_flat: dict[str, Any],
    expected_missing: list[str],
    expected_conflict_categories: list[str],
    supporting_spans: dict[str, list[str]],
    predicted_flat: dict[str, Any] | None,
    validation_missing: list[str] | None,
    validation_conflicts: list[str] | None,
    source_evidence: dict[str, Any] | None,
    extraction_succeeded: bool,
) -> dict[str, Any]:
    """Score one example. predicted_flat is None when extraction failed."""
    result: dict[str, Any] = {
        "category": category,
        "extraction_succeeded": extraction_succeeded,
        "structured_output_valid": extraction_succeeded,
    }

    if not extraction_succeeded or predicted_flat is None:
        result.update({
            "field_precision": None, "field_recall": None,
            "exact_match_accuracy": None, "normalized_match_accuracy": None,
            "omission_rate": None, "unsupported_extraction_rate": None,
            "missing_detection": None, "negation_accuracy": None,
            "conflict_precision": None, "conflict_recall": None,
            "evidence_precision": None, "evidence_coverage": None,
        })
        return result

    # --- field-level P/R (normalized match = correct) ---
    tp = fp = fn = 0
    exact_hits = norm_hits = total = 0
    omissions = 0
    expected_nonempty = 0
    predicted_nonempty = 0
    unsupported = 0
    grounded_fields = 0

    raw_norm = normalize_text(raw_text)

    for path in FIELD_PATHS:
        pred = predicted_flat.get(path)
        exp = expected_flat.get(path)
        total += 1

        p_empty, e_empty = is_empty(pred), is_empty(exp)
        match = _normalized_equal(pred, exp)
        if p_empty and e_empty:
            pass  # TN
        elif not p_empty and match:
            tp += 1
        elif not p_empty and not match:
            fp += 1
            if not e_empty:
                fn += 1
        else:  # pred empty, exp non-empty
            fn += 1
            omissions += 1

        if _exact_equal(pred, exp):
            exact_hits += 1
        if match:
            norm_hits += 1

        if not e_empty:
            expected_nonempty += 1
        if not p_empty:
            predicted_nonempty += 1
            # unsupported extraction check
            if not _normalized_equal(pred, exp):
                spans_norm = [normalize_text(s) for s in supporting_spans.get(path, [])]
                ok = all(
                    _grounded(c, raw_norm, spans_norm) for c in _candidates(pred)
                )
                if ok:
                    grounded_fields += 1
                else:
                    unsupported += 1
            else:
                grounded_fields += 1

    pr = _prf1(tp, fp, fn)
    result["field_precision"] = pr["precision"]
    result["field_recall"] = pr["recall"]
    result["field_f1"] = pr["f1"]
    result["field_counts"] = {"tp": tp, "fp": fp, "fn": fn}
    result["exact_match_accuracy"] = exact_hits / total if total else None
    result["normalized_match_accuracy"] = norm_hits / total if total else None
    result["omission_rate"] = omissions / expected_nonempty if expected_nonempty else None
    result["unsupported_extraction_rate"] = (
        unsupported / predicted_nonempty if predicted_nonempty else None
    )
    result["_counts"] = {
        "fields_total": total,
        "exact_hits": exact_hits,
        "norm_hits": norm_hits,
        "expected_nonempty": expected_nonempty,
        "predicted_nonempty": predicted_nonempty,
        "omissions": omissions,
        "unsupported": unsupported,
        "grounded": grounded_fields,
    }

    # --- missing-information detection ---
    actual_missing = set(validation_missing or [])
    expected_missing_set = set(expected_missing)
    m_tp = len(actual_missing & expected_missing_set)
    m_fp = len(actual_missing - expected_missing_set)
    m_fn = len(expected_missing_set - actual_missing)
    result["missing_detection"] = {
        "exact_set_match": actual_missing == expected_missing_set,
        **_prf1(m_tp, m_fp, m_fn),
    }

    # --- negation handling (guard fields only, negation categories) ---
    if category in NEGATION_CATEGORIES:
        guards = [p for p in NEGATION_GUARD_PATHS if is_empty(expected_flat.get(p))]
        if guards:
            correct = sum(1 for p in guards if is_empty(predicted_flat.get(p)))
            result["negation_accuracy"] = correct / len(guards)
            result["_negation"] = {"correct": correct, "total": len(guards)}
        else:
            result["negation_accuracy"] = None
    else:
        result["negation_accuracy"] = None

    # --- conflict detection (category level) ---
    actual_cats = set(conflict_categories(validation_conflicts or []))
    expected_cats = set(expected_conflict_categories)
    c_tp = len(actual_cats & expected_cats)
    c_fp = len(actual_cats - expected_cats)
    c_fn = len(expected_cats - actual_cats)
    cpr = _prf1(c_tp, c_fp, c_fn)
    result["conflict_precision"] = cpr["precision"]
    result["conflict_recall"] = cpr["recall"]
    result["_conflict"] = {"tp": c_tp, "fp": c_fp, "fn": c_fn,
                           "actual": sorted(actual_cats), "expected": sorted(expected_cats)}

    # --- evidence attribution ---
    # Handles both Evidence V2 (FieldEvidence: supporting[].excerpt) and
    # legacy SourceEvidence (.source) so Phase 2A result semantics remain
    # comparable across the schema transition.
    ev = source_evidence or {}
    covered = precise = applicable = 0
    for path in PROVENANCE_PATHS:
        if is_empty(predicted_flat.get(path)):
            continue
        applicable += 1
        entry = ev.get(path)
        excerpt = _evidence_excerpt(entry)
        if not excerpt:
            continue
        covered += 1
        # precision: does the excerpt support the predicted value under the
        # production provenance matching rules?
        candidates = _candidates(predicted_flat.get(path))
        if all(_contains_value(excerpt, c) for c in candidates):
            precise += 1
    result["evidence_coverage"] = covered / applicable if applicable else None
    result["evidence_precision"] = precise / covered if covered else None
    result["_evidence"] = {"applicable": applicable, "covered": covered, "precise": precise}

    return result


def aggregate(results: list[dict[str, Any]]) -> dict[str, Any]:
    """
    Aggregate per-example scores into overall + per-category + macro metrics.
    Counts and denominators are always reported; rates are None on
    division-by-zero.
    """
    def _rate_from_counts(tp: int, fp: int, fn: int, kind: str) -> float | None:
        if kind == "precision":
            return tp / (tp + fp) if (tp + fp) else None
        if kind == "recall":
            return tp / (tp + fn) if (tp + fn) else None
        return None

    def _block(scored: list[dict[str, Any]]) -> dict[str, Any]:
        n = len(scored)
        succeeded = [r for r in scored if r.get("extraction_succeeded")]
        failed = n - len(succeeded)

        # field P/R micro over succeeded examples
        ftp = ffp = ffn = 0
        exact_num = norm_num = field_total = 0
        omission_num = omission_den = 0
        unsup_num = unsup_den = 0
        missing_tp = missing_fp = missing_fn = 0
        missing_exact = 0
        neg_correct = neg_total = 0
        conf_tp = conf_fp = conf_fn = 0
        ev_covered = ev_precise = ev_applicable = 0

        for r in succeeded:
            fc = r.get("field_counts") or {}
            ftp += fc.get("tp", 0); ffp += fc.get("fp", 0); ffn += fc.get("fn", 0)
            c = r.get("_counts") or {}
            field_total += c.get("fields_total", 0)
            exact_num += c.get("exact_hits", 0)
            norm_num += c.get("norm_hits", 0)
            omission_den += c.get("expected_nonempty", 0)
            omission_num += c.get("omissions", 0)
            unsup_den += c.get("predicted_nonempty", 0)
            unsup_num += c.get("unsupported", 0)
            md = r.get("missing_detection") or {}
            missing_tp += md.get("tp", 0); missing_fp += md.get("fp", 0); missing_fn += md.get("fn", 0)
            if md.get("exact_set_match"):
                missing_exact += 1
            ng = r.get("_negation")
            if ng:
                neg_correct += ng["correct"]; neg_total += ng["total"]
            cc = r.get("_conflict") or {}
            conf_tp += cc.get("tp", 0); conf_fp += cc.get("fp", 0); conf_fn += cc.get("fn", 0)
            ev = r.get("_evidence") or {}
            ev_covered += ev.get("covered", 0)
            ev_precise += ev.get("precise", 0)
            ev_applicable += ev.get("applicable", 0)

        return {
            "examples": n,
            "succeeded": len(succeeded),
            "failed": failed,
            "structured_output_valid_rate": len(succeeded) / n if n else None,
            "extraction_failure_rate": failed / n if n else None,
            "field_precision": _rate_from_counts(ftp, ffp, ffn, "precision"),
            "field_recall": _rate_from_counts(ftp, ffp, ffn, "recall"),
            "field_counts": {"tp": ftp, "fp": ffp, "fn": ffn},
            "exact_match_accuracy": exact_num / field_total if field_total else None,
            "normalized_match_accuracy": norm_num / field_total if field_total else None,
            "omission_rate": omission_num / omission_den if omission_den else None,
            "unsupported_extraction_rate": unsup_num / unsup_den if unsup_den else None,
            "missing_detection": {
                "precision": _rate_from_counts(missing_tp, missing_fp, missing_fn, "precision"),
                "recall": _rate_from_counts(missing_tp, missing_fp, missing_fn, "recall"),
                "exact_set_match_rate": missing_exact / len(succeeded) if succeeded else None,
                "counts": {"tp": missing_tp, "fp": missing_fp, "fn": missing_fn},
            },
            "negation_accuracy": neg_correct / neg_total if neg_total else None,
            "negation_counts": {"correct": neg_correct, "total": neg_total},
            "conflict_precision": _rate_from_counts(conf_tp, conf_fp, conf_fn, "precision"),
            "conflict_recall": _rate_from_counts(conf_tp, conf_fp, conf_fn, "recall"),
            "conflict_counts": {"tp": conf_tp, "fp": conf_fp, "fn": conf_fn},
            "evidence_precision": ev_precise / ev_covered if ev_covered else None,
            "evidence_coverage": ev_covered / ev_applicable if ev_applicable else None,
            "evidence_counts": {"applicable": ev_applicable, "covered": ev_covered, "precise": ev_precise},
        }

    overall = _block(results)
    by_category: dict[str, Any] = {}
    for cat in sorted({r["category"] for r in results}):
        by_category[cat] = _block([r for r in results if r["category"] == cat])

    # macro = unweighted mean of per-category rates (None-aware)
    def _macro(key: str, sub: str | None = None) -> float | None:
        vals = []
        for cat_block in by_category.values():
            node = cat_block.get(key)
            if sub and isinstance(node, dict):
                node = node.get(sub)
            if isinstance(node, (int, float)):
                vals.append(node)
        return sum(vals) / len(vals) if vals else None

    macro = {
        "field_precision": _macro("field_precision"),
        "field_recall": _macro("field_recall"),
        "exact_match_accuracy": _macro("exact_match_accuracy"),
        "normalized_match_accuracy": _macro("normalized_match_accuracy"),
        "omission_rate": _macro("omission_rate"),
        "unsupported_extraction_rate": _macro("unsupported_extraction_rate"),
        "missing_detection_precision": _macro("missing_detection", "precision"),
        "missing_detection_recall": _macro("missing_detection", "recall"),
        "negation_accuracy": _macro("negation_accuracy"),
        "conflict_precision": _macro("conflict_precision"),
        "conflict_recall": _macro("conflict_recall"),
        "evidence_precision": _macro("evidence_precision"),
        "evidence_coverage": _macro("evidence_coverage"),
        "extraction_failure_rate": _macro("extraction_failure_rate"),
    }

    return {"overall": overall, "per_category": by_category, "macro": macro}
