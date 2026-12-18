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

DEFAULT_GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
PORT = int(os.environ.get("PORT", "5000"))
HOST = os.environ.get("HOST", "127.0.0.1")
SECRET_KEY = os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32)

PLACEHOLDER_KEYS = {"", "your_gemini_api_key_here", "your_actual_key_here", "YOUR_API_KEY"}


def get_gemini_api_key() -> str:
    """Return the configured Gemini API key from environment or .env, or empty string."""
    env_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if env_key and env_key not in PLACEHOLDER_KEYS:
        return env_key

    # Re-read .env directly so editing .env works immediately even if .env initially had GEMINI_API_KEY=.
    if ENV_PATH.exists():
        file_values = dotenv_values(ENV_PATH)
        file_key = str(file_values.get("GEMINI_API_KEY") or "").strip()
        if file_key and file_key not in PLACEHOLDER_KEYS:
            return file_key
    return ""


def get_gemini_model() -> str:
    """Return the configured Gemini model name from environment or .env."""
    env_model = os.environ.get("GEMINI_MODEL", "").strip()
    if env_model:
        return env_model
    if ENV_PATH.exists():
        file_values = dotenv_values(ENV_PATH)
        file_model = str(file_values.get("GEMINI_MODEL") or "").strip()
        if file_model:
            return file_model
    return DEFAULT_GEMINI_MODEL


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
