"""Portable configuration for Realtime-Vision Learn Fit Multi-Source AI Link Analyzer."""

from __future__ import annotations

import os
import secrets
from pathlib import Path

from dotenv import dotenv_values, load_dotenv

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"

if ENV_PATH.exists():
    load_dotenv(dotenv_path=ENV_PATH, override=False)

PROJECT_NAME = "Realtime-Vision Learn Fit for Human Resources"
PROJECT_ID = "CSE-2261"

DATA_DIR = BASE_DIR / "data"
UPLOAD_TEMP_DIR = DATA_DIR / "tmp_uploads"
DB_PATH = Path(os.environ.get("SQLITE_DB_PATH") or (DATA_DIR / "summaries.db"))
if not DB_PATH.is_absolute():
    DB_PATH = (BASE_DIR / DB_PATH).resolve()

DEFAULT_GEMINI_MODEL = "gemini-3.1-flash-lite"
RECOMMENDED_GEMINI_MODELS = (
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash-lite",
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-3.5-flash",
    "gemini-3-flash-preview",
)
DEPRECATED_GEMINI_MODELS = {
    "gemini-2.5-pro",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
    "gemini-1.5-flash",
    "gemini-4-argon",
}
DEPRECATED_MODEL_PREFIXES = ("gemini-1.", "gemini-2.")


def is_deprecated_gemini_model(model_name: str) -> bool:
    """Return True if a Gemini model name is retired or unsupported for new API keys."""
    clean = (model_name or "").strip().lower().removeprefix("models/")
    return bool(clean) and (
        clean in DEPRECATED_GEMINI_MODELS or clean.startswith(DEPRECATED_MODEL_PREFIXES)
    )
PORT = int(os.environ.get("PORT", "5000"))
HOST = os.environ.get("HOST", "127.0.0.1")
SECRET_KEY = os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32)

PLACEHOLDER_KEYS = {"", "your_gemini_api_key_here", "your_actual_key_here", "YOUR_API_KEY", "your_key_here"}


def get_gemini_api_key() -> str:
    """Return the configured Gemini API key from environment or .env, or empty string."""
    for env_name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        env_key = os.environ.get(env_name, "").strip()
        if env_key and env_key not in PLACEHOLDER_KEYS:
            return env_key

    # Re-read .env directly so editing .env works immediately even if .env initially had GEMINI_API_KEY=.
    if ENV_PATH.exists():
        file_values = dotenv_values(ENV_PATH)
        for env_name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
            file_key = str(file_values.get(env_name) or "").strip()
            if file_key and file_key not in PLACEHOLDER_KEYS:
                return file_key
    return ""


def get_gemini_model() -> str:
    """Return a currently supported Gemini model name from environment or .env."""
    chosen = ""
    env_model = os.environ.get("GEMINI_MODEL", "").strip()
    if env_model:
        chosen = env_model
    elif ENV_PATH.exists():
        file_values = dotenv_values(ENV_PATH)
        file_model = str(file_values.get("GEMINI_MODEL") or "").strip()
        if file_model:
            chosen = file_model
    if not chosen or is_deprecated_gemini_model(chosen):
        return DEFAULT_GEMINI_MODEL
    return chosen


def is_gemini_configured() -> bool:
    """Return True if a non-placeholder Gemini API key is present."""
    return bool(get_gemini_api_key())


def get_gemini_diagnostics() -> dict[str, object]:
    """Return safe, key-free status explaining why Gemini AI mode is active or inactive."""
    configured = is_gemini_configured()
    model = get_gemini_model()
    if configured:
        reason = f"Gemini API key detected in configuration. Ready to run {model} when selected or in Auto mode."
    elif ENV_PATH.exists():
        reason = (
            "GEMINI_API_KEY is empty in your .env file, so Demonstration Mode (Free Local Engine) is active. "
            "No paid billing is required—you can add a free-tier Google AI Studio key in .env anytime."
        )
    else:
        reason = (
            "No .env file found, so Demonstration Mode (Free Local Engine) is active. "
            "Copy .env.example to .env and add GEMINI_API_KEY if you want Gemini AI mode."
        )
    return {
        "gemini_configured": configured,
        "gemini_model": model,
        "env_file_exists": ENV_PATH.exists(),
        "status_reason": reason,
    }
