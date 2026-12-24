"""
Phase 2A evaluation framework tests.

Covers dataset loading/validation, partition reproducibility, fixture
provider behavior, metric calculations (incl. division-by-zero), result
serialization, offline-mode isolation (no external provider), and live-mode
gating. All tests run offline — no OpenRouter calls.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.schemas.referral import ExtractedReferral  # noqa: E402
from app.services.extractor import extract_clinical_fields  # noqa: E402
from app.services.privacy import sanitize_referral_text  # noqa: E402

from eval.dataset import dataset as ds  # noqa: E402
from eval.dataset.dataset import (  # noqa: E402
    CATEGORIES,
    DATASET_VERSION,
    DatasetError,
    expected_extraction_from_partial,
    load_examples,
    load_manifest,
    verify_manifest,
)
from eval.metrics import (  # noqa: E402
    FIELD_PATHS,
    aggregate,
    conflict_categories,
    flatten_extracted,
    is_empty,
    normalize_text,
    score_example,
)
from eval.providers import FIXTURES_DIR, FixtureExtractionProvider  # noqa: E402
from eval import runner as eval_runner  # noqa: E402


# ---------------------------------------------------------------------------
# Dataset loading & validation
# ---------------------------------------------------------------------------

class TestDataset:
    def test_manifest_loads_and_verifies(self):
        manifest = load_manifest()
        assert manifest["version"] == DATASET_VERSION
        assert manifest["total_examples"] == 112
        assert verify_manifest() == []

    def test_category_coverage(self):
        examples = load_examples()
        counts = {}
        for e in examples:
            counts[e.category] = counts.get(e.category, 0) + 1
        assert set(counts) == set(CATEGORIES)
        assert all(v >= 8 for v in counts.values())
        assert len(examples) == 112

    def test_unique_ids_and_texts(self):
        examples = load_examples()
        ids = [e.id for e in examples]
        texts = [e.raw_text for e in examples]
        assert len(ids) == len(set(ids))
        assert len(texts) == len(set(texts))

    def test_partition_distribution(self):
        examples = load_examples()
        dev = [e for e in examples if e.partition == "development"]
        hold = [e for e in examples if e.partition == "holdout"]
        assert len(dev) + len(hold) == 112
        # every category present in both partitions, >=2 holdout each
        dev_cats = {e.category for e in dev}
        hold_cats = {e.category for e in hold}
        assert dev_cats == set(CATEGORIES)
        assert hold_cats == set(CATEGORIES)
        for cat in CATEGORIES:
            n_hold = sum(1 for e in hold if e.category == cat)
            assert n_hold >= 2, f"{cat} has only {n_hold} holdout examples"

    def test_partition_reproducible(self):
        a = {e.id: e.partition for e in load_examples()}
        b = {e.id: e.partition for e in load_examples()}
        assert a == b

    def test_partition_filter(self):
        dev = load_examples(partition="development")
        assert all(e.partition == "development" for e in dev)
        hold = load_examples(partition="holdout")
        assert all(e.partition == "holdout" for e in hold)
        assert len(hold) >= 14 * 2

    def test_expected_validation_derived(self):
        # medication_allergy examples must produce a medication_allergy
        # conflict category from the deterministic validator.
        mal = [e for e in load_examples(categories=["medication_allergy"])]
        conflict_cats = {tuple(e.expected_conflict_categories) for e in mal}
        assert any("medication_allergy" in c for c in conflict_cats)

    def test_demographic_conflict_expected(self):
        dem = [e for e in load_examples(categories=["demographic_inconsistency"])]
        flagged = [e for e in dem if "demographic" in e.expected_conflict_categories]
        assert len(flagged) >= 4  # several examples have two explicit ages

    def test_expected_extraction_partial_merge(self):
        exp = expected_extraction_from_partial({"patient": {"patient_age": 50}})
        assert exp.patient.patient_age == 50
        assert exp.patient.patient_sex is None
        assert exp.background.medications == []
        # urgency_source auto-derived
        exp2 = expected_extraction_from_partial(
            {"situation": {"urgency_documented": "urgent"}}
        )
        assert exp2.situation.urgency_source == "document"

    def test_manifest_version_mismatch_detected(self, tmp_path):
        # copy dataset files, corrupt manifest version -> load_examples fails
        import shutil
        src_dir = ds.DATASET_DIR
        for f in src_dir.glob("*.jsonl"):
            shutil.copy(f, tmp_path / f.name)
        manifest = load_manifest()
        bad = dict(manifest)
        bad["version"] = "wrong-version"
        (tmp_path / "manifest.json").write_text(json.dumps(bad))
        with pytest.raises(DatasetError, match="version mismatch"):
            load_examples(dataset_dir=tmp_path)


# ---------------------------------------------------------------------------
# Fixture provider
# ---------------------------------------------------------------------------

class TestFixtureProvider:
    def _provider(self):
        return FixtureExtractionProvider(FIXTURES_DIR / f"{DATASET_VERSION}-fixtures.json")

    def test_ideal_fixture_parses_to_schema(self):
        provider = self._provider()
        examples = load_examples()
        # find an 'ideal' fixture by sanitized text
        target = None
        for e in examples:
            sanitized = sanitize_referral_text(e.raw_text).sanitized_text
            if provider.fixtures.get(sanitized, {}).get("kind") == "ideal":
                target = sanitized
                break
        assert target is not None
        result = provider.extract(target)
        assert isinstance(result, ExtractedReferral)

    def test_malformed_fixture_raises(self):
        provider = self._provider()
        bad = next(s for s, f in provider.fixtures.items()
                   if f["kind"] == "malformed_json")
        with pytest.raises(ValueError):
            provider.extract(bad)

    def test_schema_invalid_fixture_raises(self):
        provider = self._provider()
        bad = next(s for s, f in provider.fixtures.items()
                   if f["kind"] == "schema_invalid")
        with pytest.raises(ValueError):
            provider.extract(bad)

    def test_missing_fixture_raises(self):
        provider = self._provider()
        with pytest.raises(ValueError, match="No offline fixture"):
            provider.extract("this text has no fixture recorded")


# ---------------------------------------------------------------------------
# Metrics unit tests
# ---------------------------------------------------------------------------

def _flat(**overrides):
    base = {p: None for p in FIELD_PATHS}
    base.update(overrides)
    return base


def _score(pred_flat, exp_flat=None, **kw):
    exp_flat = exp_flat or _flat()
    args = dict(
        raw_text="test text",
        category="clear_referral",
        expected_flat=exp_flat,
        expected_missing=[],
        expected_conflict_categories=[],
        supporting_spans={},
        predicted_flat=pred_flat,
        validation_missing=[],
        validation_conflicts=[],
        source_evidence={},
        extraction_succeeded=True,
    )
    args.update(kw)
    return score_example(**args)


class TestMetrics:
    def test_normalize_text(self):
        assert normalize_text("  Hello,  WORLD. ") == "hello, world"
        assert normalize_text("BP 120/80;") == "bp 120/80"
        assert normalize_text(None) == ""

    def test_is_empty(self):
        assert is_empty(None) and is_empty([]) and is_empty("") and is_empty("  ")
        assert not is_empty(0) and not is_empty(["x"])

    def test_perfect_match(self):
        exp = _flat(**{"patient.patient_age": 50,
                       "background.medications": ["Amlodipine 5mg"]})
        pred = _flat(**{"patient.patient_age": 50,
                        "background.medications": ["Amlodipine 5mg"]})
        r = _score(pred, exp)
        assert r["field_precision"] == 1.0
        assert r["field_recall"] == 1.0
        assert r["exact_match_accuracy"] == 1.0
        assert r["normalized_match_accuracy"] == 1.0
        assert r["omission_rate"] == 0.0
        assert r["unsupported_extraction_rate"] == 0.0

    def test_omission_detected(self):
        exp = _flat(**{"patient.patient_age": 50})
        pred = _flat()  # everything null
        r = _score(pred, exp)
        assert r["field_recall"] == 0.0
        assert r["field_precision"] is None  # no positive predictions
        assert r["omission_rate"] == 1.0

    def test_wrong_value_is_fp_and_fn(self):
        exp = _flat(**{"patient.patient_age": 50})
        pred = _flat(**{"patient.patient_age": 51})
        r = _score(pred, exp)
        assert r["field_precision"] == 0.0
        assert r["field_recall"] == 0.0

    def test_unsupported_extraction(self):
        # predicted value not in expected AND not in raw text or spans
        exp = _flat()
        pred = _flat(**{"background.medications": ["InventedDrug 999mg"]})
        r = _score(pred, exp, raw_text="no medications mentioned here")
        assert r["unsupported_extraction_rate"] == 1.0

    def test_supported_but_unexpected_not_unsupported(self):
        # value differs from expected but literally appears in source text
        exp = _flat()
        pred = _flat(**{"background.history": "hypertension"})
        r = _score(pred, exp, raw_text="History: hypertension noted.")
        assert r["unsupported_extraction_rate"] == 0.0
        assert r["field_precision"] == 0.0  # still a false positive vs ground truth

    def test_normalized_match_case_whitespace(self):
        exp = _flat(**{"background.history": "Hypertension"})
        pred = _flat(**{"background.history": "hypertension "})
        r = _score(pred, exp)
        assert r["normalized_match_accuracy"] > r["exact_match_accuracy"] or \
            r["exact_match_accuracy"] == r["normalized_match_accuracy"]
        assert r["field_recall"] == 1.0  # normalized counts as correct for P/R

    def test_division_by_zero_safe(self):
        r = _score(_flat(), _flat())
        # no expected non-empty, no predicted non-empty
        assert r["omission_rate"] is None
        assert r["unsupported_extraction_rate"] is None
        assert r["field_precision"] is None or r["field_precision"] == 1.0

    def test_missing_detection_prf(self):
        r = _score(
            _flat(), _flat(),
            validation_missing=["patient_age", "history", "bogus_field"],
            expected_missing=["patient_age", "history"],
        )
        md = r["missing_detection"]
        assert md["tp"] == 2 and md["fp"] == 1 and md["fn"] == 0
        assert md["precision"] == pytest.approx(2 / 3)
        assert md["recall"] == 1.0
        assert md["exact_set_match"] is False

    def test_missing_detection_exact(self):
        r = _score(_flat(), _flat(),
                   validation_missing=["a"], expected_missing=["a"])
        assert r["missing_detection"]["exact_set_match"] is True

    def test_negation_accuracy(self):
        exp = _flat()  # all guard fields empty
        pred = _flat(**{"background.medications": ["Aspirin"]})  # violation
        r = _score(pred, exp, category="negated_statement")
        assert r["negation_accuracy"] is not None and r["negation_accuracy"] < 1.0
        # non-negation category -> None
        r2 = _score(pred, exp, category="clear_referral")
        assert r2["negation_accuracy"] is None

    def test_conflict_categories_mapping(self):
        cats = conflict_categories([
            "Potential medication-allergy conflict: x",
            "Potential demographic conflict: multiple ages",
            "SpO2 value '140' is outside expected 0-100% range",
        ])
        assert cats == ["demographic", "medication_allergy", "range_format"]

    def test_conflict_pr(self):
        r = _score(
            _flat(), _flat(),
            validation_conflicts=["Potential demographic conflict: ages 61, 67"],
            expected_conflict_categories=["demographic"],
        )
        assert r["conflict_precision"] == 1.0
        assert r["conflict_recall"] == 1.0

    def test_evidence_coverage_and_precision(self):
        class Ev:
            def __init__(self, source): self.source = source
        pred = _flat(**{"patient.patient_age": 50})
        # age '50' appears in the excerpt -> precise
        ev = {"patient.patient_age": Ev("Patient is a 50-year-old male.")}
        r = _score(pred, _flat(**{"patient.patient_age": 50}),
                   source_evidence=ev)
        assert r["evidence_coverage"] == 1.0
        assert r["evidence_precision"] == 1.0

    def test_evidence_missing_source_not_covered(self):
        class Ev:
            source = None
        pred = _flat(**{"patient.patient_age": 50})
        r = _score(pred, _flat(**{"patient.patient_age": 50}),
                   source_evidence={"patient.patient_age": Ev()})
        assert r["evidence_coverage"] == 0.0

    def test_failed_extraction_null_metrics(self):
        r = score_example(
            raw_text="x", category="clear_referral",
            expected_flat=_flat(), expected_missing=[],
            expected_conflict_categories=[], supporting_spans={},
            predicted_flat=None, validation_missing=None,
            validation_conflicts=None, source_evidence=None,
            extraction_succeeded=False,
        )
        assert r["extraction_succeeded"] is False
        assert r["structured_output_valid"] is False
        assert r["field_precision"] is None

    def test_aggregate_overall_and_macro(self):
        good = _score(
            _flat(**{"patient.patient_age": 50}),
            _flat(**{"patient.patient_age": 50}),
        )
        bad = _score(
            _flat(**{"patient.patient_age": 51}),
            _flat(**{"patient.patient_age": 50}),
        )
        failed = score_example(
            raw_text="x", category="missing_information",
            expected_flat=_flat(), expected_missing=[],
            expected_conflict_categories=[], supporting_spans={},
            predicted_flat=None, validation_missing=None,
            validation_conflicts=None, source_evidence=None,
            extraction_succeeded=False,
        )
        for r in (good, bad, failed):
            r["category"] = "clear_referral" if r is not failed else "missing_information"
        agg = aggregate([good, bad, failed])
        assert agg["overall"]["examples"] == 3
        assert agg["overall"]["succeeded"] == 2
        assert agg["overall"]["failed"] == 1
        assert agg["overall"]["extraction_failure_rate"] == pytest.approx(1 / 3)
        assert "clear_referral" in agg["per_category"]
        assert "missing_information" in agg["per_category"]
        assert agg["macro"]["field_recall"] is not None


# ---------------------------------------------------------------------------
# Runner integration (offline mode, small subset via tmp results dir)
# ---------------------------------------------------------------------------

class TestRunner:
    def test_offline_run_produces_report(self, tmp_path):
        outcome = eval_runner.run_evaluation(
            mode="offline", partition="holdout", results_dir=tmp_path)
        report = outcome["report"]
        assert report["provider_mode"] == "offline_fixture_regression"
        assert report["dataset_version"] == DATASET_VERSION
        expected_n = len(load_examples(partition="holdout"))
        assert report["totals"]["examples"] == expected_n
        assert report["totals"]["succeeded"] + report["totals"]["failed"] == expected_n
        assert "prompt_sha256" in report
        assert report["code_version"]["git_commit"]
        out = Path(outcome["report_path"])
        assert out.exists()
        loaded = json.loads(out.read_text())
        assert loaded["run_id"] == report["run_id"]
        # per-example entries exist
        assert len(loaded["per_example"]) == expected_n

    def test_offline_results_reproducible_metrics(self, tmp_path):
        r1 = eval_runner.run_evaluation(mode="offline", partition="holdout",
                                        results_dir=tmp_path)
        r2 = eval_runner.run_evaluation(mode="offline", partition="holdout",
                                        results_dir=tmp_path)
        m1 = r1["report"]["metrics"]["overall"]
        m2 = r2["report"]["metrics"]["overall"]
        for key in ("field_precision", "field_recall", "exact_match_accuracy",
                    "unsupported_extraction_rate", "evidence_coverage"):
            assert m1[key] == m2[key]
        # unique run ids -> no overwrite
        assert r1["report"]["run_id"] != r2["report"]["run_id"]

    def test_live_mode_disabled_without_opt_in(self, tmp_path, monkeypatch):
        monkeypatch.delenv("RUN_OPENROUTER_EVAL", raising=False)
        monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
        with pytest.raises(PermissionError, match="RUN_OPENROUTER_EVAL"):
            eval_runner.run_evaluation(mode="live", results_dir=tmp_path)

    def test_live_mode_requires_api_key(self, tmp_path, monkeypatch):
        monkeypatch.setenv("RUN_OPENROUTER_EVAL", "1")
        monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
        with pytest.raises(PermissionError, match="OPENROUTER_API_KEY"):
            eval_runner.run_evaluation(mode="live", results_dir=tmp_path)

    def test_offline_mode_needs_no_env(self, tmp_path, monkeypatch):
        monkeypatch.delenv("RUN_OPENROUTER_EVAL", raising=False)
        monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
        # must succeed with no provider credentials at all
        outcome = eval_runner.run_evaluation(mode="offline",
                                             categories=["clear_referral"],
                                             results_dir=tmp_path)
        assert outcome["report"]["totals"]["examples"] == 8


# ---------------------------------------------------------------------------
# Privacy boundary checks (Phase 2A §9)
# ---------------------------------------------------------------------------

class TestPrivacyBoundary:
    def test_sanitizer_masks_synthetic_identifiers(self):
        text = ("Patient Name: Test Patient, MRN: 1234567, "
                "Phone: +91 98765 43210, Email: test@example.com. "
                "BP 120/80, on Metformin 500mg.")
        result = sanitize_referral_text(text)
        assert "[MRN]" in result.sanitized_text
        assert "[PHONE]" in result.sanitized_text
        assert "[EMAIL]" in result.sanitized_text
        assert "[PATIENT_NAME]" in result.sanitized_text
        # clinical content preserved
        assert "Metformin 500mg" in result.sanitized_text
        assert "120/80" in result.sanitized_text

    def test_fixture_provider_receives_only_sanitized_text(self):
        # extract_clinical_fields always sanitizes before provider.extract —
        # verify a provider sees masked text, not raw.
        seen = {}

        class SpyProvider:
            def extract(self, sanitized_text):
                seen["text"] = sanitized_text
                return ExtractedReferral()

        raw = "Patient Name: Test Patient,\nReferred for headache review."
        extract_clinical_fields(raw, provider=SpyProvider())
        assert "Test Patient" not in seen["text"]
        assert "[PATIENT_NAME]" in seen["text"]

    def test_no_real_patient_data_in_dataset(self):
        # every dataset text must be fictional: no realistic phone numbers,
        # emails or MRN-looking identifiers survive into expected fields.
        examples = load_examples()
        for e in examples:
            exp_dump = e.expected.model_dump()
            blob = json.dumps(exp_dump)
            assert "@" not in blob  # no emails in expected output
            # no long digit runs that could be phone/MRN
            import re
            assert not re.search(r"\b\d{10,}\b", blob)
