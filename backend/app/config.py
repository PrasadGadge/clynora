"""Validated application configuration loaded before auth/provider modules."""

from __future__ import annotations

import os
import secrets
from pathlib import Path
from typing import Mapping

from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, SecretStr, field_validator, model_validator

BACKEND_DIR = Path(__file__).resolve().parents[1]
ENV_FILE = BACKEND_DIR / ".env"
_DEVELOPMENT_SECRET = secrets.token_hex(32)


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True)

    environment: str = "development"
    secret_key: SecretStr
    session_ttl_seconds: int = 28_800
    database_url: str = "sqlite:///./clinbridge.db"
    enable_external_llm: bool = True
    openrouter_api_key: SecretStr | None = None
    openrouter_model: str = "minimax/minimax-m3"
    openrouter_http_referer: str = "http://localhost:8000"
    openrouter_app_title: str = "ClinBridge"
    demo_password: SecretStr
    allowed_origins: list[str]

    @field_validator("environment")
    @classmethod
    def validate_environment(cls, value: str) -> str:
        value = value.strip().lower()
        if value not in {"development", "test", "staging", "production"}:
            raise ValueError("CLINBRIDGE_ENVIRONMENT must be development, test, staging, or production")
        return value

    @field_validator("session_ttl_seconds")
    @classmethod
    def validate_session_ttl(cls, value: int) -> int:
        if value < 60 or value > 2_592_000:
            raise ValueError("CLINBRIDGE_SESSION_TTL_SECONDS must be between 60 and 2592000")
        return value

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        if not value.strip().startswith("sqlite:///"):
            raise ValueError("DATABASE_URL currently supports sqlite:/// paths only")
        return value.strip()

    @field_validator("allowed_origins")
    @classmethod
    def validate_allowed_origins(cls, value: list[str]) -> list[str]:
        if not value or "*" in value:
            raise ValueError("ALLOWED_ORIGINS must contain explicit origins and cannot contain '*'")
        return value

    @model_validator(mode="after")
    def require_production_secret(self) -> "Settings":
        secret = self.secret_key.get_secret_value()
        if self.environment in {"staging", "production"} and len(secret.encode("utf-8")) < 32:
            raise ValueError("CLINBRIDGE_SECRET_KEY must contain at least 32 bytes in staging/production")
        return self


def load_settings(
    environ: Mapping[str, str] | None = None,
    env_file: Path | None = None,
) -> Settings:
    """Load settings deterministically; process environment overrides dotenv."""
    values = dict(dotenv_values(env_file or ENV_FILE)) if (env_file or ENV_FILE).exists() else {}
    values.update(dict(os.environ if environ is None else environ))

    environment = values.get("CLINBRIDGE_ENVIRONMENT", "development").strip().lower()
    configured_secret = values.get("CLINBRIDGE_SECRET_KEY", "").strip()
    if not configured_secret:
        if environment in {"staging", "production"}:
            raise ValueError("CLINBRIDGE_SECRET_KEY is required in staging/production")
        configured_secret = _DEVELOPMENT_SECRET

    enabled_value = values.get("ENABLE_EXTERNAL_LLM", "true").strip().lower()
    if enabled_value not in {"true", "false", "1", "0", "yes", "no"}:
        raise ValueError("ENABLE_EXTERNAL_LLM must be a boolean value")

    return Settings(
        environment=environment,
        secret_key=SecretStr(configured_secret),
        session_ttl_seconds=values.get("CLINBRIDGE_SESSION_TTL_SECONDS", "28800"),
        database_url=values.get("DATABASE_URL", "sqlite:///./clinbridge.db"),
        enable_external_llm=enabled_value in {"true", "1", "yes"},
        openrouter_api_key=(SecretStr(values["OPENROUTER_API_KEY"]) if values.get("OPENROUTER_API_KEY") else None),
        openrouter_model=values.get("OPENROUTER_MODEL", "minimax/minimax-m3"),
        openrouter_http_referer=values.get("OPENROUTER_HTTP_REFERER", "http://localhost:8000"),
        openrouter_app_title=values.get("OPENROUTER_APP_TITLE", "ClinBridge"),
        demo_password=SecretStr(values.get("CLINBRIDGE_DEMO_PASSWORD", "ClinBridgeDemo#2026")),
        allowed_origins=[
            origin.strip()
            for origin in values.get("ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")
            if origin.strip()
        ],
    )
