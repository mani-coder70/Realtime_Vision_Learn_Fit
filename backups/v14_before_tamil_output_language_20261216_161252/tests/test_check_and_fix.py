"""Tests for check_and_fix.py diagnostic and safe auto-repair behavior."""

from __future__ import annotations

from contextlib import closing
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import check_and_fix
import config
import database


class DiagnosticAndRepairTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.proj = Path(self.tmpdir.name)
        (self.proj / "requirements.txt").write_text(
            "Flask>=3.1.0\nrequests>=2.32.0\n",
            encoding="utf-8",
        )
        (self.proj / ".env.example").write_text(
            "GEMINI_API_KEY=\nGEMINI_MODEL=gemini-3.5-flash-lite\n",
            encoding="utf-8",
        )

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_missing_env_repaired_with_backup_and_preserves_db_history(self):
        db_file = self.proj / "data" / "summaries.db"
        database.init_db(db_path=db_file)
        with database._connect(db_path=db_file) as conn:
            conn.execute(
                """
                INSERT INTO summaries (
                    video_id, video_url, title, summary_json, transcript_text, transcript_segments_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                ("VID12345678", "https://youtu.be/VID12345678", "Existing Saved Analysis", "{}", "hi", "[]", "2026-01-01T00:00:00Z"),
            )
            conn.commit()

        report_file = self.proj / "diagnostic_report.txt"
        with patch.dict(os.environ, {"GEMINI_API_KEY": "", "GOOGLE_API_KEY": ""}):
            code, results, out_report = check_and_fix.run_diagnostics(
                base_dir=self.proj,
                skip_network=True,
                db_path_override=db_file,
                version_lookup=lambda _name: "1.0.0",
                report_path=report_file,
            )

        self.assertEqual(code, 0)
        self.assertTrue((self.proj / ".env").exists())
        self.assertTrue(out_report.exists())
        env_check = next(r for r in results if "Environment File" in r.name)
        self.assertEqual(env_check.status, "FIXED")
        sql_check = next(r for r in results if "SQLite Database" in r.name)
        self.assertEqual(sql_check.status, "PASS")
        self.assertIn("1 preserved history record", sql_check.summary)

        # Backup must exist before repair modified the directory
        backups = list((self.proj / "backups").glob("auto_repair_*"))
        self.assertEqual(len(backups), 1)
        self.assertTrue((backups[0] / "data" / "summaries.db").exists())

        # Verify database row still untouched
        with closing(sqlite3.connect(str(db_file))) as conn:
            cnt = conn.execute("SELECT COUNT(*) FROM summaries").fetchone()[0]
        self.assertEqual(cnt, 1)

    def test_deprecated_model_repaired_preserving_secret_and_never_exposing_key(self):
        fake_secret = "AQ.Ab8RTestSecretKeyDoNotExpose1234567890"
        (self.proj / ".env").write_text(
            f"GEMINI_API_KEY={fake_secret}\nGEMINI_MODEL=gemini-2.5-flash\n",
            encoding="utf-8",
        )
        db_file = self.proj / "data" / "summaries.db"
        report_file = self.proj / "diagnostic_report.txt"

        with patch.dict(os.environ, {"GEMINI_API_KEY": "", "GEMINI_MODEL": ""}):
            code, results, _ = check_and_fix.run_diagnostics(
                base_dir=self.proj,
                skip_network=True,
                db_path_override=db_file,
                version_lookup=lambda _name: "1.0.0",
                report_path=report_file,
            )

        self.assertEqual(code, 0)
        repaired_env = (self.proj / ".env").read_text(encoding="utf-8")
        self.assertIn(f"GEMINI_API_KEY={fake_secret}", repaired_env)
        self.assertIn(f"GEMINI_MODEL={config.DEFAULT_GEMINI_MODEL}", repaired_env)

        report_text = report_file.read_text(encoding="utf-8")
        self.assertNotIn(fake_secret, report_text)
        self.assertNotIn("Ab8RTestSecretKey", report_text)
        self.assertIn("value hidden for security", report_text)

        model_res = next(r for r in results if "Gemini Model" in r.name)
        self.assertEqual(model_res.status, "FIXED")

    def test_missing_package_auto_repair_success_and_honest_failure(self):
        # A. Succeeds after pip_runner installs the missing package
        state = {"installed": False}

        def lookup_success(pkg: str) -> str:
            if pkg == "Flask" and not state["installed"]:
                raise KeyError("missing")
            return "3.1.3"

        def pip_ok(_cmd: list[str]) -> tuple[int, str]:
            state["installed"] = True
            return 0, "Successfully installed Flask"

        backups_called = []
        res_ok = check_and_fix.check_and_repair_packages(
            base_dir=self.proj,
            ensure_backup=lambda: backups_called.append("backed_up") or (self.proj / "backups" / "b1"),
            pip_runner=pip_ok,
            version_lookup=lookup_success,
        )
        self.assertEqual(res_ok.status, "FIXED")
        self.assertEqual(len(backups_called), 1)

        # B. Pip failure must NEVER claim fixed
        def lookup_always_missing(pkg: str) -> str:
            if pkg == "requests":
                raise KeyError("missing")
            return "3.1.3"

        def pip_fail(_cmd: list[str]) -> tuple[int, str]:
            return 1, "ERROR: Could not find a version due to offline network"

        res_fail = check_and_fix.check_and_repair_packages(
            base_dir=self.proj,
            ensure_backup=lambda: self.proj / "backups" / "b2",
            pip_runner=pip_fail,
            version_lookup=lookup_always_missing,
        )
        self.assertEqual(res_fail.status, "FAIL")
        self.assertIn("requests", res_fail.summary)

    def test_error_classification_and_secret_masking(self):
        fake_key = "AIzaSyFakeKeyToMask1234567890ABCDEF"
        masked = check_and_fix.mask_secrets(
            f"401 API_KEY_INVALID for key={fake_key} and Bearer AQ.SecretToken1234567890123",
            extra_secrets=[fake_key],
        )
        self.assertNotIn(fake_key, masked)
        self.assertNotIn("SecretToken1234567890123", masked)

        d1, a1 = check_and_fix.classify_gemini_error("401 API_KEY_INVALID: API key not valid")
        self.assertIn("Invalid", d1)
        self.assertIn("Google AI Studio", a1)

        d2, a2 = check_and_fix.classify_gemini_error("429 RESOURCE_EXHAUSTED: Quota exceeded")
        self.assertIn("quota", d2.lower())
        self.assertIn("paid billing", a2.lower())

        d3, a3 = check_and_fix.classify_gemini_error("503 UNAVAILABLE: Experiencing high demand")
        self.assertIn("overloaded", d3.lower())
        self.assertIn("CHECK_AND_FIX.bat", a3)

    def test_export_portable_clean_bundle_excludes_personal_key_and_history(self):
        fake_secret = "AQ.Ab8RPersonalSecretDoNotShare1234567890"
        (self.proj / ".env").write_text(f"GEMINI_API_KEY={fake_secret}\n", encoding="utf-8")
        (self.proj / "data").mkdir(parents=True, exist_ok=True)
        (self.proj / "data" / "summaries.db").write_text("dummy db", encoding="utf-8")
        (self.proj / "diagnostic_report.txt").write_text("report", encoding="utf-8")
        (self.proj / "backups" / "old").mkdir(parents=True, exist_ok=True)
        (self.proj / "backups" / "old" / "a.txt").write_text("old", encoding="utf-8")

        out_bundle = check_and_fix.export_portable_clean_bundle(self.proj)
        self.assertTrue(out_bundle.exists())
        self.assertTrue((out_bundle / ".env").exists())
        self.assertNotIn(fake_secret, (out_bundle / ".env").read_text(encoding="utf-8"))
        self.assertFalse((out_bundle / "data" / "summaries.db").exists())
        self.assertFalse((out_bundle / "diagnostic_report.txt").exists())
        self.assertFalse((out_bundle / "backups").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
