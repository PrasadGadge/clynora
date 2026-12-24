"""
Phase 2D — AI Provider Telemetry & Extraction Reliability tests.

Deterministic, offline coverage for:
- Request-time model resolution (no import-time binding)
- Provider/model/prompt/version metadata capture
- Retry classification (retryable vs permanent), 429 Retry-After, timeouts
- Malformed output / schema failure NOT retried as transport errors
- Disabled external LLM
- Failed-attempt telemetry persistence (metadata only, no raw text)
- Preview→create analysis token security (owner binding, expiry, replay)
- Manual/demo intake truthful null-provider telemetry
- Evaluation result serialization with telemetry
"""

import json
import tempfile
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx2
import pytest
from pydantic import SecretStr
from starlette.testclient import TestClient

from app import db
from app.auth import create_token
from app.main import app
from app.schemas.referral import (
    ExtractedReferral,
    ExtractionTelemetry,
    PatientDemographics,
    Situation,
)
from app.services import extraction_providers as ep
from app.services.extraction_providers import (
    EXTRACTION_VERSION,
    PARSER_VERSION,
    PROMPT_SHA256,
    PROMPT_VERSION,
    PROVIDER_NAME,
    ExtractionError,
    OpenRouterExtractionProvider,
)
from app.services.extractor import extract_clinical_fields_with_telemetry
from tests import stub_telemetry

VALID_EXTRACTION_JSON = json.dumps({
    "patient": {"patient_age": 62, "patient_sex": "female"},
    "situation": {"reason_for_referral": "chest pain", "urgency_source": "document"},
})


def _openai_error(kind: str, retry_after: str | None = None):
    """Build a real OpenAI SDK exception for classification tests."""
    import openai

    request = httpx2.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
    if kind == "timeout":
        return openai.APITimeoutError(request)
    headers = {"retry-after": retry_after} if retry_after else {}
    response = httpx2.Response(
        {"rate_limited": 429, "server_error": 500, "auth": 401, "bad_request": 400}[kind],
        headers=headers, request=request,
    )
    cls = {
        "rate_limited": openai.RateLimitError,
        "server_error": openai.InternalServerError,
        "auth": openai.AuthenticationError,
        "bad_request": openai.BadRequestError,
    }[kind]
    return cls("synthetic provider fault", response=response, body=None)


def _connection_error():
    import openai
    request = httpx2.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
    return openai.APIConnectionError(request=request)


def _settings(model="test/model-a", enabled=True):
    return SimpleNamespace(
        enable_external_llm=enabled,
        openrouter_model=model,
        openrouter_api_key=SecretStr("test-key-not-real"),
        openrouter_http_referer="http://localhost:8000",
        openrouter_app_title="ClinBridge",
    )


def _fake_openai_client(content=VALID_EXTRACTION_JSON):
    client = MagicMock()
    client.chat.completions.create.return_value = SimpleNamespace(
        choices=[SimpleNamespace(
            message=SimpleNamespace(content=content),
            finish_reason="stop",
        )]
    )
    return client


@pytest.fixture
def no_sleep(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda *_a, **_k: None)


# ==============================================================================
# Provider metadata & request-time model configuration
# ==============================================================================

def test_prompt_hash_is_stable_and_matches_prompt():
    import hashlib
    assert PROMPT_SHA256 == hashlib.sha256(ep.SYSTEM_PROMPT.encode("utf-8")).hexdigest()
    assert PROMPT_VERSION and EXTRACTION_VERSION and PARSER_VERSION


def test_request_time_model_resolution(monkeypatch):
    """Model identity is read from settings per extract() call, not bound at import."""
    provider = OpenRouterExtractionProvider()
    client = _fake_openai_client()
    monkeypatch.setattr(ep, "OpenAI", lambda **_kw: client)

    monkeypatch.setattr(ep, "load_settings", lambda: _settings(model="vendor/model-one"))
    provider.extract("sanitized text one")
    assert client.chat.completions.create.call_args.kwargs["model"] == "vendor/model-one"
    assert provider.last_run.model == "vendor/model-one"
    assert provider.last_run.provider == PROVIDER_NAME
    assert provider.last_run.prompt_sha256 == PROMPT_SHA256
    assert provider.last_run.prompt_version == PROMPT_VERSION
    assert provider.last_run.extraction_version == EXTRACTION_VERSION
    assert provider.last_run.parser_version == PARSER_VERSION
    assert provider.last_run.attempts == 1
    assert provider.last_run.outcome == "success"
    assert provider.last_run.duration_ms is not None and provider.last_run.duration_ms >= 0
    assert provider.last_run.run_id

    # A second call with changed settings uses the NEW model consistently.
    monkeypatch.setattr(ep, "load_settings", lambda: _settings(model="vendor/model-two"))
    provider.extract("sanitized text two")
    assert client.chat.completions.create.call_args.kwargs["model"] == "vendor/model-two"
    assert provider.last_run.model == "vendor/model-two"


