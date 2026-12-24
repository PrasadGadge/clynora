"""
ClinBridge Phase F — Operational Observability & Reliability Tests.

Deterministic tests verifying:
A. Correlation ID handling (propagation, generation, sanitization, response headers)
B. Context isolation (no leaks across requests, reset in finally, concurrency safety)
C. Structured logs (machine-readable JSON lines, allowlisted fields, idempotency)
D. Privacy guarantees (synthetic canaries NEVER present in logs or error bodies)
E. Error visibility (safe operational error categorization, no raw exception dumps)
F. Existing API compatibility (health check, HTTP status codes, security headers)
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
import logging
from unittest.mock import MagicMock, patch
import uuid
import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient

from app.main import app
from app.observability import (
    ALLOWED_LOG_FIELDS,
    CLINBRIDGE_LOGGER_NAME,
    AccessLogQuerySanitizer,
    StructuredJsonFormatter,
    generate_request_id,
    get_request_id,
    harden_uvicorn_access_log,
    is_safe_request_id,
    log_event,
    setup_logging,
)
from app.services.extraction_providers import OpenRouterExtractionProvider, PrivacyBoundaryError
from app.services.extractor import extract_clinical_fields

# Synthetic canary strings for privacy testing (harmless test markers)
SYNTHETIC_CLINICAL_SECRET_NEVER_LOG = "SYNTHETIC_CLINICAL_SECRET_NEVER_LOG"
SYNTHETIC_PROVIDER_RESPONSE_NEVER_LOG = "SYNTHETIC_PROVIDER_RESPONSE_NEVER_LOG"
SYNTHETIC_QUERY_SECRET_NEVER_LOG = "SYNTHETIC_QUERY_SECRET_NEVER_LOG"


class LogCaptureHandler(logging.Handler):
    """Memory handler to capture and parse formatted JSON log records during tests."""

    def __init__(self) -> None:
        super().__init__()
        self.setFormatter(StructuredJsonFormatter())
        self.raw_records: list[str] = []
        self.parsed_records: list[dict] = []

    def emit(self, record: logging.LogRecord) -> None:
        try:
            formatted = self.format(record)
            self.raw_records.append(formatted)
            self.parsed_records.append(json.loads(formatted))
        except Exception:
            self.handleError(record)


@pytest.fixture
def log_capture():
    """Fixture that attaches a LogCaptureHandler to the clinbridge logger."""
    logger = logging.getLogger(CLINBRIDGE_LOGGER_NAME)
    handler = LogCaptureHandler()
    logger.addHandler(handler)
    try:
        yield handler
    finally:
        logger.removeHandler(handler)


# Register test routes for observability edge cases
observability_test_router = APIRouter(prefix="/api/test-observability")


@observability_test_router.get("/crash")
def crash_endpoint(leak_probe: str = ""):
    """Endpoint that raises an unexpected exception with a synthetic canary."""
    raise RuntimeError(f"Unexpected crash with {SYNTHETIC_PROVIDER_RESPONSE_NEVER_LOG}")


@observability_test_router.post("/payload-test")
def payload_test_endpoint(payload: dict, query_param: str = ""):
    """Endpoint to test payload and query parameter handling."""
    return {"status": "received", "request_id": get_request_id()}


@observability_test_router.get("/context-check")
def context_check_endpoint():
    """Returns the current request ID from contextvars."""
    return {"context_request_id": get_request_id()}


# Include router once if not already included
if not any(r.path.startswith("/api/test-observability") for r in app.routes if hasattr(r, "path")):
    app.include_router(observability_test_router)


@pytest.fixture
def client():
    """TestClient that does not raise server exceptions, simulating real HTTP responses."""
    return TestClient(app, raise_server_exceptions=False)


# ==============================================================================
# SECTION A: CORRELATION ID HANDLING
# ==============================================================================

def test_correlation_id_propagated_when_valid(client):
    """A valid incoming X-Request-ID is propagated to the response."""
    custom_id = "CLB-REQ-VALID-001"
    response = client.get("/api/health", headers={"X-Request-ID": custom_id})
    assert response.status_code == 200
    assert response.headers.get("X-Request-ID") == custom_id


def test_correlation_id_generated_when_missing(client):
    """When X-Request-ID is missing, a fresh valid UUID4 is generated and returned."""
    response = client.get("/api/health")
    assert response.status_code == 200
    req_id = response.headers.get("X-Request-ID")
    assert req_id is not None
    assert is_safe_request_id(req_id)
    # Must be valid UUID format
    parsed_uuid = uuid.UUID(req_id)
    assert parsed_uuid.version == 4


def test_correlation_id_replaced_when_unsafe(client, log_capture):
    """
    Unsafe incoming request IDs (newlines, control characters, excessive length)
    must be discarded, replaced with a UUID, and never logged.
    """
    unsafe_headers = [
        "bad\r\ninjection",
        "bad\ninjection",
        "bad\rheader",
        "<script>alert(1)</script>",
        "has spaces not allowed",
        "a" * 100,  # exceeds 64 characters
        "",         # empty
    ]

    for unsafe_id in unsafe_headers:
        response = client.get("/api/health", headers={"X-Request-ID": unsafe_id})
        assert response.status_code == 200
        assigned_id = response.headers.get("X-Request-ID")
        assert assigned_id != unsafe_id
        assert is_safe_request_id(assigned_id)
        assert uuid.UUID(assigned_id).version == 4

        # Verify the unsafe string was not logged
        if unsafe_id:
            for raw in log_capture.raw_records:
                assert unsafe_id not in raw


def test_correlation_id_present_on_error_response(client):
    """Error responses (500) receive an X-Request-ID header."""
    response = client.get("/api/test-observability/crash", headers={"X-Request-ID": "err-req-500"})
    assert response.status_code == 500
    assert response.headers.get("X-Request-ID") == "err-req-500"


# ==============================================================================
# SECTION B: CONTEXT ISOLATION
# ==============================================================================

def test_context_isolation_before_during_after_request(client):
    """Context variable is isolated: None before, set during, and None after."""
    assert get_request_id() is None

    req_id = "test-ctx-lifecycle-123"
    response = client.get("/api/test-observability/context-check", headers={"X-Request-ID": req_id})
    assert response.status_code == 200
    assert response.json()["context_request_id"] == req_id

    # Must be reset after request finishes
    assert get_request_id() is None


def test_context_isolation_sequential_requests(client, log_capture):
    """Sequential requests do not cross-contaminate correlation IDs."""
    id_1 = "seq-req-001"
    id_2 = "seq-req-002"

    r1 = client.get("/api/health", headers={"X-Request-ID": id_1})
    assert r1.headers.get("X-Request-ID") == id_1
    assert get_request_id() is None

    r2 = client.get("/api/health", headers={"X-Request-ID": id_2})
    assert r2.headers.get("X-Request-ID") == id_2
    assert get_request_id() is None

    # Verify logs for id_1 contain only id_1, and id_2 only id_2
    logs_1 = [rec for rec in log_capture.parsed_records if rec.get("request_id") == id_1]
    logs_2 = [rec for rec in log_capture.parsed_records if rec.get("request_id") == id_2]
    assert len(logs_1) >= 1
    assert len(logs_2) >= 1
    assert all(r["request_id"] == id_1 for r in logs_1)
    assert all(r["request_id"] == id_2 for r in logs_2)


def test_context_isolation_concurrent_requests(client):
    """Concurrent requests execute safely without cross-contaminating request IDs."""
    num_requests = 10

    def make_request(idx: int) -> tuple[int, str | None, str | None]:
        req_id = f"concur-req-{idx:03d}"
        resp = client.get("/api/test-observability/context-check", headers={"X-Request-ID": req_id})
        return resp.status_code, resp.headers.get("X-Request-ID"), resp.json().get("context_request_id")

    with ThreadPoolExecutor(max_workers=5) as executor:
        results = list(executor.map(make_request, range(num_requests)))

    for idx, (status, header_id, body_id) in enumerate(results):
        expected_id = f"concur-req-{idx:03d}"
        assert status == 200
        assert header_id == expected_id
        assert body_id == expected_id

    assert get_request_id() is None


# ==============================================================================
# SECTION C: STRUCTURED LOGS
# ==============================================================================

def test_structured_log_records_machine_readable_and_allowlisted(client, log_capture):
    """Request-completion logs are valid JSON with expected allowlisted fields only."""
    req_id = "struct-log-test-99"
    resp = client.get("/api/health", headers={"X-Request-ID": req_id})
    assert resp.status_code == 200

    matching = [r for r in log_capture.parsed_records if r.get("request_id") == req_id]
    assert len(matching) >= 1

    completion_record = next(r for r in matching if r.get("event") == "http_request_completed")
    # All keys must be in ALLOWED_LOG_FIELDS
    for key in completion_record.keys():
        assert key in ALLOWED_LOG_FIELDS, f"Field '{key}' is not in ALLOWED_LOG_FIELDS allowlist"

    assert completion_record["event"] == "http_request_completed"
    assert completion_record["request_id"] == req_id
    assert completion_record["method"] == "GET"
    assert completion_record["route"] == "/api/health"
    assert completion_record["status_code"] == 200
    assert isinstance(completion_record["duration_ms"], (int, float))
    assert completion_record["duration_ms"] >= 0

    # Timestamp must parse as valid ISO format
    ts_str = completion_record["timestamp"]
    assert "T" in ts_str
    datetime.fromisoformat(ts_str.replace("Z", "+00:00"))


def test_setup_logging_idempotent_no_duplicate_handlers(log_capture):
    """Repeated setup_logging() calls do not attach duplicate handlers or emit duplicated logs."""
    logger = logging.getLogger(CLINBRIDGE_LOGGER_NAME)
    initial_structured_handlers = [
        h for h in logger.handlers if getattr(h, "_clinbridge_structured", False)
    ]
    assert len(initial_structured_handlers) <= 1

    for _ in range(5):
        setup_logging()

    structured_handlers_after = [
        h for h in logger.handlers if getattr(h, "_clinbridge_structured", False)
    ]
    assert len(structured_handlers_after) == 1

    # Emit test event and ensure only one record is captured by log_capture
    before_count = len(log_capture.parsed_records)
    log_event(logger, logging.INFO, "idempotency_check")
    after_count = len(log_capture.parsed_records)
    assert after_count == before_count + 1


# ==============================================================================
# SECTION D: PRIVACY GUARANTEES (SYNTHETIC CANARIES)
# ==============================================================================

def test_privacy_synthetic_canaries_never_in_logs_or_error_bodies(client, log_capture):
    """
    Verify that request bodies, query values, authorization tokens, synthetic
    canaries, and unsafe exception messages NEVER appear in captured logs or error responses.
    """
    req_id = "canary-test-req-001"
    headers = {
        "X-Request-ID": req_id,
        "Authorization": f"Bearer {SYNTHETIC_CLINICAL_SECRET_NEVER_LOG}",
    }
    payload = {
        "notes": f"Confidential patient history: {SYNTHETIC_CLINICAL_SECRET_NEVER_LOG}",
        "patient_name": "Synthetic Patient",
    }
    url = f"/api/test-observability/crash?leak_probe={SYNTHETIC_CLINICAL_SECRET_NEVER_LOG}"

    resp = client.get(url, headers=headers)
    assert resp.status_code == 500

    # 1. Error response must be sanitized generic JSON
    assert resp.json() == {"detail": "Internal server error"}
    assert SYNTHETIC_CLINICAL_SECRET_NEVER_LOG not in resp.text
    assert SYNTHETIC_PROVIDER_RESPONSE_NEVER_LOG not in resp.text

    # 2. Captured logs must NEVER contain synthetic canaries, query strings, or auth tokens
    for raw in log_capture.raw_records:
        assert SYNTHETIC_CLINICAL_SECRET_NEVER_LOG not in raw, "Clinical secret canary leaked into logs!"
        assert SYNTHETIC_PROVIDER_RESPONSE_NEVER_LOG not in raw, "Provider response canary leaked into logs!"
        assert "leak_probe" not in raw, "Query parameter leaked into logs!"
        assert "Bearer " not in raw, "Authorization header leaked into logs!"

    # 3. But operational observability is preserved: error_type and status_code are recorded
    err_logs = [r for r in log_capture.parsed_records if r.get("request_id") == req_id]
    assert any(r.get("event") == "application_error" and r.get("error_type") == "RuntimeError" for r in err_logs)
    assert any(r.get("event") == "http_request_failed" and r.get("status_code") == 500 for r in err_logs)


def test_post_payload_never_logged(client, log_capture):
    """Request POST body with clinical data is not emitted to access logs."""
    req_id = "payload-secret-req-002"
    payload = {"clinical_narrative": SYNTHETIC_CLINICAL_SECRET_NEVER_LOG}

    resp = client.post(
        f"/api/test-observability/payload-test?secret_token={SYNTHETIC_CLINICAL_SECRET_NEVER_LOG}",
        json=payload,
        headers={"X-Request-ID": req_id},
    )
    assert resp.status_code == 200

    for raw in log_capture.raw_records:
        assert SYNTHETIC_CLINICAL_SECRET_NEVER_LOG not in raw
        assert "clinical_narrative" not in raw
        assert "secret_token" not in raw


# ==============================================================================
# SECTION E: ERROR VISIBILITY & ROBUSTNESS
# ==============================================================================

def test_unexpected_internal_exception_safe_visibility(client, log_capture):
    """An unexpected exception produces a safe operational event without leaking stack traces."""
    req_id = "safe-error-vis-001"
    resp = client.get("/api/test-observability/crash", headers={"X-Request-ID": req_id})
    assert resp.status_code == 500
    assert resp.headers.get("X-Request-ID") == req_id

    records = [r for r in log_capture.parsed_records if r.get("request_id") == req_id]
    app_err = next((r for r in records if r.get("event") == "application_error"), None)
    assert app_err is not None
    assert app_err["error_type"] == "RuntimeError"
    assert app_err["route"] == "/api/test-observability/crash"
    assert app_err["method"] == "GET"

    # Make sure no traceback is in the log entry keys
    assert "traceback" not in app_err
    assert "stack" not in app_err


def test_provider_extraction_failed_structured_event(log_capture):
    """Provider failure logs structured event with safe category and no raw text."""
    provider = OpenRouterExtractionProvider()

    # Phase 2D: a ValueError raised while building/sending the request is a
    # permanent configuration/request failure — never retried.
    with patch.object(provider, "_request_extraction", side_effect=ValueError("Synthetic provider fault")):
        with pytest.raises(ValueError) as excinfo:
            provider.extract("Sanitized patient text without identifiers")

    assert "Extraction failed (provider_config_error)" in str(excinfo.value)
    assert excinfo.value.category == "provider_config_error"
    assert excinfo.value.telemetry is not None
    assert excinfo.value.telemetry.attempts == 1
    assert excinfo.value.telemetry.outcome == "provider_config_error"

    provider_err_logs = [
        r for r in log_capture.parsed_records if r.get("event") == "provider_extraction_failed"
    ]
    assert len(provider_err_logs) >= 1
    assert provider_err_logs[-1]["error_category"] == "provider_config_error"
    for raw in log_capture.raw_records:
        assert "Sanitized patient text without identifiers" not in raw


# ==============================================================================
# SECTION F: EXISTING BEHAVIOR PRESERVATION
# ==============================================================================

def test_health_check_returns_200_and_security_headers(client):
    """The /api/health endpoint returns 200 with standard payload and security headers."""
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "ClinBridge"}
    # Security headers must remain present
    assert response.headers.get("X-Content-Type-Options") == "nosniff"
    assert response.headers.get("X-Frame-Options") == "DENY"
    assert response.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert response.headers.get("X-Request-ID") is not None


def test_http_404_preserves_request_id_and_logs_warning(client, log_capture):
    """A 404 response receives X-Request-ID and logs http_request_failed at WARNING level."""
    req_id = "req-404-check"
    response = client.get("/api/non-existent-endpoint", headers={"X-Request-ID": req_id})
    assert response.status_code == 404
    assert response.headers.get("X-Request-ID") == req_id

    records = [r for r in log_capture.parsed_records if r.get("request_id") == req_id]
    failed_log = next((r for r in records if r.get("event") == "http_request_failed"), None)
    assert failed_log is not None
    assert failed_log["status_code"] == 404
    assert failed_log["level"] == "WARNING"
    # application_error should NOT be logged for a standard 404
    assert not any(r.get("event") == "application_error" for r in records)


# ==============================================================================
# SECTION G: PHASE F.1 ACCESS LOG PRIVACY HARDENING TESTS
# ==============================================================================

def test_query_value_privacy_canary_never_logged(client, log_capture):
    """Test A: Query parameters containing sensitive canaries are never logged."""
    req_id = "query-canary-req-001"
    url = f"/api/health?debug_canary={SYNTHETIC_QUERY_SECRET_NEVER_LOG}&another_param=123"

    resp = client.get(url, headers={"X-Request-ID": req_id})
    assert resp.status_code == 200

    # 1. Canary must not appear anywhere in log records
    for raw in log_capture.raw_records:
        assert SYNTHETIC_QUERY_SECRET_NEVER_LOG not in raw, "Query secret canary leaked into logs!"
        assert "debug_canary" not in raw
        assert "another_param" not in raw

    # 2. Safe structured log was emitted with route (path only) and without query
    matching = [r for r in log_capture.parsed_records if r.get("request_id") == req_id]
    completed_log = next((r for r in matching if r.get("event") == "http_request_completed"), None)
    assert completed_log is not None
    assert completed_log["route"] == "/api/health"
    assert completed_log["method"] == "GET"
    assert completed_log["status_code"] == 200
    assert completed_log["request_id"] == req_id


def test_request_correlation_with_sensitive_query(client, log_capture):
    """Test B: Request correlation ID is preserved when query parameters are present."""
    req_id = "corr-query-req-002"
    url = f"/api/health?probe={SYNTHETIC_QUERY_SECRET_NEVER_LOG}"

    resp = client.get(url, headers={"X-Request-ID": req_id})
    assert resp.status_code == 200
    assert resp.headers.get("X-Request-ID") == req_id

    matching = [r for r in log_capture.parsed_records if r.get("request_id") == req_id]
    assert any(r.get("event") == "http_request_completed" and r.get("request_id") == req_id for r in matching)


def test_uvicorn_access_logger_behavior_and_sanitization():
    """Test C: uvicorn.access is disabled and sanitizes query values if formatted."""
    import uvicorn.logging

    # 1. Calling setup_logging hardens uvicorn.access
    setup_logging()
    access_logger = logging.getLogger("uvicorn.access")
    error_logger = logging.getLogger("uvicorn.error")

    assert access_logger.disabled is True, "uvicorn.access should be disabled by setup_logging"
    assert access_logger.propagate is False
    assert error_logger.disabled is False, "uvicorn.error must remain enabled"

    # 2. Verify defense-in-depth: AccessLogQuerySanitizer strips query parameters
    sanitizer = AccessLogQuerySanitizer()
    record = logging.LogRecord(
        name="uvicorn.access",
        level=logging.INFO,
        pathname="",
        lineno=0,
        msg='%s - "%s %s HTTP/%s" %s',
        args=(
            "127.0.0.1:50000",
            "GET",
            f"/api/patients?debug_canary={SYNTHETIC_QUERY_SECRET_NEVER_LOG}",
            "1.1",
            200,
        ),
        exc_info=None,
    )
    # Run filter
    sanitizer.filter(record)

    # Validate that args[2] was stripped of the query string
    assert record.args[2] == "/api/patients"
    assert SYNTHETIC_QUERY_SECRET_NEVER_LOG not in record.args[2]

    # Validate real AccessFormatter output with the sanitized record
    formatter = uvicorn.logging.AccessFormatter(fmt='%(client_addr)s - "%(request_line)s" %(status_code)s')
    formatted = formatter.format(record)
    assert SYNTHETIC_QUERY_SECRET_NEVER_LOG not in formatted
    assert "GET /api/patients HTTP/1.1" in formatted


def test_error_logging_with_query_and_clinical_canary(client, log_capture):
    """Test D: Unexpected exception with query and clinical canary never leaks either."""
    req_id = "err-query-canary-003"
    url = f"/api/test-observability/crash?debug_canary={SYNTHETIC_QUERY_SECRET_NEVER_LOG}"

    resp = client.get(url, headers={"X-Request-ID": req_id})
    assert resp.status_code == 500
    assert resp.headers.get("X-Request-ID") == req_id

    # 1. Client response must not contain either canary
    resp_body = resp.text
    assert SYNTHETIC_QUERY_SECRET_NEVER_LOG not in resp_body
    assert SYNTHETIC_PROVIDER_RESPONSE_NEVER_LOG not in resp_body
    assert resp.json() == {"detail": "Internal server error"}

    # 2. Logs must not contain either canary or query name
    for raw in log_capture.raw_records:
        assert SYNTHETIC_QUERY_SECRET_NEVER_LOG not in raw
        assert SYNTHETIC_PROVIDER_RESPONSE_NEVER_LOG not in raw
        assert "debug_canary" not in raw

    # 3. Operational error fields are present
    matching = [r for r in log_capture.parsed_records if r.get("request_id") == req_id]
    assert any(r.get("event") == "application_error" and r.get("error_type") == "RuntimeError" for r in matching)
    assert any(r.get("event") == "http_request_failed" and r.get("status_code") == 500 for r in matching)
