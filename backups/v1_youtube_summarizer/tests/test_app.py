"""Automated tests for Realtime-Vision Learn Fit for Human Resources (CSE-2261)."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from youtube_transcript_api._errors import TranscriptsDisabled, VideoUnavailable

import config
from app import create_app
from summarizer import summarize_demo_extractive, summarize_with_gemini
from youtube_service import YouTubeTranscriptError, extract_video_id, fetch_youtube_transcript


class YouTubeUrlTests(unittest.TestCase):
    def test_extract_video_id_variants(self):
        expected = "dQw4w9WgXcQ"
        variants = [
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://youtu.be/dQw4w9WgXcQ?t=12",
            "https://youtube.com/shorts/dQw4w9WgXcQ",
            "https://www.youtube.com/embed/dQw4w9WgXcQ",
            "https://www.youtube.com/live/dQw4w9WgXcQ",
            "m.youtube.com/watch?v=dQw4w9WgXcQ&feature=share",
            "dQw4w9WgXcQ",
        ]
        for url in variants:
            self.assertEqual(extract_video_id(url), expected, msg=f"Failed for {url}")

    def test_reject_invalid_urls(self):
        for bad in ["", "https://example.com/watch?v=dQw4w9WgXcQ", "https://youtube.com/watch?v=short"]:
            with self.assertRaises(YouTubeTranscriptError):
                extract_video_id(bad)


class TranscriptHonestyTests(unittest.TestCase):
    def test_transcripts_disabled_raises_clear_error_without_faking(self):
        with patch("youtube_service.YouTubeTranscriptApi") as mock_api_cls:
            mock_api_cls.return_value.list.side_effect = TranscriptsDisabled("abc123def45")
            with self.assertRaises(YouTubeTranscriptError) as ctx:
                fetch_youtube_transcript("https://www.youtube.com/watch?v=abc123def45")
            self.assertEqual(ctx.exception.reason_code, "transcripts_disabled")
            self.assertIn("disabled", ctx.exception.message.lower())

    def test_video_unavailable_raises_clear_error(self):
        with patch("youtube_service.YouTubeTranscriptApi") as mock_api_cls:
            mock_api_cls.return_value.list.side_effect = VideoUnavailable("abc123def45")
            with self.assertRaises(YouTubeTranscriptError) as ctx:
                fetch_youtube_transcript("https://www.youtube.com/watch?v=abc123def45")
            self.assertEqual(ctx.exception.reason_code, "video_unavailable")

    def test_network_connection_error_raises_clear_error(self):
        import requests as req_lib

        with patch("youtube_service.YouTubeTranscriptApi") as mock_api_cls:
            mock_api_cls.return_value.list.side_effect = req_lib.ConnectionError("DNS failed")
            with self.assertRaises(YouTubeTranscriptError) as ctx:
                fetch_youtube_transcript("https://www.youtube.com/watch?v=abc123def45")
            self.assertEqual(ctx.exception.status_code, 502)
            self.assertEqual(ctx.exception.reason_code, "youtube_request_failed")

    def test_live_caption_extraction_success_with_mocked_transcript(self):
        fake_fetched = SimpleNamespace(
            language="English",
            language_code="en",
            is_generated=True,
            to_raw_data=lambda: [
                {"text": "welcome to human resources onboarding", "start": 0.0, "duration": 4.0},
                {"text": "today we cover employee retention and coaching", "start": 4.0, "duration": 5.0},
                {"text": "structured feedback helps new hires succeed", "start": 9.0, "duration": 5.0},
            ],
        )
        fake_transcript = SimpleNamespace(language="English", language_code="en", fetch=lambda: fake_fetched)

        class FakeTranscriptList:
            def __iter__(self):
                return iter([fake_transcript])

            def find_transcript(self, _langs):
                return fake_transcript

        with patch("youtube_service.YouTubeTranscriptApi") as mock_api_cls, patch(
            "youtube_service.fetch_video_metadata",
            return_value={"title": "HR Training", "author_name": "HR Channel", "thumbnail_url": "https://i.ytimg.com/vi/abc123def45/hqdefault.jpg"},
        ):
            mock_api_cls.return_value.list.return_value = FakeTranscriptList()
            payload = fetch_youtube_transcript("https://www.youtube.com/watch?v=abc123def45")

        self.assertEqual(payload["video_id"], "abc123def45")
        self.assertEqual(payload["transcript_type"], "auto_generated")
        self.assertEqual(payload["source_kind"], "youtube_live")
        self.assertGreater(payload["word_count"], 10)
        summary = summarize_demo_extractive(payload, summary_style="actionable")
        self.assertEqual(summary["mode_used"], "demo_extractive")
        self.assertTrue(summary["executive_summary"])
        self.assertTrue(summary["timestamped_highlights"])


class ApiSecurityAndRoutesTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_summaries.db"
        self.app = create_app(db_path=self.db_path)
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_home_and_status_never_expose_api_key(self):
        fake_secret = "AIzaSyTestSecretKey1234567890ABCDEF"
        with patch.dict(os.environ, {"GEMINI_API_KEY": fake_secret}):
            home_resp = self.client.get("/")
            self.assertEqual(home_resp.status_code, 200)
            self.assertNotIn(fake_secret, home_resp.get_data(as_text=True))
            self.assertIn("CSE-2261", home_resp.get_data(as_text=True))

            status_resp = self.client.get("/api/status")
            self.assertEqual(status_resp.status_code, 200)
            status_text = status_resp.get_data(as_text=True)
            self.assertNotIn(fake_secret, status_text)
            data = status_resp.get_json()
            self.assertTrue(data["gemini_configured"])

    def test_gemini_error_redacts_secret_key(self):
        fake_secret = "AIzaSyTestSecretKey1234567890ABCDEF"
        sample_payload = {
            "title": "Test",
            "author_name": "Author",
            "transcript_language": "English",
            "word_count": 20,
            "segments": [{"timestamp": "00:00", "start": 0.0, "text": "Testing HR training summary."}],
            "transcript_text": "Testing HR training summary.",
        }
        with patch("summarizer.genai.Client") as mock_client:
            mock_client.return_value.models.generate_content.side_effect = RuntimeError(
                f"Auth failed with key {fake_secret}"
            )
            with self.assertRaises(Exception) as ctx:
                summarize_with_gemini(sample_payload, api_key=fake_secret)
            self.assertNotIn(fake_secret, str(ctx.exception))

    def test_offline_sample_demo_and_sqlite_crud_flow(self):
        # 1. Summarize offline HR sample in Demonstration Mode
        resp = self.client.post(
            "/api/summarize",
            json={"sample_id": "hr-onboarding", "mode": "demo", "style": "executive"},
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.get_json()
        self.assertTrue(body["ok"])
        item = body["item"]
        self.assertEqual(item["source_kind"], "offline_sample")
        self.assertEqual(item["mode_used"], "demo_extractive")
        item_id = item["id"]

        # 2. List and search SQLite history
        list_resp = self.client.get("/api/history?q=Onboarding")
        self.assertEqual(list_resp.status_code, 200)
        list_data = list_resp.get_json()
        self.assertEqual(len(list_data["items"]), 1)
        self.assertEqual(list_data["stats"]["total"], 1)

        # 3. Get single item detail
        detail_resp = self.client.get(f"/api/history/{item_id}")
        self.assertEqual(detail_resp.status_code, 200)
        self.assertEqual(detail_resp.get_json()["item"]["id"], item_id)

        # 4. Delete single item
        del_resp = self.client.delete(f"/api/history/{item_id}")
        self.assertEqual(del_resp.status_code, 200)
        self.assertEqual(del_resp.get_json()["stats"]["total"], 0)

        # 5. Clear endpoint works
        self.client.post("/api/summarize", json={"sample_id": "hr-interviewing", "mode": "demo"})
        clear_resp = self.client.post("/api/history/clear")
        self.assertEqual(clear_resp.status_code, 200)
        self.assertEqual(clear_resp.get_json()["stats"]["total"], 0)

    def test_invalid_url_returns_400(self):
        resp = self.client.post("/api/summarize", json={"url": "https://example.com/not-youtube"})
        self.assertEqual(resp.status_code, 400)
        data = resp.get_json()
        self.assertFalse(data["ok"])
        self.assertIn("valid YouTube URL", data["error"])

    def test_gemini_success_parses_json_and_saves_to_sqlite(self):
        fake_secret = "AIzaSyTestSecretKey1234567890ABCDEF"
        mock_json = {
            "executive_summary": "A concise HR briefing on structured onboarding.",
            "key_takeaways": ["Pair new hires with a buddy.", "Review 30-60-90 day goals."],
            "hr_learning_fit": ["Supports HR onboarding enablement."],
            "timestamped_highlights": [{"timestamp": "00:18", "seconds": 18, "highlight": "90-day productivity impact."}],
            "action_items": ["Create a starter project checklist."],
            "detected_topics": ["Onboarding", "Retention"],
        }
        fake_resp = SimpleNamespace(text=f"```json\n{json.dumps(mock_json)}\n```")
        with patch.dict(os.environ, {"GEMINI_API_KEY": fake_secret}), patch(
            "summarizer.genai.Client"
        ) as mock_client:
            mock_client.return_value.models.generate_content.return_value = fake_resp
            resp = self.client.post(
                "/api/summarize",
                json={"sample_id": "hr-onboarding", "mode": "gemini", "style": "executive"},
            )

        self.assertEqual(resp.status_code, 200)
        body = resp.get_json()
        self.assertTrue(body["ok"])
        self.assertEqual(body["item"]["mode_used"], "gemini")
        self.assertEqual(body["item"]["summary"]["executive_summary"], mock_json["executive_summary"])
        self.assertNotIn(fake_secret, resp.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main(verbosity=2)