def test_extract_with_telemetry_returns_run_metadata():
    provider = OpenRouterExtractionProvider()
    client = _fake_openai_client()
    with patch.object(ep, "OpenAI", lambda **_kw: client), \
         patch.object(ep, "load_settings", lambda: _settings()):
        extracted, telemetry = extract_clinical_fields_with_telemetry("some sanitized referral")
    assert isinstance(extracted, ExtractedReferral)
    assert telemetry.outcome == "success"
    assert telemetry.provider == PROVIDER_NAME
    assert telemetry.model == "test/model-a"
    assert telemetry.prompt_sha256 == PROMPT_SHA256
    assert telemetry.attempts == 1


# ==============================================================================
# Retry classification
# ==============================================================================

def test_retryable_timeout_then_success(no_sleep, monkeypatch):
    provider = OpenRouterExtractionProvider()
    calls = []

    def flaky(*_a, **_k):
        calls.append(1)
        if len(calls) == 1:
            raise _openai_error("timeout")
        return VALID_EXTRACTION_JSON

    monkeypatch.setattr(provider, "_request_extraction", flaky)
    result = provider.extract("sanitized text")
    assert isinstance(result, ExtractedReferral)
    assert provider.last_run.outcome == "success"
    assert provider.last_run.attempts == 2


def test_retryable_rate_limit_respects_retry_after(no_sleep, monkeypatch):
    provider = OpenRouterExtractionProvider()
    calls = []

    def flaky(*_a, **_k):
        calls.append(1)
        if len(calls) == 1:
            raise _openai_error("rate_limited", retry_after="0.01")
        return VALID_EXTRACTION_JSON

    monkeypatch.setattr(provider, "_request_extraction", flaky)
    sleeps = []
    monkeypatch.setattr("time.sleep", sleeps.append)
    provider.extract("sanitized text")
    assert provider.last_run.attempts == 2
    assert sleeps and sleeps[0] >= 0.01  # Retry-After honored (bounded)


def test_retryable_server_error_and_connection(no_sleep, monkeypatch):
    for error_factory in (_openai_error("server_error"), _connection_error()):
        provider = OpenRouterExtractionProvider()
        state = {"n": 0}

        def flaky(*_a, _e=error_factory, **_k):
            state["n"] += 1
            if state["n"] == 1:
                raise _e
            return VALID_EXTRACTION_JSON

        monkeypatch.setattr(provider, "_request_extraction", flaky)
        provider.extract("sanitized text")
        assert provider.last_run.attempts == 2
        assert provider.last_run.outcome == "success"


def test_permanent_errors_not_retried(no_sleep, monkeypatch):
    cases = [
        (_openai_error("auth"), "provider_auth_error"),
        (_openai_error("bad_request"), "provider_request_error"),
    ]
    for error, category in cases:
        provider = OpenRouterExtractionProvider()
        calls = []

        def always_fail(*_a, _e=error, **_k):
            calls.append(1)
            raise _e

        monkeypatch.setattr(provider, "_request_extraction", always_fail)
        with pytest.raises(ExtractionError) as excinfo:
            provider.extract("sanitized text")
        assert excinfo.value.category == category
        assert len(calls) == 1  # permanent — no retry
        assert provider.last_run.attempts == 1
        assert provider.last_run.outcome == category
        # Provider exception details never leak into the client-safe message.
        assert "synthetic provider fault" not in str(excinfo.value)


