"""Configuration loading and signing-key reliability regressions."""

import os
import subprocess
import sys

import pytest
from pydantic import ValidationError

from app.config import load_settings


def test_dotenv_signing_key_is_loaded_without_overriding_process_environment(tmp_path):
    dotenv = tmp_path / ".env"
    dotenv.write_text(
        "CLINBRIDGE_ENVIRONMENT=test\nCLINBRIDGE_SECRET_KEY=dotenv-test-signing-key-that-is-long-enough\n",
        encoding="utf-8",
    )
    settings = load_settings(environ={}, env_file=dotenv)
    assert settings.secret_key.get_secret_value() == "dotenv-test-signing-key-that-is-long-enough"


def test_process_environment_overrides_dotenv_values(tmp_path):
    dotenv = tmp_path / ".env"
    dotenv.write_text(
        "CLINBRIDGE_ENVIRONMENT=test\nCLINBRIDGE_SECRET_KEY=dotenv-signing-key-value\n",
        encoding="utf-8",
    )
    settings = load_settings(
        environ={"CLINBRIDGE_ENVIRONMENT": "test", "CLINBRIDGE_SECRET_KEY": "process-signing-key-value"},
        env_file=dotenv,
    )
    assert settings.secret_key.get_secret_value() == "process-signing-key-value"


def test_staging_or_production_without_signing_secret_is_rejected(tmp_path):
    empty_env = tmp_path / "empty.env"
    empty_env.write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="CLINBRIDGE_SECRET_KEY is required"):
        load_settings(environ={"CLINBRIDGE_ENVIRONMENT": "production"}, env_file=empty_env)


@pytest.mark.parametrize(
    "environment,key,ttl",
    [
        ("prod", "long-enough-signing-secret-for-tests-012345", "28800"),
        ("production", "short", "28800"),
        ("test", "valid-test-secret", "30"),
    ],
)
def test_invalid_environment_secret_or_session_ttl_is_rejected(environment, key, ttl, tmp_path):
    empty_env = tmp_path / "empty.env"
    empty_env.write_text("", encoding="utf-8")
    with pytest.raises((ValueError, ValidationError)):
        load_settings(
            environ={
                "CLINBRIDGE_ENVIRONMENT": environment,
                "CLINBRIDGE_SECRET_KEY": key,
                "CLINBRIDGE_SESSION_TTL_SECONDS": ttl,
            },
            env_file=empty_env,
        )


def test_token_created_in_one_process_verifies_after_restart_with_same_configured_key():
    backend_dir = os.path.dirname(os.path.dirname(__file__))
    env = os.environ.copy()
    env.update(
        {
            "CLINBRIDGE_ENVIRONMENT": "test",
            "CLINBRIDGE_SECRET_KEY": "restart-test-secret-value-0123456789-abcdef",
            "CLINBRIDGE_SESSION_TTL_SECONDS": "28800",
        }
    )
    create = subprocess.run(
        [sys.executable, "-c", "from app.auth import create_token; print(create_token('restart-user', 'admin'))"],
        cwd=backend_dir,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    token = create.stdout.strip()
    verify = subprocess.run(
        [sys.executable, "-c", "import sys; from app.auth import decode_token; print(decode_token(sys.argv[1])['sub'])", token],
        cwd=backend_dir,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert verify.stdout.strip() == "restart-user"

    wrong_key_env = env | {"CLINBRIDGE_SECRET_KEY": "different-test-secret-value-012345-abcdef"}
    rejected = subprocess.run(
        [sys.executable, "-c", "import sys; from app.auth import decode_token;\ntry: decode_token(sys.argv[1]); print('unexpected')\nexcept ValueError: print('rejected')", token],
        cwd=backend_dir,
        env=wrong_key_env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert rejected.stdout.strip() == "rejected"


def test_application_import_fails_safely_for_production_without_signing_key(tmp_path):
    backend_dir = os.path.dirname(os.path.dirname(__file__))
    empty_env = tmp_path / "empty.env"
    empty_env.write_text("", encoding="utf-8")
    code = (
        "import sys; from pathlib import Path; import app.config as config; "
        "config.ENV_FILE = Path(sys.argv[1]); "
        "\ntry:\n from app.main import app; print('unexpected')"
        "\nexcept ValueError as exc:\n print('safe-startup-rejection' if 'CLINBRIDGE_SECRET_KEY is required' in str(exc) else 'unexpected-error')"
    )
    env = os.environ.copy()
    env.pop("CLINBRIDGE_SECRET_KEY", None)
    env.update({"CLINBRIDGE_ENVIRONMENT": "production", "DATABASE_URL": "sqlite:///./test-only.db"})
    result = subprocess.run(
        [sys.executable, "-c", code, str(empty_env)],
        cwd=backend_dir,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == "safe-startup-rejection"
