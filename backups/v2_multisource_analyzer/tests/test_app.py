"""Automated tests for Realtime-Vision Learn Fit for Human Resources (CSE-2261)."""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from youtube_transcript_api._errors import TranscriptsDisabled, VideoUnavailable

import config
from app import create_app
from database import get_summary, init_db, list_summaries
from summarizer import summarize_demo_extractive, summarize_with_gemini
from web_service import WebPageError, fetch_web_page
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
        resp_yt = self.client.post("/api/summarize", json={"url": "https://youtube.com/watch?v=short"})
        self.assertEqual(resp_yt.status_code, 400)
        self.assertFalse(resp_yt.get_json()["ok"])

        resp_scheme = self.client.post("/api/summarize", json={"url": "ftp://example.com/file"})
        self.assertEqual(resp_scheme.status_code, 400)
        self.assertFalse(resp_scheme.get_json()["ok"])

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

    def test_yoga_sample_demo_extracts_poses_without_inventing(self):
        resp = self.client.post(
            "/api/summarize",
            json={"sample_id": "yoga-desk-stretch", "mode": "demo", "style": "detailed"},
        )
        self.assertEqual(resp.status_code, 200)
        item = resp.get_json()["item"]
        self.assertEqual(item["content_category"], "yoga_video")
        self.assertEqual(item["source_kind"], "offline_sample")
        yoga = item["summary"]["yoga_analysis"]
        self.assertIsNotNone(yoga)
        pose_names = [p["pose_name"] for p in yoga["poses_identified"]]
        self.assertIn("Mountain Pose (Tadasana)", pose_names)
        self.assertIn("Downward Facing Dog (Adho Mukha Svanasana)", pose_names)
        self.assertIn("Child's Pose (Balasana)", pose_names)
        self.assertTrue(yoga["step_by_step_sequence"])
        self.assertIn("Transcript-only analysis", yoga["frame_analysis_status"])

    def test_news_sample_demo_and_live_news_extraction(self):
        # 1. Offline news sample demo
        demo_resp = self.client.post(
            "/api/summarize",
            json={"sample_id": "news-hr-upskilling", "mode": "demo"},
        )
        self.assertEqual(demo_resp.status_code, 200)
        demo_item = demo_resp.get_json()["item"]
        self.assertEqual(demo_item["content_category"], "news_article")
        self.assertEqual(demo_item["publisher"], "Global Workplace Chronicle")
        self.assertEqual(demo_item["published_at"], "2026-12-10")
        self.assertTrue(demo_item["summary"]["main_conclusion"])

        # 2. Live news article extraction (mocked HTTP + robots.txt)
        article_html = """
        <html><head>
          <title>Tech Teams Adopt Skills Training - Daily Dispatch</title>
          <meta property="og:type" content="article">
          <meta property="og:site_name" content="Daily Dispatch">
          <meta property="article:published_time" content="2026-12-12T09:00:00Z">
          <script type="application/ld+json">
          {"@type":"NewsArticle","headline":"Tech Teams Adopt Skills Training","publisher":{"name":"Daily Dispatch"},"datePublished":"2026-12-12"}
          </script>
        </head><body>
          <article>
            <p>Organizations across multiple industries are investing in practical workplace skills training during the final quarter of 2026.</p>
            <p>Managers report that concise video briefings and structured review sessions help teams retain new technical workflows faster.</p>
            <p>Industry observers conclude that measurable learning outcomes will guide software training budgets next year.</p>
          </article>
        </body></html>
        """

        def fake_get(url, **_kwargs):
            if url.endswith("/robots.txt"):
                return SimpleNamespace(status_code=404, text="")
            return SimpleNamespace(
                status_code=200,
                url="https://news.example.org/workplace/skills-training",
                headers={"Content-Type": "text/html; charset=utf-8"},
                text=article_html,
            )

        with patch("web_service.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.216.34", 0))]), patch(
            "web_service.requests.get", side_effect=fake_get
        ):
            live_resp = self.client.post(
                "/api/summarize",
                json={"url": "https://news.example.org/workplace/skills-training", "mode": "demo"},
            )
        self.assertEqual(live_resp.status_code, 200)
        live_item = live_resp.get_json()["item"]
        self.assertEqual(live_item["content_category"], "news_article")
        self.assertEqual(live_item["source_kind"], "web_live")
        self.assertEqual(live_item["publisher"], "Daily Dispatch")
        self.assertEqual(live_item["published_at"], "2026-12-12")
        self.assertTrue(live_item["summary"]["main_conclusion"])

    def test_general_webpage_and_access_restrictions(self):
        # General webpage (non-news)
        page_html = """
        <html><head><title>Employee Handbook Overview</title></head>
        <body><main>
          <p>Our workplace handbook outlines remote collaboration norms, flexible working hours, and annual learning stipends for all team members.</p>
          <p>Employees can request workshops, online courses, and peer mentoring sessions through the internal portal throughout the year.</p>
          <p>Managers review learning progress quarterly to support career growth across engineering and operations departments.</p>
        </main></body></html>
        """

        def fake_page_get(url, **_kwargs):
            if url.endswith("/robots.txt"):
                return SimpleNamespace(status_code=404, text="")
            return SimpleNamespace(
                status_code=200,
                url="https://docs.example.org/handbook",
                headers={"Content-Type": "text/html"},
                text=page_html,
            )

        with patch("web_service.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.216.34", 0))]), patch(
            "web_service.requests.get", side_effect=fake_page_get
        ):
            payload = fetch_web_page("https://docs.example.org/handbook")
        self.assertEqual(payload["content_category"], "webpage")
        self.assertGreaterEqual(payload["word_count"], 35)

        # Robots.txt disallow check
        def fake_robots_disallow(url, **_kwargs):
            if url.endswith("/robots.txt"):
                return SimpleNamespace(status_code=200, text="User-agent: *\nDisallow: /private/\n")
            return SimpleNamespace(status_code=200, url=url, headers={"Content-Type": "text/html"}, text="")

        with patch("web_service.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.216.34", 0))]), patch(
            "web_service.requests.get", side_effect=fake_robots_disallow
        ):
            with self.assertRaises(WebPageError) as ctx:
                fetch_web_page("https://docs.example.org/private/secret")
            self.assertEqual(ctx.exception.reason_code, "robots_disallowed")

        # Private/localhost SSRF protection
        with self.assertRaises(WebPageError) as local_ctx:
            fetch_web_page("http://127.0.0.1:5000/")
        self.assertEqual(local_ctx.exception.reason_code, "restricted_host")

    def test_sqlite_v1_schema_migration_preserves_existing_data(self):
        legacy_db = Path(self.tmpdir.name) / "legacy_v1.db"
        conn = sqlite3.connect(str(legacy_db))
        conn.execute(
            """
            CREATE TABLE summaries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                video_id TEXT NOT NULL,
                video_url TEXT NOT NULL,
                title TEXT NOT NULL,
                author_name TEXT NOT NULL DEFAULT '',
                thumbnail_url TEXT NOT NULL DEFAULT '',
                transcript_language TEXT NOT NULL DEFAULT '',
                transcript_type TEXT NOT NULL DEFAULT '',
                source_kind TEXT NOT NULL DEFAULT 'youtube_live',
                summary_style TEXT NOT NULL DEFAULT 'executive',
                mode_used TEXT NOT NULL DEFAULT 'demo_extractive',
                model_name TEXT NOT NULL DEFAULT '',
                word_count INTEGER NOT NULL DEFAULT 0,
                duration_seconds INTEGER NOT NULL DEFAULT 0,
                summary_json TEXT NOT NULL,
                transcript_text TEXT NOT NULL,
                transcript_segments_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            INSERT INTO summaries (
                video_id, video_url, title, summary_json, transcript_text, transcript_segments_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "LEGACY_001",
                "https://www.youtube.com/watch?v=LEGACY_001",
                "Legacy v1 Video",
                json.dumps({"executive_summary": "Old v1 record preserved."}),
                "Old transcript",
                "[]",
                "2026-12-14T10:00:00+00:00",
            ),
        )
        conn.commit()
        conn.close()

        init_db(db_path=legacy_db)
        rows = list_summaries(db_path=legacy_db)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "Legacy v1 Video")
        self.assertEqual(rows[0]["content_category"], "youtube_video")
        detail = get_summary(rows[0]["id"], db_path=legacy_db)
        self.assertIsNotNone(detail)


if __name__ == "__main__":
    unittest.main(verbosity=2)
