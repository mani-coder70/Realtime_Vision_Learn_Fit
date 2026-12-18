"""Portable configuration for Realtime-Vision Learn Fit for Human Resources."""

from __future__ import annotations

import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"

if ENV_PATH.exists():
    load_dotenv(dotenv_path=ENV_PATH, override=False)

PROJECT_NAME = "Realtime-Vision Learn Fit for Human Resources"
PROJECT_ID = "CSE-2261"

DATA_DIR = BASE_DIR / "data"
DB_PATH = Path(os.environ.get("SQLITE_DB_PATH") or (DATA_DIR / "summaries.db"))
if not DB_PATH.is_absolute():
    DB_PATH = (BASE_DIR / DB_PATH).resolve()

DEFAULT_GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
PORT = int(os.environ.get("PORT", "5000"))
HOST = os.environ.get("HOST", "127.0.0.1")
SECRET_KEY = os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32)


def get_gemini_api_key() -> str:
    """Return the configured Gemini API key from environment, or empty string."""
    # Re-read .env if the user edited it after startup without restarting.
    if ENV_PATH.exists():
        load_dotenv(dotenv_path=ENV_PATH, override=False)
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if key in {"", "your_gemini_api_key_here", "YOUR_API_KEY"}:
        return ""
    return key


def is_gemini_configured() -> bool:
    """Return True if a non-placeholder Gemini API key is present."""
    return bool(get_gemini_api_key())