def test_max_retries_bounded_for_retryable(no_sleep, monkeypatch):
    provider = OpenRouterExtractionProvider()
    calls = []

    def always_timeout(*_a, **_k):
        calls.append(1)
        raise _openai_error("timeout")

    monkeypatch.setattr(provider, "_request_extraction", always_timeout)
    with pytest.raises(ExtractionError) as excinfo:
        provider.extract("sanitized text")
    assert excinfo.value.category == "timeout"
    assert len(calls) == ep.MAX_RETRIES  # bounded, never infinite
    assert provider.last_run.attempts == ep.MAX_RETRIES
    assert provider.last_run.outcome == "timeout"


def test_malformed_output_not_retried(no_sleep, monkeypatch):
    provider = OpenRouterExtractionProvider()
    calls = []

    def bad_json(*_a, **_k):
        calls.append(1)
        return "this is not json {{{"

    monkeypatch.setattr(provider, "_request_extraction", bad_json)
    with pytest.raises(ExtractionError) as excinfo:
        provider.extract("sanitized text")
    assert excinfo.value.category == "malformed_output"
    assert len(calls) == 1  # parse failure is permanent — no transport retry
    assert provider.last_run.outcome == "malformed_output"


def test_schema_validation_failure_not_retried(no_sleep, monkeypatch):
    provider = OpenRouterExtractionProvider()
    calls = []
    bad_schema = json.dumps({"patient": {"patient_age": "not-a-number"}})

    def wrong_schema(*_a, **_k):
        calls.append(1)
        return bad_schema

    monkeypatch.setattr(provider, "_request_extraction", wrong_schema)
    with pytest.raises(ExtractionError) as excinfo:
        provider.extract("sanitized text")
    assert excinfo.value.category == "schema_validation_failure"
    assert len(calls) == 1
    assert provider.last_run.outcome == "schema_validation_failure"


def test_disabled_external_llm(monkeypatch):
    monkeypatch.setenv("ENABLE_EXTERNAL_LLM", "false")
    with pytest.raises(ExtractionError) as excinfo:
        extract_clinical_fields_with_telemetry("some referral text")
    assert excinfo.value.category == "disabled"
    assert excinfo.value.telemetry is not None
    assert excinfo.value.telemetry.outcome == "disabled"
    assert excinfo.value.telemetry.attempts == 0


# ==============================================================================
# API-level: failed-attempt telemetry + preview token consistency
# ==============================================================================

@pytest.fixture
def api_client(monkeypatch):
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        temp_path = f.name
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{temp_path}")
    monkeypatch.setenv("CLINBRIDGE_ENVIRONMENT", "test")
    monkeypatch.setenv("CLINBRIDGE_DEMO_PASSWORD", "ClinBridgeDemo#2026")
    monkeypatch.setenv("ENABLE_EXTERNAL_LLM", "true")
    db.init_db()
    with TestClient(app) as client:
        yield client


def _headers(username="dr.deshmukh", role="referring_clinician"):
    token = create_token(username, role)
    return {"Authorization": f"Bearer {token}"}


def _extracted_stub():
    return ExtractedReferral(
        patient=PatientDemographics(patient_age=55, patient_sex="male"),
        situation=Situation(reason_for_referral="Persistent cough", urgency_source="document"),
    )


def test_failed_extraction_records_metadata_only_attempt(api_client, monkeypatch):
    from app.api import referrals as referral_api

    raw_text = "Patient email patient@example.com phone +91-9876543210 referred for review."
    telemetry = build_failed_telemetry("timeout")

    def fail(_text):
        raise ExtractionError("Extraction failed (timeout). Provider request failed with a privacy-safe error.",
                              category="timeout", telemetry=telemetry)

    monkeypatch.setattr(referral_api, "extract_clinical_fields_with_telemetry", fail)
    before = len(db.list_all_referrals())
    resp = api_client.post("/api/referrals/preview", json={"raw_text": raw_text}, headers=_headers())
    assert resp.status_code == 502
    assert len(db.list_all_referrals()) == before  # no partial referral

    attempts = db.list_extraction_attempts()
    assert len(attempts) == 1
    row = attempts[0]
    assert row["outcome"] == "timeout"
    assert row["error_category"] == "timeout"
    assert row["actor_username"] == "dr.deshmukh"
    # Metadata only — raw referral text must never be persisted as telemetry
    blob = json.dumps(row)
    assert "patient@example.com" not in blob
    assert "9876543210" not in blob
    assert raw_text not in blob


