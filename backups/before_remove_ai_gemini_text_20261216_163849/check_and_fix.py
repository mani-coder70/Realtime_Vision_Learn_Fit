"""One-click diagnostic and safe auto-repair tool for Realtime-Vision Learn Fit (CSE-2261).

Designed to be launched by CHECK_AND_FIX.bat (or directly via Python).
Checks Python, required packages, .env, GEMINI_API_KEY presence (masked),
internet connectivity, configured Gemini model availability, live Gemini API
connection, YouTube analysis (metadata + captions + offline self-check), and
SQLite database health. Creates a timestamped backup before any local repair
and never exposes API keys or deletes user data/history.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import datetime
import importlib
import importlib.metadata as importlib_metadata
import os
from pathlib import Path
import platform
import re
import shutil
import sqlite3
import subprocess
import sys
from typing import Any, Callable
import urllib.error
import urllib.request


PACKAGE_IMPORT_MAP: dict[str, str] = {
    "Flask": "flask",
    "youtube-transcript-api": "youtube_transcript_api",
    "python-dotenv": "dotenv",
    "requests": "requests",
    "google-genai": "google.genai",
    "beautifulsoup4": "bs4",
    "deep-translator": "deep_translator",
    "SpeechRecognition": "speech_recognition",
    "imageio-ffmpeg": "imageio_ffmpeg",
}

DEPRECATED_MODELS_FALLBACK = {"gemini-2.5-flash", "gemini-2.0-flash", "gemini-1.5-flash"}
PLACEHOLDER_KEY_VALUES = {
    "",
    "your_gemini_api_key_here",
    "your_actual_key_here",
    "YOUR_API_KEY",
    "your_key_here",
}
BACKUP_EXCLUDE_DIRS = {".venv", "venv", "backups", "portable_bundle", "__pycache__", ".pytest_cache"}
SECRET_TOKEN_PATTERNS = (
    re.compile(r"AIza[0-9A-Za-z_-]{16,}"),
    re.compile(r"AQ\.[0-9A-Za-z._-]{16,}"),
    re.compile(r"ya29\.[0-9A-Za-z._-]{16,}"),
    re.compile(r"(?i)(key=)[^\s&\"']+"),
)


@dataclass
class CheckResult:
    """Represents the outcome of one diagnostic/repair step."""

    name: str
    status: str  # PASS | FIXED | WARN | FAIL
    summary: str
    details: list[str] = field(default_factory=list)
    action_required: str = ""


def _read_env_pairs(env_path: Path) -> dict[str, str]:
    """Read key=value entries from a .env file without mutating os.environ."""
    pairs: dict[str, str] = {}
    if not env_path.exists():
        return pairs
    for raw_line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        key, val = line.split("=", 1)
        val = val.strip().strip('"').strip("'")
        pairs[key.strip()] = val
    return pairs


def collect_known_secrets(base_dir: Path) -> list[str]:
    """Collect any configured API keys in .env or environment so they can always be masked."""
    secrets_found: list[str] = []
    env_pairs = _read_env_pairs(base_dir / ".env")
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        for candidate in (env_pairs.get(name, ""), os.environ.get(name, "")):
            cleaned = candidate.strip()
            if cleaned and cleaned not in PLACEHOLDER_KEY_VALUES and len(cleaned) >= 8:
                if cleaned not in secrets_found:
                    secrets_found.append(cleaned)
    return secrets_found


def mask_secrets(text: str, extra_secrets: list[str] | None = None) -> str:
    """Redact API keys and auth tokens from any terminal or report string."""
    cleaned = str(text or "")
    for secret in extra_secrets or []:
        if secret:
            cleaned = cleaned.replace(secret, "[REDACTED_API_KEY]")
    for idx, pattern in enumerate(SECRET_TOKEN_PATTERNS):
        if idx == 3:
            cleaned = pattern.sub(r"\1[REDACTED_API_KEY]", cleaned)
        else:
            cleaned = pattern.sub("[REDACTED_API_KEY]", cleaned)
    return cleaned


def create_repair_backup(base_dir: Path, label: str = "auto_repair") -> Path:
    """Copy project source, config, .env, and SQLite data into backups/ before repairing."""
    backups_root = base_dir / "backups"
    backups_root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = backups_root / f"{label}_{stamp}"
    suffix = 1
    while dest.exists():
        dest = backups_root / f"{label}_{stamp}_{suffix}"
        suffix += 1

    def _ignore(_folder: str, names: list[str]) -> list[str]:
        return [n for n in names if n in BACKUP_EXCLUDE_DIRS]

    shutil.copytree(base_dir, dest, ignore=_ignore)
    return dest


def parse_requirements(req_path: Path) -> list[str]:
    """Extract top-level distribution names from requirements.txt."""
    if not req_path.exists():
        return []
    packages: list[str] = []
    for raw_line in req_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith("-"):
            continue
        match = re.match(r"^([A-Za-z0-9._-]+)", line)
        if match:
            packages.append(match.group(1))
    return packages


def _update_env_model_only(env_path: Path, new_model: str) -> None:
    """Update only GEMINI_MODEL in .env while preserving GEMINI_API_KEY and all comments."""
    lines = env_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    out: list[str] = []
    replaced = False
    for line in lines:
        if line.strip().startswith("GEMINI_MODEL="):
            out.append(f"GEMINI_MODEL={new_model}")
            replaced = True
        else:
            out.append(line)
    if not replaced:
        if out and out[-1].strip():
            out.append("")
        out.append(f"GEMINI_MODEL={new_model}")
    env_path.write_text("\n".join(out) + "\n", encoding="utf-8")


def classify_gemini_error(message: str) -> tuple[str, str]:
    """Return a plain-English diagnosis and recommended action for a Gemini error."""
    lower = message.lower()
    if any(m in lower for m in ("api_key_invalid", "api key not valid", "401", "403", "unauthenticated", "permission_denied")):
        return (
            "Invalid, revoked, or unauthorized Gemini API key.",
            "Open Google AI Studio, create or copy a valid free-tier API key, paste it after GEMINI_API_KEY= in .env, save the file, and re-run CHECK_AND_FIX.bat. Do not enable paid billing unless intended.",
        )
    if any(m in lower for m in ("429", "resource_exhausted", "quota", "rate limit")):
        return (
            "Gemini API quota or rate limit exceeded.",
            "Wait for your free-tier quota window to reset (or review usage in Google AI Studio). Do not enable paid billing automatically. Demonstration Mode still works locally without quota.",
        )
    if any(m in lower for m in ("503", "unavailable", "high demand", "overloaded", "504", "deadline_exceeded", "timed out", "readtimeout")):
        return (
            "Google Gemini servers are temporarily overloaded or timed out.",
            "Wait 1-2 minutes and re-run CHECK_AND_FIX.bat. Your local project and Demonstration Mode still work during Google service spikes.",
        )
    if any(m in lower for m in ("404", "not_found", "not found", "no longer available", "not supported for generatecontent")):
        return (
            "The configured Gemini model is unavailable or retired for your key.",
            "Update GEMINI_MODEL in .env to a currently active model such as gemini-3.5-flash-lite and re-run CHECK_AND_FIX.bat.",
        )
    if any(m in lower for m in ("connection", "getaddrinfo", "nameresolution", "dns", "ssl", "proxy", "network")):
        return (
            "Network or SSL connection error while contacting Google Gemini API.",
            "Check Wi-Fi/internet access, VPN, or firewall rules allowing HTTPS connections to generativelanguage.googleapis.com.",
        )
    return (
        "Gemini API call failed.",
        "Review diagnostic_report.txt for the sanitized error detail, check your key in Google AI Studio, or use Demonstration Mode for offline demos.",
    )


def check_python_runtime(base_dir: Path) -> CheckResult:
    """Check Python version and whether virtual environment python is active."""
    ver = platform.python_version()
    ver_tuple = sys.version_info[:2]
    venv_python = base_dir / ".venv" / "Scripts" / "python.exe"
    exe_resolved = Path(sys.executable).resolve()
    details = [
        f"Python version: {ver}",
        f"Executable: {exe_resolved}",
        f"Project .venv present: {'Yes' if venv_python.exists() else 'No'}",
    ]
    if ver_tuple < (3, 10):
        return CheckResult(
            name="1. Python Installation",
            status="FAIL",
            summary=f"Python {ver} is older than recommended 3.10+.",
            details=details,
            action_required="Install Python 3.11+ or 3.15 from python.org (check 'Add Python to PATH') and run install.bat.",
        )
    return CheckResult(
        name="1. Python Installation",
        status="PASS",
        summary=f"Python {ver} is installed and running.",
        details=details,
    )


def check_and_repair_packages(
    base_dir: Path,
    ensure_backup: Callable[[], Path],
    pip_runner: Callable[[list[str]], tuple[int, str]] | None = None,
    version_lookup: Callable[[str], str] | None = None,
) -> CheckResult:
    """Verify requirements.txt packages; install missing packages after backing up."""
    req_path = base_dir / "requirements.txt"
    required = parse_requirements(req_path)
    if not required:
        return CheckResult(
            name="2. Required Python Packages",
            status="FAIL",
            summary="requirements.txt is missing or empty.",
            action_required="Restore requirements.txt from backups/ and re-run CHECK_AND_FIX.bat.",
        )

    get_version = version_lookup or importlib_metadata.version

    def _find_missing() -> tuple[list[str], list[str]]:
        missing_pkgs: list[str] = []
        installed_info: list[str] = []
        for pkg in required:
            try:
                ver = get_version(pkg)
                mod_name = PACKAGE_IMPORT_MAP.get(pkg)
                if mod_name and version_lookup is None:
                    importlib.import_module(mod_name)
                installed_info.append(f"{pkg}=={ver}")
            except Exception:
                missing_pkgs.append(pkg)
        return missing_pkgs, installed_info

    missing_before, installed_before = _find_missing()
    if not missing_before:
        return CheckResult(
            name="2. Required Python Packages",
            status="PASS",
            summary=f"All {len(required)} required packages are installed and importable.",
            details=[", ".join(installed_before)],
        )

    backup_dir = ensure_backup()
    cmd = [sys.executable, "-m", "pip", "install", "-r", str(req_path)]
    if pip_runner is not None:
        code, output = pip_runner(cmd)
    else:
        proc = subprocess.run(cmd, cwd=str(base_dir), capture_output=True, text=True, timeout=240)
        code = proc.returncode
        output = (proc.stdout or "") + "\n" + (proc.stderr or "")

    importlib.invalidate_caches()
    missing_after, installed_after = _find_missing()
    if code == 0 and not missing_after:
        return CheckResult(
            name="2. Required Python Packages",
            status="FIXED",
            summary=f"Installed missing packages: {', '.join(missing_before)}.",
            details=[
                f"Backup created before repair: {backup_dir}",
                f"Verified packages: {', '.join(installed_after)}",
            ],
        )

    last_lines = " | ".join([ln.strip() for ln in output.splitlines() if ln.strip()][-4:])
    still_missing = ", ".join(missing_after) if missing_after else ", ".join(missing_before)
    return CheckResult(
        name="2. Required Python Packages",
        status="FAIL",
        summary=f"Missing/uninstalled packages could not be repaired automatically: {still_missing}.",
        details=[
            f"Backup created at: {backup_dir}",
            f"pip exit code: {code}",
            f"pip output tail: {last_lines}" if last_lines else "No pip output captured.",
        ],
        action_required="Check your internet connection and run install.bat, or inspect pip errors above.",
    )


def check_and_repair_env_file(base_dir: Path, ensure_backup: Callable[[], Path]) -> CheckResult:
    """Ensure .env exists (created safely from .env.example if missing; never overwrites)."""
    env_path = base_dir / ".env"
    example_path = base_dir / ".env.example"
    if env_path.exists():
        return CheckResult(
            name="3. Environment File (.env)",
            status="PASS",
            summary=f".env exists at {env_path}.",
        )
    if example_path.exists():
        backup_dir = ensure_backup()
        shutil.copy2(example_path, env_path)
        return CheckResult(
            name="3. Environment File (.env)",
            status="FIXED",
            summary="Created missing .env safely from .env.example.",
            details=[
                f"Backup created before creating .env: {backup_dir}",
                "Demonstration Mode works immediately. Add GEMINI_API_KEY in .env if you want Gemini AI Mode.",
            ],
        )
    return CheckResult(
        name="3. Environment File (.env)",
        status="FAIL",
        summary="Both .env and .env.example are missing.",
        action_required="Restore .env or .env.example from backups/ before running the app.",
    )


def check_gemini_key_status(base_dir: Path) -> tuple[CheckResult, bool]:
    """Check whether GEMINI_API_KEY is configured without displaying any part of the key."""
    env_pairs = _read_env_pairs(base_dir / ".env")
    key_val = (
        env_pairs.get("GEMINI_API_KEY", "").strip()
        or env_pairs.get("GOOGLE_API_KEY", "").strip()
        or os.environ.get("GEMINI_API_KEY", "").strip()
        or os.environ.get("GOOGLE_API_KEY", "").strip()
    )
    if not key_val or key_val in PLACEHOLDER_KEY_VALUES:
        return (
            CheckResult(
                name="4. GEMINI_API_KEY Configuration",
                status="WARN",
                summary="GEMINI_API_KEY is not configured yet (empty or placeholder).",
                details=[
                    "API key value was NOT displayed for security.",
                    "Demonstration Mode (free local engine) works without any API key.",
                ],
                action_required="To enable Gemini AI Mode, open .env in Notepad and paste your free Google AI Studio key after GEMINI_API_KEY= (never share it).",
            ),
            False,
        )
    return (
        CheckResult(
            name="4. GEMINI_API_KEY Configuration",
            status="PASS",
            summary=f"GEMINI_API_KEY is configured (value hidden for security, length={len(key_val)} chars).",
            details=["API key read securely from configuration and masked in all output/logs."],
        ),
        True,
    )


def check_and_repair_sqlite(base_dir: Path, db_path_override: Path | None = None) -> CheckResult:
    """Check SQLite DB directory, schema initialization (non-destructive), and integrity."""
    import database

    target_db = db_path_override or database.DB_PATH
    created_dir = not target_db.parent.exists()
    db_existed = target_db.exists()
    try:
        database.init_db(db_path=target_db)
        with database._connect(db_path=target_db) as conn:
            integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
            count_row = conn.execute("SELECT COUNT(*) FROM summaries").fetchone()
            total_rows = int(count_row[0]) if count_row else 0
        if str(integrity).lower() != "ok":
            return CheckResult(
                name="5. SQLite Database Connectivity",
                status="FAIL",
                summary=f"SQLite integrity_check returned '{integrity}' on {target_db}.",
                action_required="Do not overwrite your DB. Copy a clean backup from backups/ if data/summaries.db is corrupted.",
            )
        status = "FIXED" if (created_dir or not db_existed) else "PASS"
        summary = (
            f"Initialized SQLite database at {target_db} (0 saved records)."
            if status == "FIXED"
            else f"SQLite connected cleanly ({total_rows} preserved history record(s), integrity ok)."
        )
        return CheckResult(
            name="5. SQLite Database Connectivity",
            status=status,
            summary=summary,
            details=[
                f"Database file: {target_db}",
                f"SQLite version: {sqlite3.sqlite_version}",
                f"Preserved history count: {total_rows}",
            ],
        )
    except Exception as exc:
        return CheckResult(
            name="5. SQLite Database Connectivity",
            status="FAIL",
            summary=f"SQLite check failed: {exc}",
            action_required="Ensure nothing is locking data/summaries.db (e.g., close another running copy of app.py) and re-run.",
        )


def check_internet_connectivity(timeout_sec: float = 8.0) -> tuple[CheckResult, bool]:
    """Check outbound HTTPS internet access without bypassing restrictions."""
    probe_urls = (
        "https://www.google.com/generate_204",
        "https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v=ER9SspLe4Hg&format=json",
    )
    errors: list[str] = []
    for url in probe_urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Realtime-Vision-Learn-Fit-Check/1.0"})
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                code = getattr(resp, "status", 200)
                if 200 <= int(code) < 400:
                    return (
                        CheckResult(
                            name="6. Internet Connectivity",
                            status="PASS",
                            summary="Internet connectivity verified over HTTPS.",
                            details=[f"Reachable endpoint checked ({code})."],
                        ),
                        True,
                    )
        except Exception as exc:
            errors.append(f"{url}: {exc}")
    return (
        CheckResult(
            name="6. Internet Connectivity",
            status="FAIL",
            summary="No active internet connection detected (or HTTPS requests blocked).",
            details=errors,
            action_required="Connect to Wi-Fi/internet and check firewall/proxy settings. Offline Demonstration Mode still works locally.",
        ),
        False,
    )


def check_gemini_model_and_api(
    base_dir: Path,
    key_configured: bool,
    internet_ok: bool,
    ensure_backup: Callable[[], Path],
    skip_network: bool = False,
) -> CheckResult:
    """Verify configured Gemini model (upgrading known-deprecated names) and test live text API."""
    import config
    import summarizer

    env_path = base_dir / ".env"
    env_pairs = _read_env_pairs(env_path)
    raw_model = env_pairs.get("GEMINI_MODEL", "").strip()
    repaired_notes: list[str] = []

    if env_path.exists() and (not raw_model or config.is_deprecated_gemini_model(raw_model)):
        backup_dir = ensure_backup()
        _update_env_model_only(env_path, config.DEFAULT_GEMINI_MODEL)
        os.environ["GEMINI_MODEL"] = config.DEFAULT_GEMINI_MODEL
        repaired_notes.append(
            f"Upgraded .env GEMINI_MODEL from '{raw_model or '(empty)'}' to '{config.DEFAULT_GEMINI_MODEL}' (backup: {backup_dir})."
        )
        raw_model = config.DEFAULT_GEMINI_MODEL

    env_model_or_default = raw_model or os.environ.get("GEMINI_MODEL", "").strip() or config.DEFAULT_GEMINI_MODEL
    if config.is_deprecated_gemini_model(env_model_or_default):
        active_config_model = config.DEFAULT_GEMINI_MODEL
    else:
        active_config_model = env_model_or_default

    if not key_configured:
        return CheckResult(
            name="7. Gemini Model & Live API Connection",
            status="FIXED" if repaired_notes else "WARN",
            summary=(
                f"Configured model set to '{active_config_model}'. Live API test skipped because GEMINI_API_KEY is not set."
                if repaired_notes
                else f"Live API test skipped because GEMINI_API_KEY is not configured (model setting: {active_config_model})."
            ),
            details=repaired_notes,
            action_required="Add GEMINI_API_KEY in .env when ready to test live Gemini AI Mode.",
        )

    if skip_network:
        return CheckResult(
            name="7. Gemini Model & Live API Connection",
            status="FIXED" if repaired_notes else "WARN",
            summary=f"Configured model is '{active_config_model}'. Live API probe skipped (--skip-network).",
            details=repaired_notes,
        )

    if not internet_ok:
        return CheckResult(
            name="7. Gemini Model & Live API Connection",
            status="FAIL",
            summary="Cannot test Gemini API because internet connectivity check failed.",
            details=repaired_notes,
            action_required="Connect to the internet and re-run CHECK_AND_FIX.bat.",
        )

    api_key = (
        env_pairs.get("GEMINI_API_KEY", "").strip()
        or env_pairs.get("GOOGLE_API_KEY", "").strip()
        or config.get_gemini_api_key()
    )
    discovered_models: list[str] = []
    model_listing_note = ""
    try:
        client = summarizer._create_genai_client(api_key, timeout_ms=20000)
        discovered_models = summarizer._discover_available_gemini_models(client)
        if discovered_models:
            if active_config_model in discovered_models:
                model_listing_note = (
                    f"Configured model '{active_config_model}' is listed as available ({len(discovered_models)} active models detected)."
                )
            else:
                replacement = next(
                    (m for m in config.RECOMMENDED_GEMINI_MODELS if m in discovered_models),
                    discovered_models[0],
                )
                if env_path.exists():
                    backup_dir = ensure_backup()
                    _update_env_model_only(env_path, replacement)
                    os.environ["GEMINI_MODEL"] = replacement
                    repaired_notes.append(
                        f"Configured model '{active_config_model}' was not in Google's active list; switched .env to '{replacement}' (backup: {backup_dir})."
                    )
                    active_config_model = replacement
                model_listing_note = f"Switched to verified available model '{active_config_model}'."
    except Exception as exc:
        safe_exc = summarizer._sanitize_error(exc, api_key)
        model_listing_note = f"Model discovery note: {safe_exc}"

    try:
        live_res = summarizer.test_gemini_text_connection(api_key=api_key, model_name=active_config_model)
        model_used = str(live_res.get("model_used") or active_config_model)
        if env_path.exists() and model_used and model_used != active_config_model:
            backup_dir = ensure_backup()
            _update_env_model_only(env_path, model_used)
            os.environ["GEMINI_MODEL"] = model_used
            repaired_notes.append(
                f"Primary model '{active_config_model}' failed over to '{model_used}'; saved '{model_used}' in .env (backup: {backup_dir})."
            )
        details = repaired_notes + ([model_listing_note] if model_listing_note else [])
        details.append(f"Live Gemini JSON text check succeeded with model '{model_used}'.")
        return CheckResult(
            name="7. Gemini Model & Live API Connection",
            status="FIXED" if repaired_notes else "PASS",
            summary=f"Gemini API is working (active model: {model_used}).",
            details=details,
        )
    except Exception as exc:
        safe_err = summarizer._sanitize_error(exc, api_key)
        diagnosis, action = classify_gemini_error(safe_err)
        details = repaired_notes + ([model_listing_note] if model_listing_note else []) + [f"Sanitized error: {safe_err}"]
        return CheckResult(
            name="7. Gemini Model & Live API Connection",
            status="FAIL",
            summary=diagnosis,
            details=details,
            action_required=action,
        )


def check_youtube_feature(internet_ok: bool, skip_network: bool = False) -> CheckResult:
    """Verify YouTube URL parsing, offline demo path, and (when online) metadata & caption extraction."""
    import summarizer
    import youtube_service

    # 1. Local non-network verification (parser + offline demo summarizer)
    try:
        parsed_id = youtube_service.extract_video_id("https://youtu.be/U8_8fTODn5g")
        if parsed_id != "U8_8fTODn5g":
            raise RuntimeError(f"Unexpected parsed video id: {parsed_id}")
        sample = youtube_service.get_sample_demo("hr-onboarding")
        sample_summary = summarizer.summarize_demo_extractive(
            sample,
            summary_style="executive",
            output_language="en",
        )
        if not sample_summary.get("executive_summary"):
            raise RuntimeError("Offline Demonstration Mode returned an empty summary.")
    except Exception as exc:
        return CheckResult(
            name="8. YouTube Analysis Engine",
            status="FAIL",
            summary=f"Local YouTube parser / demo engine self-check failed: {exc}",
            action_required="Restore youtube_service.py / summarizer.py from backups/ or re-run tests.",
        )

    if skip_network or not internet_ok:
        return CheckResult(
            name="8. YouTube Analysis Engine",
            status="WARN" if not skip_network else "PASS",
            summary=(
                "Local YouTube parser and offline Demonstration Mode passed (--skip-network)."
                if skip_network
                else "Local URL parser and Demonstration Mode work; live YouTube check skipped (offline)."
            ),
            details=["Offline HR sample demo summarized successfully."],
            action_required="" if skip_network else "Connect to internet to verify live YouTube metadata and caption retrieval.",
        )

    # 2. Live YouTube verification (respects YouTube rules; never bypasses restrictions)
    sample_live_url = "https://www.youtube.com/watch?v=ER9SspLe4Hg"
    try:
        meta = youtube_service.fetch_video_metadata("ER9SspLe4Hg")
        transcript = youtube_service.fetch_youtube_transcript(sample_live_url)
        seg_count = len(transcript.get("segments") or [])
        return CheckResult(
            name="8. YouTube Analysis Engine",
            status="PASS",
            summary=f"Live YouTube metadata & caption extraction passed ({seg_count} segments extracted).",
            details=[
                f"Metadata title verified: {meta.get('title')}",
                f"Channel: {meta.get('author_name')}",
                f"Caption language detected: {transcript.get('transcript_language')}",
                "Local Demonstration Mode self-check also passed.",
            ],
        )
    except Exception as exc:
        return CheckResult(
            name="8. YouTube Analysis Engine",
            status="FAIL",
            summary=f"Live YouTube extraction failed: {exc}",
            details=["Local URL parser & Demonstration Mode passed, but live YouTube access returned an error."],
            action_required="Ensure YouTube is reachable from your network (no restrictive firewall/VPN block) and retry.",
        )


def format_report(
    base_dir: Path,
    results: list[CheckResult],
    backup_dir: Path | None,
    secrets_to_mask: list[str],
) -> str:
    """Format a plain-English sanitized diagnostic report."""
    counts = {"PASS": 0, "FIXED": 0, "WARN": 0, "FAIL": 0}
    for r in results:
        counts[r.status] = counts.get(r.status, 0) + 1

    if counts["FAIL"] > 0:
        overall = "ACTION REQUIRED (Some checks failed — see recommendations below)"
    elif counts["WARN"] > 0:
        overall = "READY WITH NOTES (Core app works; optional items noted below)"
    else:
        overall = "ALL CHECKS PASSED — READY FOR PRESENTATION"

    lines = [
        "============================================================================",
        " Realtime-Vision Learn Fit for Human Resources (CSE-2261)",
        " Diagnostic & Auto-Repair Report",
        "============================================================================",
        f"Generated At   : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"Project Folder : {base_dir}",
        f"Operating Sys  : {platform.system()} {platform.release()}",
        f"Overall Status : {overall}",
        f"Summary Counts : PASS={counts['PASS']}, FIXED={counts['FIXED']}, WARN={counts['WARN']}, FAIL={counts['FAIL']}",
        f"Repair Backup  : {backup_dir if backup_dir else 'None needed (no files modified)'}",
        "API Key Safety : GEMINI_API_KEY is never written to this report.",
        "",
        "----------------------------------------------------------------------------",
        " DETAILED CHECK RESULTS",
        "----------------------------------------------------------------------------",
    ]
    for r in results:
        lines.append(f"[{r.status}] {r.name}: {r.summary}")
        for d in r.details:
            lines.append(f"       - {d}")
        if r.action_required:
            lines.append(f"       -> What to do: {r.action_required}")
        lines.append("")

    actions = [r for r in results if r.action_required]
    lines.append("----------------------------------------------------------------------------")
    lines.append(" NEXT STEPS")
    lines.append("----------------------------------------------------------------------------")
    if actions:
        for idx, r in enumerate(actions, 1):
            lines.append(f"{idx}. ({r.name}) {r.action_required}")
    else:
        lines.append("Everything looks healthy. Double-click run.bat to start the website.")
    lines.append("")

    raw_report = "\n".join(lines)
    return mask_secrets(raw_report, secrets_to_mask)


def run_diagnostics(
    base_dir: Path,
    skip_network: bool = False,
    venv_repaired: bool = False,
    db_path_override: Path | None = None,
    pip_runner: Callable[[list[str]], tuple[int, str]] | None = None,
    version_lookup: Callable[[str], str] | None = None,
    report_path: Path | None = None,
) -> tuple[int, list[CheckResult], Path | None]:
    """Run all diagnostic checks and safe local repairs; write diagnostic_report.txt."""
    base_dir = base_dir.resolve()
    if str(base_dir) not in sys.path:
        sys.path.insert(0, str(base_dir))

    known_secrets = collect_known_secrets(base_dir)
    backup_holder: list[Path | None] = [None]

    def _ensure_backup() -> Path:
        if backup_holder[0] is None:
            backup_holder[0] = create_repair_backup(base_dir)
        return backup_holder[0]

    results: list[CheckResult] = []
    if venv_repaired:
        results.append(
            CheckResult(
                name="0. Virtual Environment (.venv)",
                status="FIXED",
                summary="Created or repaired .venv using system Python.",
                details=["A backup was saved before recreating .venv."],
            )
        )

    results.append(check_python_runtime(base_dir))
    pkg_result = check_and_repair_packages(
        base_dir=base_dir,
        ensure_backup=_ensure_backup,
        pip_runner=pip_runner,
        version_lookup=version_lookup,
    )
    results.append(pkg_result)
    results.append(check_and_repair_env_file(base_dir, ensure_backup=_ensure_backup))

    key_result, key_configured = check_gemini_key_status(base_dir)
    results.append(key_result)

    # Refresh known secrets in case .env was just created/loaded
    known_secrets = list(dict.fromkeys(known_secrets + collect_known_secrets(base_dir)))

    if pkg_result.status == "FAIL":
        results.append(
            CheckResult(
                name="5. SQLite Database Connectivity",
                status="WARN",
                summary="Skipped full module database check while required packages are still missing.",
                action_required="Fix package installation first (run install.bat with internet), then re-run CHECK_AND_FIX.bat.",
            )
        )
    else:
        results.append(check_and_repair_sqlite(base_dir, db_path_override=db_path_override))

    if skip_network:
        internet_result = CheckResult(
            name="6. Internet Connectivity",
            status="WARN",
            summary="Skipped live internet probe (--skip-network).",
        )
        internet_ok = False
    else:
        internet_result, internet_ok = check_internet_connectivity()
    results.append(internet_result)

    if pkg_result.status == "FAIL":
        results.append(
            CheckResult(
                name="7. Gemini Model & Live API Connection",
                status="FAIL",
                summary="Cannot check Gemini API while google-genai or dependencies are missing.",
                action_required="Install missing packages from requirements.txt first.",
            )
        )
        results.append(
            CheckResult(
                name="8. YouTube Analysis Engine",
                status="FAIL",
                summary="Cannot test YouTube analysis while dependencies are missing.",
                action_required="Install missing packages from requirements.txt first.",
            )
        )
    else:
        results.append(
            check_gemini_model_and_api(
                base_dir=base_dir,
                key_configured=key_configured,
                internet_ok=internet_ok,
                ensure_backup=_ensure_backup,
                skip_network=skip_network,
            )
        )
        results.append(check_youtube_feature(internet_ok=internet_ok, skip_network=skip_network))

    report_text = format_report(
        base_dir=base_dir,
        results=results,
        backup_dir=backup_holder[0],
        secrets_to_mask=known_secrets,
    )
    target_report = report_path or (base_dir / "diagnostic_report.txt")
    target_report.write_text(report_text, encoding="utf-8")

    has_failures = any(r.status == "FAIL" for r in results)
    return (1 if has_failures else 0), results, target_report


def export_portable_clean_bundle(base_dir: Path, destination_root: Path | None = None) -> Path:
    """Create a clean key-free project copy ready to move to another Windows laptop."""
    base_dir = base_dir.resolve()
    target_parent = destination_root or (base_dir / "portable_bundle")
    target = target_parent / base_dir.name
    if target.exists():
        shutil.rmtree(target)
    target.parent.mkdir(parents=True, exist_ok=True)

    exclude_exact = {
        ".venv",
        "venv",
        "backups",
        "portable_bundle",
        "__pycache__",
        ".pytest_cache",
        ".git",
        ".env",
        "diagnostic_report.txt",
    }

    def _ignore(folder: str, names: list[str]) -> list[str]:
        ignored: list[str] = []
        rel_folder = Path(folder).resolve()
        for name in names:
            if name in exclude_exact or name.endswith((".pyc", ".pyo")):
                ignored.append(name)
            elif rel_folder == (base_dir / "data") and name.endswith((".db", ".db-journal", ".db-wal")):
                ignored.append(name)
        return ignored

    shutil.copytree(base_dir, target, ignore=_ignore)
    # Create fresh data directory and blank .env template so friend starts cleanly
    (target / "data").mkdir(parents=True, exist_ok=True)
    env_example = target / ".env.example"
    if env_example.exists():
        shutil.copy2(env_example, target / ".env")
    return target


def run_startup_preflight(base_dir: Path, skip_app_smoke: bool = False) -> tuple[int, list[CheckResult]]:
    """Fast local preflight for START_PROJECT.bat (Python, packages, .env, SQLite, app health)."""
    base_dir = base_dir.resolve()
    if str(base_dir) not in sys.path:
        sys.path.insert(0, str(base_dir))

    known_secrets = collect_known_secrets(base_dir)
    backup_holder: list[Path | None] = [None]

    def _ensure_backup() -> Path:
        if backup_holder[0] is None:
            backup_holder[0] = create_repair_backup(base_dir, label="auto_repair_startup")
        return backup_holder[0]

    results: list[CheckResult] = [
        check_python_runtime(base_dir),
        check_and_repair_packages(base_dir=base_dir, ensure_backup=_ensure_backup),
        check_and_repair_env_file(base_dir=base_dir, ensure_backup=_ensure_backup),
    ]
    key_res, _ = check_gemini_key_status(base_dir)
    results.append(key_res)

    if any(r.status == "FAIL" for r in results[:2]):
        for r in results:
            print(mask_secrets(f"[{r.status}] {r.name}: {r.summary}", known_secrets))
        return 1, results

    results.append(check_and_repair_sqlite(base_dir))
    if not skip_app_smoke:
        try:
            from app import create_app

            flask_app = create_app()
            resp = flask_app.test_client().get("/api/health")
            if resp.status_code != 200:
                raise RuntimeError(f"/api/health returned {resp.status_code}")
            results.append(
                CheckResult(
                    name="6. Flask Application Readiness",
                    status="PASS",
                    summary="Flask app loaded and /api/health returned 200 OK.",
                )
            )
        except Exception as exc:
            results.append(
                CheckResult(
                    name="6. Flask Application Readiness",
                    status="FAIL",
                    summary=f"Flask startup check failed: {exc}",
                    action_required="Run FIX_PROJECT.bat to diagnose and repair configuration.",
                )
            )

    for r in results:
        print(mask_secrets(f"[{r.status}] {r.name}: {r.summary}", known_secrets))
        if r.action_required:
            print(mask_secrets(f"       -> Note: {r.action_required}", known_secrets))

    failed = any(r.status == "FAIL" for r in results)
    return (1 if failed else 0), results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Diagnostic and safe repair tool for CSE-2261.")
    parser.add_argument("--skip-network", action="store_true", help="Skip live internet/API/YouTube network tests.")
    parser.add_argument("--venv-repaired", action="store_true", help="Indicate launcher already repaired .venv.")
    parser.add_argument("--prepare-only", action="store_true", help="Run fast startup preflight for START_PROJECT.bat.")
    parser.add_argument("--export-clean", action="store_true", help="Export key-free portable bundle to portable_bundle/.")
    args = parser.parse_args(argv)

    base_dir = Path(__file__).resolve().parent
    if args.export_clean:
        exported = export_portable_clean_bundle(base_dir)
        print(f"Created clean portable bundle (no personal API key or DB history) at:\n  {exported}")
        return 0
    if args.prepare_only:
        code, _res = run_startup_preflight(base_dir)
        return code

    exit_code, _results, report_file = run_diagnostics(
        base_dir=base_dir,
        skip_network=args.skip_network,
        venv_repaired=args.venv_repaired,
    )
    print(report_file.read_text(encoding="utf-8"))
    print(f"Saved diagnostic report to: {report_file}")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
