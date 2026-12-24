"""Shared test helpers."""

from app.schemas.referral import ExtractionTelemetry


def stub_telemetry(outcome: str = "success") -> ExtractionTelemetry:
    """Minimal truthful telemetry for extraction test doubles."""
    return ExtractionTelemetry(
        run_id="test-run",
        extraction_method="test_stub",
        provider="test-stub",
        model=None,
        outcome=outcome,
    )