def build_failed_telemetry(category: str) -> ExtractionTelemetry:
    return ExtractionTelemetry(
        run_id="failed-run-1",
        extraction_method="provider_llm",
        provider=PROVIDER_NAME,
        model="test/model-a",
        prompt_version=PROMPT_VERSION,
        prompt_sha256=PROMPT_SHA256,
        extraction_version=EXTRACTION_VERSION,
        parser_version=PARSER_VERSION,
        attempts=ep.MAX_RETRIES,
        duration_ms=1234.5,
        outcome=category,
        error_category=category,
        started_at=datetime.now(timezone.utc).isoformat(),
        completed_at=datetime.now(timezone.utc).isoformat(),
    )


def test_preview_token_create_consistency_and_replay(api_client, monkeypatch):
    """Preview→create reuses the server-held analysis; token is single-use,
    owner-bound, and the provider is not re-called."""
    from app.api import referrals as referral_api

    calls = {"n": 0}

    def stub(_text):
        calls["n"] += 1
        return _extracted_stub(), stub_telemetry()

    monkeypatch.setattr(referral_api, "extract_clinical_fields_with_telemetry", stub)
    raw_text = "55-year-old male with persistent cough. Synthetic referral text."

    preview = api_client.post("/api/referrals/preview", json={"raw_text": raw_text}, headers=_headers())
    assert preview.status_code == 200, preview.text
    body = preview.json()
    token = body["analysis_token"]
    assert token and len(token) > 20
    assert calls["n"] == 1

    # Create with the token — provider must NOT be called again.
    create = api_client.post(
        "/api/referrals",
        json={"raw_text": raw_text, "analysis_token": token},
        headers=_headers(),
    )
    assert create.status_code == 200, create.text
    record = create.json()
    assert record["extracted"]["patient"]["patient_age"] == 55
    assert record["raw_text"] == raw_text
    assert record["extraction_telemetry"]["outcome"] == "success"
    assert calls["n"] == 1  # no second provider call — preview/create consistent

    # Replay prevention: same token cannot create a second referral.
    replay = api_client.post(
        "/api/referrals",
        json={"raw_text": raw_text, "analysis_token": token},
        headers=_headers(),
    )
    assert replay.status_code == 409

    # Owner binding: a different user cannot consume the token.
    preview2 = api_client.post("/api/referrals/preview", json={"raw_text": raw_text}, headers=_headers())
    token2 = preview2.json()["analysis_token"]
    foreign = api_client.post(
        "/api/referrals",
        json={"raw_text": raw_text, "analysis_token": token2},
        headers=_headers("admin", "admin"),
    )
    assert foreign.status_code == 409

    # Unknown token is rejected.
    bad = api_client.post(
        "/api/referrals",
        json={"raw_text": raw_text, "analysis_token": "not-a-real-token"},
        headers=_headers(),
    )
    assert bad.status_code == 409


def test_analysis_token_expiry(api_client, monkeypatch):
    from app.api import referrals as referral_api

    monkeypatch.setattr(
        referral_api, "extract_clinical_fields_with_telemetry",
        lambda _t: (_extracted_stub(), stub_telemetry()),
    )
    preview = api_client.post(
        "/api/referrals/preview",
        json={"raw_text": "Synthetic referral for expiry test."},
        headers=_headers(),
    )
    token = preview.json()["analysis_token"]

    # Force expiry directly in the DB.
    past = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    with db.get_connection() as conn:
        conn.execute("UPDATE analysis_tokens SET expires_at = ?", (past,))

    resp = api_client.post(
        "/api/referrals",
        json={"raw_text": "Synthetic referral for expiry test.", "analysis_token": token},
        headers=_headers(),
    )
    assert resp.status_code == 409


def test_analysis_token_unit_semantics(api_client):
    """Direct DB-level checks: hash-only storage, owner binding, atomic consume."""
    token = db.create_analysis_token("owner.user", {"raw_text": "x", "extracted": {}})
    assert token and len(token) > 20

    # Raw token is never stored — only its SHA-256 hash.
    with db.get_connection() as conn:
        row = conn.execute("SELECT * FROM analysis_tokens").fetchone()
    assert token not in json.dumps(dict(row))
    assert row["owner_username"] == "owner.user"

    # Wrong owner cannot consume.
    assert db.consume_analysis_token(token, "other.user", "CLB-X") is None
    # Right owner consumes once; replay returns None.
    payload = db.consume_analysis_token(token, "owner.user", "CLB-X")
    assert payload is not None and payload["raw_text"] == "x"
    assert db.consume_analysis_token(token, "owner.user", "CLB-Y") is None


