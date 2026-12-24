"""Evaluation provider implementations (offline fixtures + live instrumentation)."""

from __future__ import annotations

import json
from pathlib import Path

from app.services.extraction_providers import (
    ClinicalExtractionProvider,
    OpenRouterExtractionProvider,
)
from app.schemas.referral import ExtractedReferral

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


class FixtureExtractionProvider(ClinicalExtractionProvider):
    """
    Deterministic offline provider for regression evaluation.

    Returns recorded provider-response payloads keyed by the SANITIZED text
    the production pipeline hands to a provider. Parsing deliberately reuses
    the production OpenRouterExtractionProvider._parse_extraction path so
    schema validation, markdown-fence handling and JSON parsing behave
    identically to live mode. Fixture 'kind' labels are metadata only —
    the provider always runs the real parse path.
    """

    def __init__(self, fixtures_path: Path | str):
        path = Path(fixtures_path)
        data = json.loads(path.read_text(encoding="utf-8"))
        self.fixtures = data["fixtures"]
        self.version = data.get("version")
        # Reuse the production parser verbatim (no API key needed for parsing).
        self._parser = OpenRouterExtractionProvider()

    def extract(self, sanitized_text: str) -> ExtractedReferral:
        entry = self.fixtures.get(sanitized_text)
        if entry is None:
            raise ValueError(
                f"No offline fixture recorded for this sanitized input "
                f"(fixture set version={self.version}). Regenerate fixtures "
                f"or extend the dataset."
            )
        return self._parser._parse_extraction(entry["content"])


class InstrumentedOpenRouterProvider(ClinicalExtractionProvider):
    """
    Wraps the production OpenRouter provider to count extraction attempts
    (retries) and measure latency for live evaluation runs. Delegates all
    behavior — retries, timeouts, parsing, privacy boundary — unchanged.
    """

    def __init__(self, inner: OpenRouterExtractionProvider):
        self._inner = inner
        self.attempts = 0
        self.total_latency_ms = 0.0

    # Delegate the telemetry surface so the extractor boundary records the
    # real provider identity/model/run rather than the wrapper's.
    @property
    def name(self):
        return self._inner.name

    @property
    def model(self):
        return self._inner.model

    @property
    def last_run(self):
        return self._inner.last_run

    def extract(self, sanitized_text: str) -> ExtractedReferral:
        import time

        original_request = self._inner._request_extraction

        def counting_request(text: str, **kwargs) -> str:
            self.attempts += 1
            return original_request(text, **kwargs)

        self._inner._request_extraction = counting_request  # type: ignore[method-assign]
        start = time.perf_counter()
        try:
            return self._inner.extract(sanitized_text)
        finally:
            self.total_latency_ms += (time.perf_counter() - start) * 1000
            self._inner._request_extraction = original_request  # type: ignore[method-assign]
