"""
ClinBridge Phase 2A evaluation runner.

Two modes:

  offline (default) — deterministic fixture provider, no network, no API
      key, no OpenRouter calls. Measures pipeline + evaluator correctness.
      Results are labelled offline_fixture_regression and must NEVER be
      reported as live model extraction accuracy.

  live — opt-in only. Requires RUN_OPENROUTER_EVAL=1 and a valid
      OPENROUTER_API_KEY. Uses the unmodified production extraction path
      (sanitization -> policy gate -> OpenRouter provider -> schema parse)
      with attempt/latency instrumentation. Synthetic dataset text only.

Usage (from backend/):
  python -m eval.runner --mode offline [--partition development|holdout]
  RUN_OPENROUTER_EVAL=1 python -m eval.runner --mode live
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.rules.validator import validate_referral  # noqa: E402
from app.schemas.referral import ExtractedReferral, ValidationResult  # noqa: E402
from app.services import extractor as extractor_module  # noqa: E402
from app.services.extractor import extract_clinical_fields_with_telemetry  # noqa: E402
from app.services.extraction_providers import (  # noqa: E402
    EXTRACTION_VERSION,
    PARSER_VERSION,
    PROVIDER_NAME,
    PROMPT_SHA256,
    OpenRouterExtractionProvider,
)
from app.services.handover import generate_handover  # noqa: E402
from app.services.privacy import sanitize_referral_text  # noqa: E402
from app.services.provenance import generate_evidence_v2  # noqa: E402
from app.services.sbar_anchor import build_sbar_evidence  # noqa: E402

from eval.dataset.dataset import (  # noqa: E402
    DATASET_VERSION,
    dataset_hash,
    load_examples,
    load_manifest,
)
from eval.metrics import aggregate, flatten_extracted, score_example  # noqa: E402
from eval.providers import (  # noqa: E402
    FIXTURES_DIR,
    FixtureExtractionProvider,
    InstrumentedOpenRouterProvider,
)

RESULTS_DIR = Path(__file__).resolve().parent / "results"
LIVE_ENV_FLAG = "RUN_OPENROUTER_EVAL"

_SAFE_ERROR_TYPES = {
    "ValueError", "ValidationError", "PrivacyBoundaryError", "OpenAIError",
    "APIError", "APIConnectionError", "APITimeoutError", "RateLimitError",
    "KeyError", "RuntimeError", "Exception",
}


def _git_info() -> dict[str, Any]:
    def _run(args: list[str]) -> str:
        try:
            return subprocess.run(
                ["git", *args], cwd=BACKEND_DIR.parent,
                capture_output=True, text=True, timeout=10,
            ).stdout.strip()
        except Exception:  # noqa: BLE001
            return ""

    commit = _run(["rev-parse", "HEAD"])
    dirty = bool(_run(["status", "--porcelain"]))
    return {"git_commit": commit or None, "working_tree_dirty": dirty or None}


def _fixture_path() -> Path:
    matches = sorted(FIXTURES_DIR.glob(f"{DATASET_VERSION}-fixtures*.json"))
    if not matches:
        raise FileNotFoundError(
            f"No fixture file for {DATASET_VERSION} in {FIXTURES_DIR}; "
            "run: python -m eval.dataset.build_dataset"
        )
    return matches[-1]


def _run_one_offline(example, provider) -> dict[str, Any]:
    start = time.perf_counter()
    extracted: ExtractedReferral | None = None
    telemetry = None
    error_type = None
    try:
        extracted, telemetry = extract_clinical_fields_with_telemetry(
            example.raw_text, provider=provider, extraction_method="eval_fixture"
        )
    except Exception as e:  # noqa: BLE001 - record, don't abort the run
        error_type = type(e).__name__
        telemetry = getattr(e, "telemetry", None)
    latency_ms = (time.perf_counter() - start) * 1000

    validation = None
    evidence = {}
    sbar_anchors = None
    if extracted is not None:
        validation = validate_referral(example.raw_text, extracted, existing_referrals=[])
        sanitization = sanitize_referral_text(example.raw_text)
        evidence = generate_evidence_v2(
            sanitization.sanitized_text,
            extracted,
            extraction_method="eval_fixture",
            provider=getattr(telemetry, "provider", None),
            model=getattr(telemetry, "model", None),
            extraction_version=getattr(telemetry, "extraction_version", None),
            raw_text_for_mask_check=example.raw_text,
        )
        sbar_anchors = _sbar_anchor_summary(extracted, evidence, "eval_fixture")

    return _score_record(example, extracted, validation, evidence,
                         error_type, latency_ms, retries=0, telemetry=telemetry,
                         sbar_anchors=sbar_anchors)


def _run_one_live(example):
    """Live mode: full production path with attempt instrumentation."""
    inner = OpenRouterExtractionProvider()
    instrumented = InstrumentedOpenRouterProvider(inner)

    original_get = extractor_module.get_extraction_provider
    extractor_module.get_extraction_provider = lambda: instrumented  # type: ignore[assignment]
    start = time.perf_counter()
    extracted: ExtractedReferral | None = None
    telemetry = None
    error_type = None
    try:
        # provider=None -> production policy gate + provider selection apply
        extracted, telemetry = extract_clinical_fields_with_telemetry(example.raw_text)
    except Exception as e:  # noqa: BLE001
        error_type = type(e).__name__
        telemetry = getattr(e, "telemetry", None)
    finally:
        extractor_module.get_extraction_provider = original_get  # type: ignore[assignment]
    latency_ms = (time.perf_counter() - start) * 1000

    validation = None
    evidence = {}
    sbar_anchors = None
    if extracted is not None:
        validation = validate_referral(example.raw_text, extracted, existing_referrals=[])
        sanitization = sanitize_referral_text(example.raw_text)
        evidence = generate_evidence_v2(
            sanitization.sanitized_text,
            extracted,
            extraction_method="provider_llm",
            provider=getattr(telemetry, "provider", None),
            model=getattr(telemetry, "model", None),
            extraction_version=getattr(telemetry, "extraction_version", None),
            raw_text_for_mask_check=example.raw_text,
        )
        sbar_anchors = _sbar_anchor_summary(extracted, evidence, "provider_llm")

    return _score_record(example, extracted, validation, evidence,
                         error_type, latency_ms, retries=instrumented.attempts,
                         telemetry=telemetry, sbar_anchors=sbar_anchors)


def _sbar_anchor_summary(extracted, evidence, extraction_method: str) -> dict[str, Any]:
    """Phase 2E: deterministic SBAR anchor states for the predicted extraction.
    Returns compact per-state counts — no excerpts, no clinical claims."""
    # The anchor set covers generated claim lines only; the validation
    # footer is not an SBAR claim, so an empty ValidationResult suffices.
    sbar_text = generate_handover(extracted, ValidationResult())
    anchors = build_sbar_evidence(
        extracted, evidence, sbar_text, extraction_method=extraction_method
    )
    by_state: dict[str, int] = {}
    documented_claims = 0
    for anchor in anchors.anchors:
        by_state[anchor.evidence_state] = by_state.get(anchor.evidence_state, 0) + 1
        if anchor.evidence_state != "not_documented":
            documented_claims += 1
    return {
        "total_claims": len(anchors.anchors),
        "documented_claims": documented_claims,
        "by_state": by_state,
        "sbar_sha256": anchors.sbar_sha256,
    }


def _score_record(example, extracted, validation, evidence,
                  error_type, latency_ms, retries, telemetry=None,
                  sbar_anchors=None) -> tuple[dict[str, Any], dict[str, Any]]:
    expected_flat = flatten_extracted(example.expected)
    if extracted is not None:
        predicted_flat = flatten_extracted(extracted)
        succeeded = True
    else:
        predicted_flat = None
        succeeded = False

    scored = score_example(
        raw_text=example.raw_text,
        category=example.category,
        expected_flat=expected_flat,
        expected_missing=example.expected_missing_fields,
        expected_conflict_categories=example.expected_conflict_categories,
        supporting_spans=example.supporting_spans,
        predicted_flat=predicted_flat,
        validation_missing=list(validation.missing_fields) if validation else None,
        validation_conflicts=list(validation.potential_conflicts) if validation else None,
        source_evidence=evidence,
        extraction_succeeded=succeeded,
    )

    record = {
        "id": example.id,
        "category": example.category,
        "partition": example.partition,
        "extraction_succeeded": succeeded,
        "error_type": error_type if error_type in _SAFE_ERROR_TYPES else "Exception",
        "error_category": getattr(telemetry, "error_category", None) or getattr(telemetry, "outcome", None),
        "latency_ms": round(latency_ms, 2),
        "provider_attempts": retries,
        "telemetry": telemetry.model_dump() if telemetry is not None else None,
        "sbar_evidence": sbar_anchors,
        "scores": {k: v for k, v in scored.items() if not k.startswith("_")},
    }
    if extracted is not None:
        record["extracted"] = extracted.model_dump()
        record["validation"] = {
            "missing_fields": list(validation.missing_fields),
            "potential_conflicts": list(validation.potential_conflicts),
            "quality_score": validation.quality_score,
            "band": validation.band,
        }
        record["evidence"] = {
            path: (ev.model_dump() if hasattr(ev, "model_dump")
                   else {"source": getattr(ev, "source", None)})
            for path, ev in evidence.items()
        }
    return record, scored


def run_evaluation(
    mode: str = "offline",
    partition: str | None = None,
    categories: list[str] | None = None,
    dataset_dir: Path | None = None,
    results_dir: Path | None = None,
) -> dict[str, Any]:
    if mode not in {"offline", "live"}:
        raise ValueError(f"Unknown mode: {mode}")

    manifest = load_manifest(dataset_dir)
    examples = load_examples(dataset_dir=dataset_dir, partition=partition,
                             categories=categories)
    if not examples:
        raise ValueError("No examples matched the requested partition/categories.")

    provider_name = "fixture"
    model_id = None
    if mode == "offline":
        provider = FixtureExtractionProvider(_fixture_path())
        provider_name = "fixture"
        model_id = None
    else:
        if os.environ.get(LIVE_ENV_FLAG) != "1":
            raise PermissionError(
                f"Live evaluation requires {LIVE_ENV_FLAG}=1. "
                "This mode consumes external provider credits and is opt-in only."
            )
        api_key = os.environ.get("OPENROUTER_API_KEY", "")
        if not api_key.strip():
            raise PermissionError("OPENROUTER_API_KEY is required for live evaluation.")
        provider_name = PROVIDER_NAME
        model_id = None  # resolved per-request at runtime; reported via telemetry

    run_id = f"{mode}-{DATASET_VERSION}-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{uuid.uuid4().hex[:8]}"
    results_dir = results_dir or RESULTS_DIR
    results_dir.mkdir(parents=True, exist_ok=True)

    per_example_public: list[dict[str, Any]] = []
    scored_for_aggregate: list[dict[str, Any]] = []
    latencies: list[float] = []

    for example in examples:
        if mode == "offline":
            rec, scored = _run_one_offline(example, provider)
        else:
            rec, scored = _run_one_live(example)
        latencies.append(rec["latency_ms"])
        per_example_public.append(rec)
        scored_for_aggregate.append(scored)

    aggregates = aggregate(scored_for_aggregate)

    # Phase 2E: aggregate SBAR anchor states across successful examples.
    sbar_by_state: dict[str, int] = {}
    sbar_documented = sbar_total = 0
    for rec in per_example_public:
        se = rec.get("sbar_evidence")
        if not se:
            continue
        sbar_total += se.get("total_claims", 0)
        sbar_documented += se.get("documented_claims", 0)
        for state, count in (se.get("by_state") or {}).items():
            sbar_by_state[state] = sbar_by_state.get(state, 0) + count
    sbar_summary = {
        "total_claims": sbar_total,
        "documented_claims": sbar_documented,
        "by_state": sbar_by_state,
        "note": "Deterministic anchor states for generated SBAR drafts; "
                "source-match states are heuristic attribution, not clinical verification.",
    }

    report = {
        "run_id": run_id,
        "dataset_version": DATASET_VERSION,
        "dataset_manifest_sha256": dataset_hash(manifest),
        "partition": partition or "all",
        "categories": categories or "all",
        "provider_mode": "offline_fixture_regression" if mode == "offline" else "live_provider",
        "provider_name": provider_name,
        "model_id": model_id,
        "prompt_sha256": PROMPT_SHA256,
        "extraction_version": EXTRACTION_VERSION,
        "parser_version": PARSER_VERSION,
        "code_version": _git_info(),
        "evaluation_timestamp": datetime.now(timezone.utc).isoformat(),
        "mode_note": (
            "OFFLINE FIXTURE/REGRESSION measurement — validates pipeline and "
            "evaluator correctness. NOT live model extraction accuracy."
            if mode == "offline" else
            "LIVE provider evaluation — opt-in, synthetic text only, "
            "sanitized boundary enforced."
        ),
        "totals": {
            "examples": len(examples),
            "succeeded": sum(1 for r in per_example_public if r["extraction_succeeded"]),
            "failed": sum(1 for r in per_example_public if not r["extraction_succeeded"]),
            "skipped": 0,
        },
        "latency_ms": {
            "mean": round(sum(latencies) / len(latencies), 2) if latencies else None,
            "max": round(max(latencies), 2) if latencies else None,
        },
        "metrics": aggregates,
        "sbar_evidence": sbar_summary,
        "per_example": per_example_public,
    }

    out_path = results_dir / f"{run_id}.json"
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n",
                        encoding="utf-8")
    return {"run_id": run_id, "report_path": str(out_path), "report": report}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ClinBridge extraction evaluation")
    parser.add_argument("--mode", choices=["offline", "live"], default="offline")
    parser.add_argument("--partition", choices=["development", "holdout"], default=None)
    parser.add_argument("--category", action="append", default=None)
    args = parser.parse_args(argv)

    try:
        outcome = run_evaluation(mode=args.mode, partition=args.partition,
                                 categories=args.category)
    except (PermissionError, FileNotFoundError, ValueError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2

    report = outcome["report"]
    overall = report["metrics"]["overall"]
    print(f"Run: {report['run_id']}")
    print(f"Mode: {report['provider_mode']}  Examples: {report['totals']['examples']}")
    print(f"Succeeded: {report['totals']['succeeded']}  Failed: {report['totals']['failed']}")
    for key in ("field_precision", "field_recall", "exact_match_accuracy",
                "normalized_match_accuracy", "unsupported_extraction_rate",
                "omission_rate", "negation_accuracy", "conflict_precision",
                "conflict_recall", "evidence_precision", "evidence_coverage",
                "extraction_failure_rate"):
        value = overall.get(key)
        print(f"  {key}: {value if value is None else round(value, 4)}")
    print(f"Report: {outcome['report_path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