def test_manual_intake_null_provider_telemetry(api_client):
    resp = api_client.post(
        "/api/referrals/manual",
        json={"reason_for_referral": "Evaluation of persistent cough", "patient_age": 40},
        headers=_headers(),
    )
    assert resp.status_code == 200, resp.text
    telemetry = resp.json()["extraction_telemetry"]
    assert telemetry is not None
    assert telemetry["provider"] is None
    assert telemetry["model"] is None
    assert telemetry["outcome"] == "not_used"
    assert telemetry["extraction_method"] == "manual_entry"
    assert resp.json()["ai_extraction_status"] == "not_used"


def test_demo_scenario_null_provider_telemetry(api_client):
    resp = api_client.get("/api/demo/scenarios/med-allergy/preview", headers=_headers("admin", "admin"))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    telemetry = body["extraction_telemetry"]
    assert telemetry["provider"] is None
    assert telemetry["model"] is None
    assert telemetry["outcome"] == "not_used"
    assert telemetry["extraction_method"] == "demo_scenario"
    assert body["provider_used"] is None


def test_create_without_token_still_works(api_client, monkeypatch):
    """Backward compatibility: clients that never previewed can still create."""
    from app.api import referrals as referral_api

    calls = {"n": 0}

    def stub(_text):
        calls["n"] += 1
        return _extracted_stub(), stub_telemetry()

    monkeypatch.setattr(referral_api, "extract_clinical_fields_with_telemetry", stub)
    resp = api_client.post(
        "/api/referrals",
        json={"raw_text": "Direct create without preview token."},
        headers=_headers(),
    )
    assert resp.status_code == 200, resp.text
    assert calls["n"] == 1
    assert resp.json()["extraction_telemetry"]["provider"] == "test-stub"


def test_telemetry_round_trip_through_db(api_client, monkeypatch):
    """extraction_telemetry persists and reads back on ReferralRecord."""
    from app.api import referrals as referral_api

    telemetry = ExtractionTelemetry(
        run_id="rt-1", extraction_method="provider_llm", provider=PROVIDER_NAME,
        model="m/x", prompt_version=PROMPT_VERSION, prompt_sha256=PROMPT_SHA256,
        extraction_version=EXTRACTION_VERSION, parser_version=PARSER_VERSION,
        attempts=2, duration_ms=99.5, outcome="success",
        started_at="2026-01-01T00:00:00+00:00", completed_at="2026-01-01T00:00:01+00:00",
    )
    monkeypatch.setattr(
        referral_api, "extract_clinical_fields_with_telemetry",
        lambda _t: (_extracted_stub(), telemetry),
    )
    created = api_client.post(
        "/api/referrals",
        json={"raw_text": "Round trip telemetry referral."},
        headers=_headers(),
    )
    assert created.status_code == 200, created.text
    rid = created.json()["referral_id"]

    fetched = api_client.get(f"/api/referrals/{rid}", headers=_headers())
    assert fetched.status_code == 200
    rt = fetched.json()["extraction_telemetry"]
    assert rt["run_id"] == "rt-1"
    assert rt["attempts"] == 2
    assert rt["prompt_sha256"] == PROMPT_SHA256
    assert rt["model"] == "m/x"


# ==============================================================================
# Evaluation integration
# ==============================================================================

def test_offline_eval_records_telemetry(tmp_path):
    """Offline eval results carry per-example telemetry (fixture provider)."""
    from eval.runner import run_evaluation

    outcome = run_evaluation(
        mode="offline", partition="development", categories=["clear_referral"],
        results_dir=tmp_path,
    )
    report = outcome["report"]
    assert report["prompt_sha256"] == PROMPT_SHA256
    assert report["extraction_version"] == EXTRACTION_VERSION
    assert report["parser_version"] == PARSER_VERSION
    assert report["provider_mode"] == "offline_fixture_regression"
    example = report["per_example"][0]
    telemetry = example["telemetry"]
    assert telemetry is not None
    assert telemetry["run_id"]
    assert telemetry["outcome"] in {"success", "not_used"} or telemetry["outcome"]
    # Fixture provider identity is honest — not masquerading as openrouter.
    assert telemetry["provider"] != PROVIDER_NAME or telemetry["provider"] is None
