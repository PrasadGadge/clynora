"""
ClinBridge Operational Observability & Reliability Module (Phase F).

Provides:
- Structured JSON-lines logging with strict field allowlist.
- Request correlation IDs (X-Request-ID) with validation, context isolation, and propagation.
- Privacy-safe operational error visibility (no raw text, secrets, or arbitrary exception dumps).
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import re
import sys
import time
import uuid
import contextvars
from typing import Any

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Receive, Scope, Send

# ContextVar for request correlation ID across async coroutines and threadpool tasks.
_request_id_ctx: contextvars.ContextVar[str | None] = contextvars.ContextVar("clinbridge_request_id", default=None)

# Safe characters: alphanumeric, hyphens, and underscores, max 64 chars.
_SAFE_REQUEST_ID_REGEX = re.compile(r"^[a-zA-Z0-9_\-]{1,64}$")
_SAFE_EVENT_NAME_REGEX = re.compile(r"^[a-zA-Z0-9_\-]{1,64}$")

# Explicit allowlist for structured JSON log fields (Phase F strict boundary)
ALLOWED_LOG_FIELDS = frozenset({
    "timestamp",
    "level",
    "logger",
    "event",
    "request_id",
    "method",
    "route",
    "status_code",
    "duration_ms",
    "error_type",
    "error_category",
    "attempts",
})

CLINBRIDGE_LOGGER_NAME = "clinbridge"


def get_request_id() -> str | None:
    """Returns the current request correlation ID, or None if outside a request context."""
    return _request_id_ctx.get()


def set_request_id(request_id: str) -> contextvars.Token:
    """Sets the request correlation ID for the current context."""
    return _request_id_ctx.set(request_id)


def reset_request_id(token: contextvars.Token) -> None:
    """Resets the request correlation ID back to its previous state."""
    _request_id_ctx.reset(token)


def is_safe_request_id(request_id: str | None) -> bool:
    """Validates that a request ID is non-empty, bounded, and contains only safe characters."""
    if not request_id or not isinstance(request_id, str):
        return False
    return bool(_SAFE_REQUEST_ID_REGEX.match(request_id.strip()))


def generate_request_id() -> str:
    """Generates a fresh UUID4 correlation ID."""
    return str(uuid.uuid4())


class StructuredJsonFormatter(logging.Formatter):
    """
    Formats LogRecord objects into single-line machine-readable JSON records.
    Strictly enforces an allowlist of safe operational fields and suppresses
    raw payloads, arbitrary exception message dumps, or tracebacks.
    """

    def format(self, record: logging.LogRecord) -> str:
        created = getattr(record, "created", None)
        if created:
            dt = datetime.fromtimestamp(created, tz=timezone.utc)
        else:
            dt = datetime.now(timezone.utc)
        iso_timestamp = dt.strftime("%Y-%m-%dT%H:%M:%S.%fZ")

        req_id = getattr(record, "request_id", None) or get_request_id()

        raw_event = getattr(record, "event", None)
        if raw_event and isinstance(raw_event, str) and _SAFE_EVENT_NAME_REGEX.match(raw_event):
            event = raw_event
        else:
            event = "application_event"

        entry: dict[str, Any] = {
            "timestamp": iso_timestamp,
            "level": record.levelname,
            "logger": record.name,
            "event": event,
        }

        if req_id is not None:
            entry["request_id"] = str(req_id)

        # Allowlisted fields
        method = getattr(record, "method", None)
        if method is not None and isinstance(method, str):
            entry["method"] = method

        route = getattr(record, "route", None)
        if route is not None and isinstance(route, str):
            entry["route"] = route

        status_code = getattr(record, "status_code", None)
        if status_code is not None:
            try:
                entry["status_code"] = int(status_code)
            except (ValueError, TypeError):
                pass

        duration_ms = getattr(record, "duration_ms", None)
        if duration_ms is not None:
            try:
                entry["duration_ms"] = round(float(duration_ms), 2)
            except (ValueError, TypeError):
                pass

        error_type = getattr(record, "error_type", None)
        if error_type is None and record.exc_info and record.exc_info[0]:
            error_type = record.exc_info[0].__name__
        if error_type is not None and isinstance(error_type, str):
            # Only record the exception class name, never the message
            entry["error_type"] = error_type.split(".")[-1]

        # Phase 2D: stable extraction failure category (enum-like token only)
        error_category = getattr(record, "error_category", None)
        if isinstance(error_category, str) and _SAFE_EVENT_NAME_REGEX.match(error_category):
            entry["error_category"] = error_category

        attempts = getattr(record, "attempts", None)
        if isinstance(attempts, int) and not isinstance(attempts, bool) and 0 <= attempts <= 100:
            entry["attempts"] = attempts

        return json.dumps(entry)


def log_event(
    logger: logging.Logger,
    level: int,
    event: str,
    *,
    error_type: str | None = None,
    method: str | None = None,
    route: str | None = None,
    status_code: int | None = None,
    duration_ms: float | None = None,
    request_id: str | None = None,
) -> None:
    """
    Emits a structured log event using only allowlisted operational fields.
    Prevents arbitrary string interpolation or payload leakage.
    """
    extra: dict[str, Any] = {"event": event}
    if error_type is not None:
        extra["error_type"] = error_type
    if method is not None:
        extra["method"] = method
    if route is not None:
        extra["route"] = route
    if status_code is not None:
        extra["status_code"] = status_code
    if duration_ms is not None:
        extra["duration_ms"] = duration_ms
    if request_id is not None:
        extra["request_id"] = request_id

    logger.log(level, event, extra=extra)


class AccessLogQuerySanitizer(logging.Filter):
    """
    Ensures that any access record passed to uvicorn.access strips query parameters
    from the request target path, preventing sensitive query values from leaking.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if record.args and len(record.args) >= 3:
            args_list = list(record.args)
            full_path = args_list[2]
            if isinstance(full_path, str) and "?" in full_path:
                args_list[2] = full_path.split("?", 1)[0]
                record.args = tuple(args_list)
        return True


