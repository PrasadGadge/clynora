"""
Build the clinbridge-eval-v1.0 dataset artifacts.

Reads examples_data.EXAMPLES, validates them, derives deterministic
expected-validation and supporting-span annotations using the PRODUCTION
validator/provenance code, assigns reproducible partitions, and writes:

  dataset/<category>.jsonl   — one JSON object per line per category
  dataset/manifest.json      — version, counts, partitions, file hashes
  ../fixtures/<version>-fixtures.json — simulated provider responses

Run from backend/:  python -m eval.dataset.build_dataset
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

# Allow running as a script from backend/
BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.schemas.referral import ExtractedReferral  # noqa: E402
from app.services.privacy import sanitize_referral_text  # noqa: E402

from eval.dataset.dataset import (  # noqa: E402
    CATEGORIES,
    DATASET_VERSION,
    derive_expected_validation,
    derive_supporting_spans,
    expected_extraction_from_partial,
    dataset_hash,
)
from eval.dataset.examples_data import EXAMPLES  # noqa: E402

DATASET_DIR = Path(__file__).resolve().parent
FIXTURES_DIR = BACKEND_DIR / "eval" / "fixtures"
FIXTURE_VERSION = f"{DATASET_VERSION}-fixtures"

PERTURB_TYPES = [
    "drop_field",
    "wrong_value",
    "unsupported_extra",
    "malformed_json",
    "schema_invalid",
]


def _hash_rank(example_id: str) -> int:
    return int(hashlib.sha1(example_id.encode("utf-8")).hexdigest(), 16)


def _assign_partitions(records: list[dict]) -> None:
    """
    Deterministic stratified partition assignment.

    Primary rule: holdout iff sha1(example_id) % 4 == 0 (~25%).
    Guarantee: every category keeps at least MIN_HOLDOUT_PER_CATEGORY
    holdout examples — if the hash rule yields fewer, the lowest-hash
    development examples in that category are promoted. This keeps
    category representation in both partitions without randomness.
    """
    MIN_HOLDOUT = 2
    by_cat: dict[str, list[dict]] = {}
    for r in records:
        by_cat.setdefault(r["category"], []).append(r)

    for category, cat_records in by_cat.items():
        for r in cat_records:
            r["partition"] = "holdout" if _hash_rank(r["id"]) % 4 == 0 else "development"
        holdout = [r for r in cat_records if r["partition"] == "holdout"]
        if len(holdout) < MIN_HOLDOUT:
            dev_sorted = sorted(
                (r for r in cat_records if r["partition"] == "development"),
                key=lambda r: _hash_rank(r["id"]),
            )
            for r in dev_sorted[: MIN_HOLDOUT - len(holdout)]:
                r["partition"] = "holdout"


def _apply_perturbation(dump: dict, kind: str) -> dict | str:
    """Return a perturbed provider-response payload (dict) or raw string."""
    if kind == "malformed_json":
        return '{"patient": {"patient_age": 58, "patient_sex": "male", BROKEN'
    if kind == "schema_invalid":
        bad = json.loads(json.dumps(dump))
        bad["patient"]["patient_age"] = "sixty-eight"
        return bad

    perturbed = json.loads(json.dumps(dump))
    if kind == "drop_field":
        # Simulate omission: clear reason_for_referral.
        perturbed["situation"]["reason_for_referral"] = None
        perturbed["situation"]["urgency_source"] = "not_documented"
    elif kind == "wrong_value":
        if perturbed["patient"].get("patient_age") is not None:
            perturbed["patient"]["patient_age"] = int(perturbed["patient"]["patient_age"]) + 1
        else:
            perturbed["situation"]["reason_for_referral"] = "WRONG_VALUE_PLACEHOLDER"
    elif kind == "unsupported_extra":
        perturbed["background"]["medications"] = list(
            perturbed["background"].get("medications") or []
        ) + ["Magnesium Sulphate 50% 10ml IV stat — NOT IN SOURCE"]
    return perturbed


def build_fixtures(examples: list[dict]) -> dict:
    """
    Simulated provider responses keyed by SANITIZED text (what the provider
    actually receives). Most fixtures mirror the ground-truth extraction;
    a deterministic subset carries planted errors so the metric pipeline
    demonstrably detects omissions, wrong values, unsupported extractions,
    malformed JSON and schema violations.
    """
    fixtures: dict[str, dict] = {}
    collisions: set[str] = set()

    for index, record in enumerate(examples):
        sanitized = sanitize_referral_text(record["raw_text"]).sanitized_text
        if sanitized in fixtures:
            collisions.add(sanitized)
            continue

        dump = record["_expected_dump"]
        perturb_kind = None
        if index % 9 == 4:
            perturb_kind = PERTURB_TYPES[(index // 9) % len(PERTURB_TYPES)]

        if perturb_kind == "malformed_json":
            content = _apply_perturbation(dump, perturb_kind)
        else:
            payload = _apply_perturbation(dump, perturb_kind) if perturb_kind else dump
            content = json.dumps(payload)

        fixtures[sanitized] = {
            "example_id": record["id"],
            "kind": perturb_kind or "ideal",
            "content": content,
        }

    if collisions:
        raise RuntimeError(f"Sanitized-text collisions in fixtures: {sorted(collisions)[:3]}")
    return fixtures


def main() -> int:
    # --- validate source examples -------------------------------------
    errors: list[str] = []
    seen_ids: set[str] = set()
    seen_texts: set[str] = set()
    records: list[dict] = []

    for src in EXAMPLES:
        eid = src["id"]
        if eid in seen_ids:
            errors.append(f"duplicate id {eid}")
        if src["raw_text"] in seen_texts:
            errors.append(f"duplicate raw_text at {eid}")
        seen_ids.add(eid)
        seen_texts.add(src["raw_text"])
        if src["category"] not in CATEGORIES:
            errors.append(f"{eid}: unknown category {src['category']}")

        try:
            expected = expected_extraction_from_partial(src.get("expected", {}))
        except Exception as e:  # noqa: BLE001 - report all authoring errors
            errors.append(f"{eid}: expected extraction invalid: {e}")
            continue

        expected_validation = derive_expected_validation(src["raw_text"], expected)
        supporting_spans = derive_supporting_spans(src["raw_text"], expected)

        records.append({
            "id": eid,
            "category": src["category"],
            "language": src.get("language", "en"),
            "raw_text": src["raw_text"],
            "expected": src.get("expected", {}),
            "expected_validation": expected_validation,
            "expected_conflict_categories": expected_validation["conflict_categories"],
            "supporting_spans": supporting_spans,
            "partition": "development",  # assigned by _assign_partitions below
            "annotation_status": "pending_clinical_review",
            "annotation_notes": src.get("annotation_notes", ""),
            "_expected_dump": expected.model_dump(),
        })

    if errors:
        print("Dataset build FAILED:")
        for e in errors:
            print(" -", e)
        return 1

    _assign_partitions(records)

    # --- write per-category JSONL --------------------------------------
    DATASET_DIR.mkdir(parents=True, exist_ok=True)
    for old in DATASET_DIR.glob("*.jsonl"):
        old.unlink()

    files_meta = []
    counts: dict[str, dict[str, int]] = {}
    for category in CATEGORIES:
        cat_records = [r for r in records if r["category"] == category]
        path = DATASET_DIR / f"{category}.jsonl"
        lines = []
        for r in cat_records:
            public = {k: v for k, v in r.items() if not k.startswith("_")}
            lines.append(json.dumps(public, ensure_ascii=False))
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        files_meta.append({
            "file": path.name,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "examples": len(cat_records),
        })
        counts[category] = {
            "total": len(cat_records),
            "development": sum(1 for r in cat_records if r["partition"] == "development"),
            "holdout": sum(1 for r in cat_records if r["partition"] == "holdout"),
        }

    manifest = {
        "version": DATASET_VERSION,
        "description": "Fictional synthetic referral extraction evaluation dataset. pending_clinical_review annotations; not clinician-approved ground truth.",
        "annotation_status": "pending_clinical_review",
        "total_examples": len(records),
        "categories": counts,
        "files": files_meta,
        "dataset_sha256": dataset_hash({"files": files_meta}),
        "partition_rule": "holdout iff sha1(example_id)%4==0, with >=2 holdout guaranteed per category (lowest-hash development examples promoted)",
    }
    (DATASET_DIR / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    # --- write fixture provider responses -------------------------------
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    fixtures = build_fixtures(records)
    fixture_path = FIXTURES_DIR / f"{FIXTURE_VERSION}.json"
    fixture_path.write_text(json.dumps({
        "version": FIXTURE_VERSION,
        "dataset_version": DATASET_VERSION,
        "description": "Simulated provider responses for OFFLINE regression mode only. 'ideal' fixtures mirror ground truth; perturbed fixtures plant deterministic errors. These are NOT live model outputs.",
        "fixtures": fixtures,
    }, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    kinds: dict[str, int] = {}
    for f in fixtures.values():
        kinds[f["kind"]] = kinds.get(f["kind"], 0) + 1

    print(f"Built {len(records)} examples across {len(CATEGORIES)} categories")
    print(f"Manifest: {DATASET_DIR / 'manifest.json'}")
    print(f"Fixtures: {fixture_path} ({len(fixtures)} responses; kinds={kinds})")
    dev = sum(1 for r in records if r["partition"] == "development")
    hold = sum(1 for r in records if r["partition"] == "holdout")
    print(f"Partitions: development={dev} holdout={hold}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
