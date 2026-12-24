from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
# Resolve dotenv/configuration before router imports can initialize auth.
from app.config import load_settings

load_settings()

from app.api.auth import router as auth_router
from app.api.referrals import router as referrals_router
from app.api.clinics import router as clinics_router
from app.api.doctors import router as doctors_router
from app.api.patients import router as patients_router
from app.api.appointments import router as appointments_router
from app.api.demo import router as demo_router
from app import db
from app.observability import (
    setup_logging,
    ObservabilityMiddleware,
    get_request_id,
    log_event,
)

# Ensure structured logging is initialized on module load
setup_logging()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initializes the SQLite database and seeds default Pune data + demo accounts."""
    # Parse and validate again at startup so invalid deployment configuration
    # prevents the service from accepting requests. The signing key is never logged.
    load_settings()
    setup_logging()
    db.init_db()
    yield


app = FastAPI(
    title="ClinBridge API",
    description="AI-Assisted Clinical Referral & Handover Quality Layer — backend API",
    version="0.4.0",
    lifespan=lifespan,
)


def _allowed_origins() -> list[str]:
    """
    CORS origins come from the environment. ALLOWED_ORIGINS is a comma-separated
    list (e.g. "http://localhost:3000,https://staging.example.com"). Falls back
    to common local dev origins only -- never "*" -- so a forgotten env var
    fails safe (rejects unknown origins) rather than fails open.
    """
    return load_settings().allowed_origins


app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID"],
)
app.add_middleware(ObservabilityMiddleware)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    """Adds standard security headers to all responses."""
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    return response


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """
    Centralized fallback so an unexpected error never leaks a stack trace or
    internal implementation detail to the client. Emits an operational error log
    with safe fields only, and preserves correlation ID on the 500 response.
    """
    req_id = get_request_id()
    error_type = type(exc).__name__
    if hasattr(request, "state"):
        request.state.error_type = error_type
    log_event(
        logging.getLogger("clinbridge.api"),
        logging.ERROR,
        event="application_error",
        error_type=error_type,
        request_id=req_id,
        method=request.method,
        route=request.url.path,
        status_code=500,
    )
    headers = {"X-Request-ID": req_id} if req_id else {}
    return JSONResponse(status_code=500, content={"detail": "Internal server error"}, headers=headers)


app.include_router(auth_router)
app.include_router(referrals_router)
app.include_router(clinics_router)
app.include_router(doctors_router)
app.include_router(patients_router)
app.include_router(appointments_router)
app.include_router(demo_router)


@app.get("/health")
@app.get("/api/health")
def health_check():
    """Confirms the server is running and the frontend can reach it. No DB/secret detail exposed."""
    return {"status": "ok", "service": "ClinBridge"}