def harden_uvicorn_access_log() -> None:
    """
    Hardens Uvicorn access logging for clinical privacy:
    1. Disables raw Uvicorn access logging (uvicorn.access) so ClinBridge relies
       solely on its safe structured HTTP request-completion events.
    2. Attaches AccessLogQuerySanitizer to uvicorn.access as defense-in-depth,
       ensuring that even if uvicorn.access is re-enabled, query parameters cannot leak.
    3. Leaves uvicorn.error untouched for operational and startup error visibility.
    """
    uvicorn_access = logging.getLogger("uvicorn.access")
    uvicorn_access.handlers.clear()
    uvicorn_access.propagate = False
    uvicorn_access.disabled = True

    if not any(isinstance(f, AccessLogQuerySanitizer) for f in uvicorn_access.filters):
        uvicorn_access.addFilter(AccessLogQuerySanitizer())


def setup_logging(level: int = logging.INFO) -> logging.Logger:
    """
    Configures structured JSON logging for the ClinBridge application logger
    and hardens server access logging against query string leaks.
    Guaranteed idempotent to prevent duplicate handlers.
    """
    harden_uvicorn_access_log()

    logger = logging.getLogger(CLINBRIDGE_LOGGER_NAME)
    for handler in logger.handlers:
        if getattr(handler, "_clinbridge_structured", False):
            return logger

    handler = logging.StreamHandler(sys.stdout)
    handler._clinbridge_structured = True  # type: ignore[attr-defined]
    handler.setFormatter(StructuredJsonFormatter())
    logger.addHandler(handler)
    logger.setLevel(level)
    logger.propagate = False
    return logger


class ObservabilityMiddleware:
    """
    Pure ASGI middleware for correlation IDs and privacy-safe request observability.
    - Extracts/validates incoming X-Request-ID or creates a new UUID4.
    - Sets ContextVar and guarantees reset in finally.
    - Injects X-Request-ID into response headers.
    - Emits structured http_request_completed or http_request_failed events.
    - Prevents raw payloads, headers, or exception dumps from entering logs.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.logger = logging.getLogger(f"{CLINBRIDGE_LOGGER_NAME}.http")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        incoming_id = headers.get("x-request-id")
        if incoming_id and is_safe_request_id(incoming_id):
            request_id = incoming_id.strip()
        else:
            request_id = generate_request_id()

        token = set_request_id(request_id)
        start_time = time.perf_counter()
        method = scope.get("method", "UNKNOWN")
        path = scope.get("path", "")
        status_code = 500
        response_started = False

        if "state" not in scope or scope["state"] is None:
            scope["state"] = {}
        scope["state"]["request_id"] = request_id

        async def send_wrapper(message: dict) -> None:
            nonlocal status_code, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status_code = message.get("status", 500)
                mutable_headers = MutableHeaders(scope=message)
                mutable_headers["X-Request-ID"] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception as exc:
            duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
            error_type = type(exc).__name__
            log_event(
                self.logger,
                logging.ERROR,
                event="application_error",
                error_type=error_type,
                request_id=request_id,
                method=method,
                route=path,
                status_code=500,
                duration_ms=duration_ms,
            )
            log_event(
                self.logger,
                logging.ERROR,
                event="http_request_failed",
                error_type=error_type,
                request_id=request_id,
                method=method,
                route=path,
                status_code=500,
                duration_ms=duration_ms,
            )
            if not response_started:
                body = json.dumps({"detail": "Internal server error"}).encode("utf-8")
                await send({
                    "type": "http.response.start",
                    "status": 500,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode("utf-8")),
                        (b"x-request-id", request_id.encode("ascii")),
                    ],
                })
                await send({
                    "type": "http.response.body",
                    "body": body,
                })
            return
        finally:
            reset_request_id(token)

        duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
        state = scope.get("state", {})
        state_error_type = state.get("error_type") if isinstance(state, dict) else None

        if status_code < 400:
            log_event(
                self.logger,
                logging.INFO,
                event="http_request_completed",
                request_id=request_id,
                method=method,
                route=path,
                status_code=status_code,
                duration_ms=duration_ms,
            )
        else:
            log_event(
                self.logger,
                logging.WARNING if status_code < 500 else logging.ERROR,
                event="http_request_failed",
                error_type=state_error_type,
                request_id=request_id,
                method=method,
                route=path,
                status_code=status_code,
                duration_ms=duration_ms,
            )
