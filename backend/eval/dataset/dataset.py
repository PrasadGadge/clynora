"""
Dataset loader/validator for the ClinBridge evaluation framework.

Loads the versioned JSONL dataset + manifest produced by build_dataset.py,
validates structure, and exposes examples for the evaluation runner.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.rules.validator import validate_referral
from app.schemas.referral import ExtractedReferral
from app.services.provenance import generate_source_evidence

DATASET_DIR = Path(__file__).resolve().parent
MANIFEST_NAME = "manifest.json"
DATASET_VERSION = "clinbridge-eval-v1.0"

CATEGORIES = [
    "clear_referral",
    "clinical_shorthand",
    "missing_information",
    "explicit_negative",
    "negated_statement",
    "ambiguous_mention",
    "contradictory_mentions",
    "medication_allergy",
    "multiple_medications",
    "dosage_unit_variation",
    "demographic_inconsistency",
    "malformed_text",
    "unsupported_statements",
    "multi_section",
]

PARTITIONS = {"development", "holdout"}


class DatasetError(ValueError):
    """Raised when the dataset fails structural validation."""


@dataclass
class EvalExample:
    id: str
    category: str
    language: str
    raw_text: str
    expected: ExtractedReferral
    expected_validation: dict[str, Any]
    supporting_spans: dict[str, list[str]]
    partition: str
    annotation_status: str
    annotation_notes: str
    expected_conflict_categories: list[str] = field(default_factory=list)

    @property
    def expected_missing_fields(self) -> list[str]:
        return list(self.expected_validation.get("missing_fields", []))


def _deep_merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def expected_extraction_from_partial(partial: dict[str, Any]) -> ExtractedReferral:
    """Merge a partial expected dict over an empty ExtractedReferral."""
    base = ExtractedReferral().model_dump()
    merged = _deep_merge(base, partial or {})
    # urgency_source consistency: "document" iff urgency_documented is set,
    # unless the author explicitly specified urgency_source in the partial.
    partial_situation = (partial or {}).get("situation", {})
    if "urgency_source" not in partial_situation:
        merged["situation"]["urgency_source"] = (
            "document" if merged["situation"].get("urgency_documented") else "not_documented"
        )
    return ExtractedReferral.model_validate(merged)


def load_manifest(dataset_dir: Path | None = None) -> dict[str, Any]:
    dataset_dir = dataset_dir or DATASET_DIR
    manifest_path = dataset_dir / MANIFEST_NAME
    if not manifest_path.exists():
        raise DatasetError(f"Dataset manifest not found: {manifest_path}. Run build_dataset.py first.")
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_manifest(dataset_dir: Path | None = None) -> list[str]:
    """Return a list of integrity problems (empty = manifest verified)."""
    dataset_dir = dataset_dir or DATASET_DIR
    problems: list[str] = []
    try:
        manifest = load_manifest(dataset_dir)
    except DatasetError as e:
        return [str(e)]
    for entry in manifest.get("files", []):
        path = dataset_dir / entry["file"]
        if not path.exists():
            problems.append(f"missing file: {entry['file']}")
        elif _sha256_file(path) != entry["sha256"]:
            problems.append(f"hash mismatch: {entry['file']}")
    return problems


def load_examples(
    dataset_dir: Path | None = None,
    partition: str | None = None,
    categories: list[str] | None = None,
) -> list[EvalExample]:
    """Load and validate all dataset examples."""
    dataset_dir = dataset_dir or DATASET_DIR
    manifest = load_manifest(dataset_dir)
    problems = verify_manifest(dataset_dir)
    if problems:
        raise DatasetError("Dataset integrity check failed: " + "; ".join(problems))

    if manifest.get("version") != DATASET_VERSION:
        raise DatasetError(
            f"Dataset version mismatch: manifest={manifest.get('version')} expected={DATASET_VERSION}"
        )

    examples: list[EvalExample] = []
    seen_ids: set[str] = set()
    seen_texts: set[str] = set()

    for file_entry in manifest.get("files", []):
        path = dataset_dir / file_entry["file"]
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as e:
                raise DatasetError(f"{path.name}:{lineno}: invalid JSON: {e}")

            _validate_record(record, path.name, lineno)
            if record["id"] in seen_ids:
                raise DatasetError(f"duplicate example id: {record['id']}")
            if record["raw_text"] in seen_texts:
                raise DatasetError(f"duplicate raw_text at id {record['id']}")
            seen_ids.add(record["id"])
            seen_texts.add(record["raw_text"])

            if partition and record["partition"] != partition:
                continue
            if categories and record["category"] not in categories:
                continue

            examples.append(_record_to_example(record))

    return examples


def _validate_record(record: dict[str, Any], filename: str, lineno: int) -> None:
    required = {"id", "category", "language", "raw_text", "expected",
                "expected_validation", "supporting_spans", "partition",
                "annotation_status", "annotation_notes"}
    missing = required - set(record.keys())
    if missing:
        raise DatasetError(f"{filename}:{lineno}: missing keys {sorted(missing)}")
    if record["category"] not in CATEGORIES:
        raise DatasetError(f"{filename}:{lineno}: unknown category {record['category']}")
    if record["partition"] not in PARTITIONS:
        raise DatasetError(f"{filename}:{lineno}: unknown partition {record['partition']}")
    if not isinstance(record["raw_text"], str) or not record["raw_text"].strip():
        raise DatasetError(f"{filename}:{lineno}: empty raw_text")


def _record_to_example(record: dict[str, Any]) -> EvalExample:
    expected = expected_extraction_from_partial(record["expected"])
    return EvalExample(
        id=record["id"],
        category=record["category"],
        language=record["language"],
        raw_text=record["raw_text"],
        expected=expected,
        expected_validation=record["expected_validation"],
        supporting_spans=record.get("supporting_spans", {}),
        partition=record["partition"],
        annotation_status=record["annotation_status"],
        annotation_notes=record.get("annotation_notes", ""),
        expected_conflict_categories=record.get("expected_conflict_categories", []),
    )


def derive_expected_validation(raw_text: str, expected: ExtractedReferral) -> dict[str, Any]:
    """
    Deterministic expected validation: run the production validator on the
    ground-truth extraction. This defines what correct pipeline behavior
    should produce; it does not assert clinical correctness.
    """
    result = validate_referral(raw_text, expected, existing_referrals=[])
    return {
        "missing_fields": list(result.missing_fields),
        "conflict_categories": _conflict_categories(result.potential_conflicts),
        "conflict_strings": list(result.potential_conflicts),
        "quality_score": result.quality_score,
        "band": result.band,
    }


def _conflict_categories(conflict_strings: list[str]) -> list[str]:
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


def derive_supporting_spans(raw_text: str, expected: ExtractedReferral) -> dict[str, list[str]]:
    """
    For each populated leaf field, find the source spans that the production
    provenance matcher associates with the value. Spans are verbatim quotes
    from the raw text — never fabricated.
    """
    evidence = generate_source_evidence(raw_text, expected)
    spans: dict[str, list[str]] = {}
    for field_name, ev in evidence.items():
        if ev.source:
            spans[field_name] = [ev.source]
    return spans


def dataset_hash(manifest: dict[str, Any]) -> str:
    """Stable hash over the ordered file hashes in the manifest."""
    payload = "".join(f["file"] + ":" + f["sha256"] for f in manifest.get("files", []))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
