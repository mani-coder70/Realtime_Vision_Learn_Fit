"""Automated tests for Realtime-Vision Learn Fit for Human Resources (CSE-2261)."""

from __future__ import annotations

import io
import json
import os
import sqlite3
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from youtube_transcript_api._errors import NoTranscriptFound, TranscriptsDisabled, VideoUnavailable

import config
from app import create_app
from database import get_summary, init_db, list_summaries
from summarizer import _needs_target_script_fix, detect_text_script, summarize_demo_extractive, summarize_with_gemini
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

    def test_youtube_without_captions_returns_recovery_metadata_and_options(self):
        mock_meta = {
            "video_id": "nocap123456",
            "video_url": "https://www.youtube.com/watch?v=nocap123456",
            "title": "Silent Mobility Flow",
            "author_name": "Coach Demo",
            "thumbnail_url": "https://i.ytimg.com/vi/nocap123456/hqdefault.jpg",
            "description": "Public video description retrieved safely.",
            "metadata_available": True,
        }
        with patch("youtube_service.fetch_video_metadata", return_value=mock_meta), patch(
            "youtube_service.YouTubeTranscriptApi"
        ) as mock_api_cls, patch("app.is_gemini_configured", return_value=False):
            mock_api_cls.return_value.list.side_effect = TranscriptsDisabled("nocap123456")
            resp = self.client.post(
                "/api/summarize",
                json={"url": "https://www.youtube.com/watch?v=nocap123456", "mode": "auto"},
            )
        self.assertEqual(resp.status_code, 422)
        body = resp.get_json()
        self.assertFalse(body["ok"])
        self.assertTrue(body["needs_fallback"])
        self.assertEqual(
            body["error"],
            "Captions are unavailable for this video. Choose another available analysis method.",
        )
        self.assertEqual(body["metadata"]["title"], "Silent Mobility Flow")
        self.assertEqual(body["metadata"]["description"], "Public video description retrieved safely.")
        self.assertEqual(
            body["fallback_options"],
            ["upload_video", "paste_transcript", "view_info", "retry"],
        )

    def test_youtube_unavailable_metadata_still_returns_safe_fallback(self):
        import requests as req_lib

        with patch("youtube_service.requests.get", side_effect=req_lib.ConnectionError("Offline")), patch(
            "youtube_service.YouTubeTranscriptApi"
        ) as mock_api_cls, patch("app.is_gemini_configured", return_value=False):
            mock_api_cls.return_value.list.side_effect = NoTranscriptFound(
                "off12345678", ["en"], {}
            )
            resp = self.client.post(
                "/api/summarize",
                json={"url": "https://www.youtube.com/watch?v=off12345678", "mode": "demo"},
            )
        self.assertEqual(resp.status_code, 422)
        body = resp.get_json()
        self.assertTrue(body["needs_fallback"])
        self.assertFalse(body["metadata"]["metadata_available"])
        self.assertEqual(body["metadata"]["author_name"], "Unknown Channel")

    def test_manual_pasted_transcript_yoga_separates_visual_and_spoken(self):
        pasted = (
            "[00:00] Start in Mountain Pose with feet grounded and shoulders relaxed.\n"
            "[00:25] Inhale and move into Cat-Cow Pose, arching and rounding the spine.\n"
            "[00:50] Exhale and press back into Downward Facing Dog for five breaths."
        )
        resp = self.client.post(
            "/api/analyze-transcript",
            json={
                "transcript_text": pasted,
                "title": "Evening Spine Yoga",
                "mode": "demo",
                "style": "detailed",
            },
        )
        self.assertEqual(resp.status_code, 200)
        item = resp.get_json()["item"]
        self.assertEqual(item["source_kind"], "manual_transcript")
        self.assertEqual(item["transcript_type"], "user_pasted")
        self.assertEqual(item["content_category"], "yoga_video")
        yoga = item["summary"]["yoga_analysis"]
        self.assertEqual(yoga["visually_observed_movements"], [])
        self.assertTrue(len(yoga["spoken_instructions"]) >= 2)
        pose_names = [p["pose_name"] for p in yoga["poses_identified"]]
        self.assertIn("Mountain Pose (Tadasana)", pose_names)
        self.assertIn("Downward Facing Dog (Adho Mukha Svanasana)", pose_names)

    def test_uploaded_video_without_key_and_with_mocked_gemini_multimodal(self):
        # 1. Explicit Gemini mode without key returns 400; invalid fake-bytes media never fakes STT analysis
        with patch("app.is_gemini_configured", return_value=False):
            resp_gemini_no_key = self.client.post(
                "/api/analyze-upload",
                data={
                    "permission_confirmed": "true",
                    "mode": "gemini",
                    "title": "My Yoga Clip",
                    "video": (io.BytesIO(b"fake-mp4-bytes"), "yoga_clip.mp4"),
                },
                content_type="multipart/form-data",
            )
            resp_bad_media = self.client.post(
                "/api/analyze-upload",
                data={
                    "permission_confirmed": "true",
                    "mode": "auto",
                    "title": "Corrupt Clip",
                    "video": (io.BytesIO(b"not-real-media"), "bad.mp4"),
                },
                content_type="multipart/form-data",
            )
        self.assertEqual(resp_gemini_no_key.status_code, 400)
        self.assertEqual(resp_gemini_no_key.get_json()["reason_code"], "gemini_not_configured")
        self.assertEqual(resp_bad_media.status_code, 422)
        self.assertEqual(resp_bad_media.get_json()["reason_code"], "no_audio_track")

        # 2. Without permission confirmation -> 400
        resp_no_perm = self.client.post(
            "/api/analyze-upload",
            data={"video": (io.BytesIO(b"fake-mp4-bytes"), "yoga_clip.mp4")},
            content_type="multipart/form-data",
        )
        self.assertEqual(resp_no_perm.status_code, 400)
        self.assertEqual(resp_no_perm.get_json()["reason_code"], "permission_required")

        # 3. With Gemini configured -> uploads, separates visual vs spoken, saves to SQLite, and cleans up
        fake_secret = "AIzaSyTestSecretKey1234567890ABCDEF"
        mock_gemini_payload = {
            "detected_category": "yoga_video",
            "executive_summary": "The instructor demonstrates Cobra Pose and Child's Pose step by step.",
            "simple_explanation": "This short video guides beginners through two gentle back and hip stretches.",
            "key_takeaways": ["Move slowly with each breath.", "Rest in Child's Pose after Cobra Pose."],
            "main_conclusion": "Gentle spinal extension followed by rest relieves lower-back tension.",
            "hr_learning_fit": ["Supports desk-worker ergonomics and wellness breaks."],
            "timestamped_highlights": [{"timestamp": "00:05", "seconds": 5, "highlight": "Cobra Pose lift."}],
            "extracted_transcript_segments": [
                {"timestamp": "00:05", "seconds": 5, "text": "Inhale and lift your chest into Cobra Pose."}
            ],
            "action_items": ["Practice on a soft mat."],
            "detected_topics": ["Yoga", "Mobility"],
            "yoga_analysis": {
                "poses_identified": [
                    {
                        "pose_name": "Cobra Pose (Bhujangasana)",
                        "timestamp": "00:05",
                        "seconds": 5,
                        "how_performed": "Lie prone, place hands under shoulders, and gently lift chest.",
                        "instructor_cue": "Inhale and lift your chest into Cobra Pose.",
                    }
                ],
                "visually_observed_movements": [
                    {"timestamp": "00:05", "seconds": 5, "movement": "Instructor presses palms down and lifts chest off mat."}
                ],
                "spoken_instructions": [
                    {"timestamp": "00:05", "seconds": 5, "instruction": "Inhale and lift your chest into Cobra Pose."}
                ],
                "step_by_step_sequence": ["Step 1 [00:05] — Cobra Pose: Gently lift chest on inhale."],
                "instructor_cues": [{"timestamp": "00:05", "seconds": 5, "cue": "Inhale and lift your chest."}],
            },
        }
        uploaded_stub = SimpleNamespace(name="files/test123", state=SimpleNamespace(name="ACTIVE"))
        with patch.dict(os.environ, {"GEMINI_API_KEY": fake_secret}), patch(
            "summarizer.genai.Client"
        ) as mock_client:
            mock_client.return_value.files.upload.return_value = uploaded_stub
            mock_client.return_value.models.generate_content.return_value = SimpleNamespace(
                text=json.dumps(mock_gemini_payload)
            )
            resp_ok = self.client.post(
                "/api/analyze-upload",
                data={
                    "permission_confirmed": "true",
                    "title": "My Yoga Clip",
                    "video": (io.BytesIO(b"fake-mp4-bytes"), "yoga_clip.mp4"),
                },
                content_type="multipart/form-data",
            )
            mock_client.return_value.files.delete.assert_called_once_with(name="files/test123")

        self.assertEqual(resp_ok.status_code, 200)
        body_ok = resp_ok.get_json()
        self.assertEqual(body_ok["item"]["source_kind"], "uploaded_video")
        self.assertEqual(body_ok["item"]["mode_used"], "gemini")
        self.assertEqual(body_ok["stats"]["gemini_count"], 1)
        yoga_out = body_ok["item"]["summary"]["yoga_analysis"]
        self.assertEqual(len(yoga_out["visually_observed_movements"]), 1)
        self.assertEqual(len(yoga_out["spoken_instructions"]), 1)
        self.assertNotIn(fake_secret, resp_ok.get_data(as_text=True))

    def test_no_gemini_key_and_live_dotenv_reload(self):
        # Selecting gemini mode explicitly without a key returns a clear 400 guidance message
        with patch("app.is_gemini_configured", return_value=False):
            resp = self.client.post(
                "/api/summarize",
                json={"sample_id": "hr-onboarding", "mode": "gemini"},
            )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.get_json()["reason_code"], "gemini_not_configured")

        # Verify config.get_gemini_api_key reads updated .env even if os.environ has empty string
        temp_env = Path(self.tmpdir.name) / ".env"
        temp_env.write_text("GEMINI_API_KEY=\n", encoding="utf-8")
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}), patch.object(config, "ENV_PATH", temp_env):
            self.assertEqual(config.get_gemini_api_key(), "")
            temp_env.write_text("GEMINI_API_KEY=AIzaSyReloadedFromDotEnv12345\n", encoding="utf-8")
            self.assertEqual(config.get_gemini_api_key(), "AIzaSyReloadedFromDotEnv12345")

    def test_method_1_hindi_telugu_tamil_captions_and_four_languages(self):
        # Verify status exposes English, Hindi, Telugu, and Tamil
        status_data = self.client.get("/api/status").get_json()
        langs = [x["code"] for x in status_data["supported_languages"]]
        self.assertEqual(langs, ["en", "hi", "te", "ta"])

        # Verify UI dropdown contains en, hi, te, ta and not unsupported languages
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn('value="en"', html)
        self.assertIn('value="hi"', html)
        self.assertIn('value="te"', html)
        self.assertIn('value="ta"', html)
        self.assertNotIn('value="es"', html)
        self.assertNotIn('value="fr"', html)

        # Case 2: Hindi captions -> Method 1 native Devanagari extractive summary
        hi_fetched = SimpleNamespace(
            language="Hindi",
            language_code="hi",
            is_generated=False,
            to_raw_data=lambda: [
                {"text": "आज हम मानव संसाधन और नए कर्मचारियों के प्रशिक्षण पर बात करेंगे।", "start": 0.0, "duration": 6.0},
                {"text": "पहले तीस दिनों में टीम के साथ संवाद और स्पष्ट लक्ष्य बहुत जरूरी हैं।", "start": 6.0, "duration": 6.0},
                {"text": "नियमित फीडबैक से कर्मचारियों की कार्यक्षमता और विश्वास बढ़ता है।", "start": 12.0, "duration": 6.0},
            ],
        )
        hi_track = SimpleNamespace(language="Hindi", language_code="hi", fetch=lambda: hi_fetched)

        class HiList:
            def __iter__(self):
                return iter([hi_track])

            def find_transcript(self, _langs):
                return hi_track

        with patch("youtube_service.YouTubeTranscriptApi") as mock_api_cls, patch(
            "youtube_service.fetch_video_metadata",
            return_value={"video_id": "hi123456789", "video_url": "https://www.youtube.com/watch?v=hi123456789", "title": "HR Hindi Training", "author_name": "HR India", "thumbnail_url": "", "description": "", "metadata_available": True},
        ):
            mock_api_cls.return_value.list.return_value = HiList()
            hi_resp = self.client.post(
                "/api/summarize",
                json={"url": "https://www.youtube.com/watch?v=hi123456789", "mode": "demo", "output_language": "hi"},
            )
        self.assertEqual(hi_resp.status_code, 200)
        hi_item = hi_resp.get_json()["item"]
        self.assertEqual(hi_item["analysis_method"], "method_1_captions")
        self.assertEqual(hi_item["output_language"], "hi")
        self.assertIn("कर्मचारियों", hi_item["summary"]["executive_summary"])

        # Case 3: Telugu captions -> Method 1 native Telugu extractive summary
        te_fetched = SimpleNamespace(
            language="Telugu",
            language_code="te",
            is_generated=False,
            to_raw_data=lambda: [
                {"text": "ఈ వీడియోలో ఉద్యోగుల శిక్షణ మరియు నైపుణ్య అభివృద్ధి గురించి తెలుసుకుందాం.", "start": 0.0, "duration": 6.0},
                {"text": "కొత్త ఉద్యోగులకు మొదటి నెలలో సరైన మార్గదర్శకత్వం అందించడం చాలా ముఖ్యం.", "start": 6.0, "duration": 6.0},
                {"text": "క్రమమైన ఫీడ్‌బ్యాక్ వల్ల బృంద సహకారం మరియు పనితీరు మెరుగుపడతాయి.", "start": 12.0, "duration": 6.0},
            ],
        )
        te_track = SimpleNamespace(language="Telugu", language_code="te", fetch=lambda: te_fetched)

        class TeList:
            def __iter__(self):
                return iter([te_track])

            def find_transcript(self, _langs):
                return te_track

        with patch("youtube_service.YouTubeTranscriptApi") as mock_api_cls, patch(
            "youtube_service.fetch_video_metadata",
            return_value={"video_id": "te123456789", "video_url": "https://www.youtube.com/watch?v=te123456789", "title": "HR Telugu Training", "author_name": "HR Telugu", "thumbnail_url": "", "description": "", "metadata_available": True},
        ):
            mock_api_cls.return_value.list.return_value = TeList()
            te_resp = self.client.post(
                "/api/summarize",
                json={"url": "https://www.youtube.com/watch?v=te123456789", "mode": "demo", "output_language": "te"},
            )
        self.assertEqual(te_resp.status_code, 200)
        te_item = te_resp.get_json()["item"]
        self.assertEqual(te_item["analysis_method"], "method_1_captions")
        self.assertEqual(te_item["output_language"], "te")
        self.assertIn("ఉద్యోగుల", te_item["summary"]["executive_summary"])

        # Case 4: Tamil captions -> Method 1 native Tamil extractive summary
        ta_fetched = SimpleNamespace(
            language="Tamil",
            language_code="ta",
            is_generated=False,
            to_raw_data=lambda: [
                {"text": "இந்த வீடியோவில் ஊழியர் பயிற்சி மற்றும் திறன் மேம்பாடு பற்றி பார்ப்போம்.", "start": 0.0, "duration": 6.0},
                {"text": "புதிய ஊழியர்களுக்கு முதல் மாதத்தில் தெளிவான வழிகாட்டுதல் வழங்குவது மிகவும் முக்கியம்.", "start": 6.0, "duration": 6.0},
                {"text": "தொடர்ச்சியான கருத்துப் பரிமாற்றம் குழு ஒத்துழைப்பையும் செயல்திறனையும் மேம்படுத்தும்.", "start": 12.0, "duration": 6.0},
            ],
        )
        ta_track = SimpleNamespace(language="Tamil", language_code="ta", fetch=lambda: ta_fetched)

        class TaList:
            def __iter__(self):
                return iter([ta_track])

            def find_transcript(self, _langs):
                return ta_track

        with patch("youtube_service.YouTubeTranscriptApi") as mock_api_cls, patch(
            "youtube_service.fetch_video_metadata",
            return_value={"video_id": "ta123456789", "video_url": "https://www.youtube.com/watch?v=ta123456789", "title": "HR Tamil Training", "author_name": "HR Tamil", "thumbnail_url": "", "description": "", "metadata_available": True},
        ):
            mock_api_cls.return_value.list.return_value = TaList()
            ta_resp = self.client.post(
                "/api/summarize",
                json={"url": "https://www.youtube.com/watch?v=ta123456789", "mode": "demo", "output_language": "ta"},
            )
        self.assertEqual(ta_resp.status_code, 200)
        ta_item = ta_resp.get_json()["item"]
        self.assertEqual(ta_item["analysis_method"], "method_1_captions")
        self.assertEqual(ta_item["output_language"], "ta")
        self.assertEqual(ta_item["summary"]["output_language_name"], "Tamil")
        self.assertIn("ஊழியர்", ta_item["summary"]["executive_summary"])

    def test_translation_to_hindi_telugu_and_tamil_preserves_timestamps(self):
        def fake_translate(texts, target_lang, source_lang="auto"):
            prefix_map = {"hi": "हिन्दी: ", "te": "తెలుగు: ", "ta": "தமிழ்: "}
            prefix = prefix_map.get(target_lang, f"{target_lang}: ")
            return [f"{prefix}{t}" if t else "" for t in texts], True, f"Translated to {target_lang}"

        with patch("summarizer.translate_texts_batch", side_effect=fake_translate):
            hi_resp = self.client.post(
                "/api/summarize",
                json={"sample_id": "yoga-desk-stretch", "mode": "demo", "output_language": "hi"},
            )
            te_resp = self.client.post(
                "/api/summarize",
                json={"sample_id": "hr-onboarding", "mode": "demo", "output_language": "te"},
            )
            ta_resp = self.client.post(
                "/api/summarize",
                json={"sample_id": "yoga-desk-stretch", "mode": "demo", "output_language": "ta"},
            )

        self.assertEqual(hi_resp.status_code, 200)
        hi_item = hi_resp.get_json()["item"]
        self.assertEqual(hi_item["output_language"], "hi")
        self.assertTrue(hi_item["summary"]["executive_summary"].startswith("हिन्दी: "))
        # Timestamps in highlights and yoga steps must remain unchanged
        self.assertRegex(hi_item["summary"]["timestamped_highlights"][0]["timestamp"], r"^\d{2}:\d{2}$")
        self.assertTrue(hi_item["summary"]["yoga_analysis"]["step_by_step_sequence"][0].startswith("Step 1 [00:00]"))

        self.assertEqual(te_resp.status_code, 200)
        te_item = te_resp.get_json()["item"]
        self.assertEqual(te_item["output_language"], "te")
        self.assertTrue(te_item["summary"]["executive_summary"].startswith("తెలుగు: "))

        self.assertEqual(ta_resp.status_code, 200)
        ta_item = ta_resp.get_json()["item"]
        self.assertEqual(ta_item["output_language"], "ta")
        self.assertEqual(ta_item["summary"]["output_language_name"], "Tamil")
        self.assertTrue(ta_item["summary"]["executive_summary"].startswith("தமிழ்: "))
        self.assertRegex(ta_item["summary"]["timestamped_highlights"][0]["timestamp"], r"^\d{2}:\d{2}$")
        self.assertTrue(ta_item["summary"]["yoga_analysis"]["step_by_step_sequence"][0].startswith("Step 1 [00:00]"))

        self.assertEqual(detect_text_script("இந்த வீடியோவில் ஊழியர் பயிற்சி மற்றும் திறன் மேம்பாடு பற்றி பார்ப்போம்."), "ta")
        self.assertFalse(_needs_target_script_fix("இந்த வீடியோவில் ஊழியர் பயிற்சி பற்றி விளக்கப்பட்டுள்ளது.", "ta"))
        self.assertTrue(_needs_target_script_fix("This summary remained in English.", "ta"))

    def test_automatic_method_2_when_captions_disabled_and_gemini_configured(self):
        fake_secret = "AIzaSyTestSecretKey1234567890ABCDEF"
        mock_meta = {
            "video_id": "mm123456789",
            "video_url": "https://www.youtube.com/watch?v=mm123456789",
            "title": "Office Ergonomics Demonstration",
            "author_name": "Wellness Channel",
            "thumbnail_url": "https://i.ytimg.com/vi/mm123456789/hqdefault.jpg",
            "description": "Chair posture demo.",
            "metadata_available": True,
        }
        mm_json = {
            "accessible": True,
            "detected_category": "youtube_video",
            "executive_summary": "Demonstrates desk posture adjustments in Telugu.",
            "simple_explanation": "Shows how to adjust chair height and monitor level.",
            "key_takeaways": ["Keep feet flat on the floor.", "Align monitor at eye level."],
            "main_conclusion": "Proper desk alignment reduces neck strain.",
            "hr_learning_fit": ["Useful for workplace ergonomics onboarding."],
            "timestamped_highlights": [{"timestamp": "00:12", "seconds": 12, "highlight": "Monitor alignment"}],
            "visual_observations": [{"timestamp": "00:12", "seconds": 12, "observation": "Person raises monitor stand to eye level."}],
            "spoken_observations": [{"timestamp": "00:15", "seconds": 15, "statement": "Keep shoulders relaxed while typing."}],
            "extracted_transcript_segments": [{"timestamp": "00:15", "seconds": 15, "text": "Keep shoulders relaxed while typing."}],
            "action_items": ["Check chair height today."],
            "detected_topics": ["Ergonomics", "Wellness"],
            "yoga_analysis": None,
        }
        with patch.dict(os.environ, {"GEMINI_API_KEY": fake_secret}), patch(
            "youtube_service.fetch_video_metadata", return_value=mock_meta
        ), patch("youtube_service.YouTubeTranscriptApi") as mock_api_cls, patch(
            "summarizer.genai.Client"
        ) as mock_client:
            mock_api_cls.return_value.list.side_effect = TranscriptsDisabled("mm123456789")
            mock_client.return_value.models.generate_content.return_value = SimpleNamespace(
                text=json.dumps(mm_json)
            )
            resp = self.client.post(
                "/api/summarize",
                json={"url": "https://www.youtube.com/watch?v=mm123456789", "mode": "auto", "output_language": "te"},
            )

        self.assertEqual(resp.status_code, 200)
        item = resp.get_json()["item"]
        self.assertEqual(item["analysis_method"], "method_2_multimodal")
        self.assertEqual(item["source_kind"], "youtube_multimodal")
        self.assertEqual(item["output_language"], "te")
        self.assertEqual(len(item["summary"]["visual_observations"]), 1)
        self.assertEqual(len(item["summary"]["spoken_observations"]), 1)
        self.assertNotIn(fake_secret, resp.get_data(as_text=True))

    def test_inaccessible_audio_and_video_explains_limitation_without_faking(self):
        fake_secret = "AIzaSyTestSecretKey1234567890ABCDEF"
        mock_meta = {
            "video_id": "inacc123456",
            "video_url": "https://www.youtube.com/watch?v=inacc123456",
            "title": "Restricted Demo Video",
            "author_name": "Locked Channel",
            "thumbnail_url": "https://i.ytimg.com/vi/inacc123456/hqdefault.jpg",
            "description": "Restricted video.",
            "metadata_available": True,
        }
        with patch.dict(os.environ, {"GEMINI_API_KEY": fake_secret}), patch(
            "youtube_service.fetch_video_metadata", return_value=mock_meta
        ), patch("youtube_service.YouTubeTranscriptApi") as mock_api_cls, patch(
            "summarizer.genai.Client"
        ) as mock_client:
            mock_api_cls.return_value.list.side_effect = TranscriptsDisabled("inacc123456")
            mock_client.return_value.models.generate_content.return_value = SimpleNamespace(
                text=json.dumps({"accessible": False})
            )
            resp = self.client.post(
                "/api/summarize",
                json={"url": "https://www.youtube.com/watch?v=inacc123456", "mode": "auto"},
            )

        self.assertEqual(resp.status_code, 422)
        body = resp.get_json()
        self.assertFalse(body["ok"])
        self.assertTrue(body["needs_fallback"])
        self.assertIn("Method 1 failed", body["detail_reason"])
        self.assertIn("Method 2", body["detail_reason"])
        self.assertIn("upload_video", body["fallback_options"])
        self.assertIn("paste_transcript", body["fallback_options"])

    def test_hindi_captions_method_1_full_english_translation_and_programming_concepts(self):
        hi_fetched = SimpleNamespace(
            language="Hindi",
            language_code="hi",
            is_generated=False,
            to_raw_data=lambda: [
                {"text": "आज हम पायथन प्रोग्रामिंग में फंक्शन और लूप समझेंगे।", "start": 0.0, "duration": 10.0},
                {"text": "वेब ऐप बनाने के लिए फ्लास्क और एसक्यूलाइट डेटाबेस का उपयोग होता है।", "start": 10.0, "duration": 12.0},
                {"text": "एक अच्छा एपीआई डेटा को JSON फॉर्मेट में भेजता है।", "start": 22.0, "duration": 10.0},
            ],
        )
        hi_track = SimpleNamespace(language="Hindi", language_code="hi", fetch=lambda: hi_fetched)

        class HiCodeList:
            def __iter__(self):
                return iter([hi_track])

            def find_transcript(self, _langs):
                return hi_track

        translated_lines = [
            "Today we will understand Function and Loop in Python programming.",
            "Flask and SQLite database are used to build a web application.",
            "A good API sends data in JSON format.",
        ]

        with patch("youtube_service.YouTubeTranscriptApi") as mock_api_cls, patch(
            "youtube_service.fetch_video_metadata",
            return_value={
                "video_id": "hicd1234567",
                "video_url": "https://www.youtube.com/watch?v=hicd1234567",
                "title": "Python & Flask Tutorial in Hindi",
                "author_name": "Code Hindi",
                "thumbnail_url": "https://i.ytimg.com/vi/hicd1234567/hqdefault.jpg",
                "description": "Learn Python functions, loops, Flask, and SQLite.",
                "metadata_available": True,
            },
        ), patch(
            "summarizer.translate_texts_batch",
            return_value=(translated_lines, True, "Translated to English."),
        ):
            mock_api_cls.return_value.list.return_value = HiCodeList()
            resp = self.client.post(
                "/api/summarize",
                json={"url": "https://www.youtube.com/watch?v=hicd1234567", "mode": "demo", "output_language": "en"},
            )

        self.assertEqual(resp.status_code, 200)
        item = resp.get_json()["item"]
        self.assertEqual(item["analysis_method"], "method_1_captions")
        self.assertEqual(item["output_language"], "en")
        # Full original Hindi transcript is preserved
        self.assertIn("पायथन", item["transcript_text"])
        # Full English translation is provided with timestamps preserved
        tr_segs = item["summary"]["translated_segments"]
        self.assertEqual(len(tr_segs), 3)
        self.assertEqual(tr_segs[0]["timestamp"], "00:00")
        self.assertEqual(tr_segs[1]["timestamp"], "00:10")
        self.assertIn("Python", tr_segs[0]["text"])
        # Important programming concepts extracted & explained
        terms = [c["term"] for c in item["summary"]["technical_concepts"]]
        self.assertIn("Python", terms)
        self.assertIn("Flask", terms)
        self.assertIn("SQLite", terms)
        self.assertTrue(item["summary"]["executive_summary"])
        self.assertTrue(item["summary"]["main_conclusion"])

    def test_hindi_audio_speech_to_text_method_2_with_real_wav_and_ffmpeg(self):
        # Create a genuine 1-second silent 16kHz mono WAV file so bundled ffmpeg + wave chunking execute for real
        wav_buf = io.BytesIO()
        with wave.open(wav_buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(b"\x00\x00" * 16000)
        wav_bytes = wav_buf.getvalue()

        with patch("app.is_gemini_configured", return_value=False), patch(
            "audio_service.sr.Recognizer.recognize_google",
            return_value="नमस्ते आज हम पायथन और रेस्ट एपीआई के बारे में सीखेंगे।",
        ), patch(
            "summarizer.translate_texts_batch",
            return_value=(["Hello today we will learn about Python and REST API."], True, "Translated to English."),
        ):
            resp = self.client.post(
                "/api/analyze-upload",
                data={
                    "permission_confirmed": "true",
                    "mode": "auto",
                    "audio_language": "hi",
                    "output_language": "en",
                    "title": "Uploaded Hindi Audio Lesson",
                    "video": (io.BytesIO(wav_bytes), "hindi_lesson.wav"),
                },
                content_type="multipart/form-data",
            )

        self.assertEqual(resp.status_code, 200)
        item = resp.get_json()["item"]
        self.assertEqual(item["analysis_method"], "method_2_speech_to_text")
        self.assertEqual(item["source_kind"], "uploaded_audio_stt")
        self.assertIn("पायथन", item["transcript_text"])
        self.assertEqual(len(item["summary"]["translated_segments"]), 1)
        self.assertIn("Python", item["summary"]["translated_segments"][0]["text"])
        terms = [c["term"] for c in item["summary"]["technical_concepts"]]
        self.assertIn("Python", terms)

    def test_c_language_hindi_video_metadata_spoken_language_and_workflow_diagnostics(self):
        c_meta = {
            "video_id": "U8_8fTODn5g",
            "video_url": "https://www.youtube.com/watch?v=U8_8fTODn5g",
            "title": "Learn C language in 30 Minutes & Start Coding For Beginners in Hindi",
            "author_name": "Technology Gyan",
            "thumbnail_url": "https://i.ytimg.com/vi/U8_8fTODn5g/hqdefault.jpg",
            "description": "how to start coding and learn C programming step by step",
            "detected_spoken_language": "Hindi",
            "metadata_available": True,
        }
        with patch("youtube_service.fetch_video_metadata", return_value=c_meta), patch(
            "youtube_service.YouTubeTranscriptApi"
        ) as mock_api_cls, patch("app.is_gemini_configured", return_value=False):
            mock_api_cls.return_value.list.side_effect = TranscriptsDisabled("U8_8fTODn5g")
            resp = self.client.post(
                "/api/summarize",
                json={"url": "https://youtu.be/U8_8fTODn5g", "mode": "auto", "output_language": "en"},
            )

        self.assertEqual(resp.status_code, 422)
        body = resp.get_json()
        self.assertTrue(body["needs_fallback"])
        self.assertEqual(body["detected_spoken_language"], "Hindi")
        self.assertEqual(body["missing_config"], "GEMINI_API_KEY")
        self.assertEqual(len(body["workflow_steps"]), 5)
        self.assertEqual(body["workflow_steps"][2]["detail"], "Hindi")
        self.assertEqual(body["workflow_steps"][3]["status"], "failed")
        self.assertIn("not configured in .env", body["workflow_steps"][4]["detail"])

    def test_c_programming_concepts_extraction_and_gemini_method2_error_reporting(self):
        from summarizer import _extract_technical_concepts, try_gemini_youtube_multimodal_fallback

        sample_c_text = "In C programming we include stdio.h header file, declare int data types, use printf and scanf, and learn pointers."
        terms = [c["term"] for c in _extract_technical_concepts(sample_c_text)]
        self.assertIn("C Programming Language", terms)
        self.assertIn("Header File (#include)", terms)
        self.assertIn("printf / scanf", terms)
        self.assertIn("Pointer", terms)

        # Verify try_gemini_youtube_multimodal_fallback returns exact safe error reason when API fails
        fake_secret = "AIzaSyTestSecretKey1234567890ABCDEF"
        with patch("summarizer.genai.Client") as mock_client:
            mock_client.return_value.models.generate_content.side_effect = RuntimeError(
                f"URL unsupported for key {fake_secret}"
            )
            res, reason = try_gemini_youtube_multimodal_fallback(
                {"video_id": "U8_8fTODn5g", "video_url": "https://www.youtube.com/watch?v=U8_8fTODn5g", "title": "C in Hindi"},
                api_key=fake_secret,
            )
        self.assertIsNone(res)
        self.assertIn("URL unsupported", reason)
        self.assertNotIn(fake_secret, reason)

    def test_deprecated_gemini_25_flash_upgrades_and_falls_back_on_404(self):
        # 1. Legacy .env with GEMINI_MODEL=gemini-2.5-flash upgrades to current default automatically
        temp_env = Path(self.tmpdir.name) / ".env"
        temp_env.write_text("GEMINI_API_KEY=AIzaSyTestKey12345\nGEMINI_MODEL=gemini-2.5-flash\n", encoding="utf-8")
        with patch.dict(os.environ, {"GEMINI_MODEL": ""}), patch.object(config, "ENV_PATH", temp_env):
            self.assertEqual(config.get_gemini_model(), config.DEFAULT_GEMINI_MODEL)

        # 2. If primary models return 404 or 503 UNAVAILABLE, _generate_content_with_model_fallback skips 2.5 legacy models and switches to working model
        fake_secret = "AIzaSyTestSecretKey1234567890ABCDEF"
        calls = []

        def fake_gen_content(model, contents, config):
            calls.append(model)
            if model in {"gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-3.1-flash-lite"}:
                raise RuntimeError("404 NOT_FOUND: model is no longer available to new users.")
            if model == "gemini-3.5-flash-lite":
                raise RuntimeError("503 UNAVAILABLE: This model is currently experiencing high demand.")
            return SimpleNamespace(text=json.dumps({"ok": True, "message": "Gemini text analysis working"}))

        with patch.dict(os.environ, {"GEMINI_API_KEY": fake_secret}), patch(
            "summarizer.genai.Client"
        ) as mock_client:
            mock_client.return_value.models.list.return_value = [
                SimpleNamespace(name="models/gemini-2.5-flash-lite", supported_actions=["generateContent"]),
                SimpleNamespace(name="models/gemini-4-hydrogen", supported_actions=["generateContent"]),
            ]
            mock_client.return_value.models.generate_content.side_effect = fake_gen_content
            resp = self.client.post("/api/gemini/test")

        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["model_used"], "gemini-4-hydrogen")
        self.assertIn("gemini-3.1-flash-lite", calls)
        self.assertIn("gemini-3.5-flash-lite", calls)
        self.assertNotIn("gemini-2.5-flash-lite", calls)
        self.assertNotIn(fake_secret, resp.get_data(as_text=True))

        # 3. /api/gemini/test without API key returns clear 400
        with patch("summarizer.get_gemini_api_key", return_value=""):
            resp_missing = self.client.post("/api/gemini/test")
        self.assertEqual(resp_missing.status_code, 400)

    def test_two_modes_demo_without_key_and_gemini_failure_allows_demo_switch(self):
        # 1. Even with GEMINI_API_KEY completely removed and no .env file, website opens and Demo Mode works
        missing_env = Path(self.tmpdir.name) / "missing.env"
        with patch.dict(os.environ, {"GEMINI_API_KEY": "", "GOOGLE_API_KEY": ""}), patch.object(
            config, "ENV_PATH", missing_env
        ):
            home = self.client.get("/")
            self.assertEqual(home.status_code, 200)
            html = home.get_data(as_text=True)
            self.assertIn("modeBtnDemo", html)
            self.assertIn("modeBtnGemini", html)
            self.assertIn("DEMO / SAMPLE", html)

            # Verify zero visible occurrences of "AI" or "Gemini" on the rendered webpage (Demo or Cloud configured)
            from bs4 import BeautifulSoup
            visible_demo_text = BeautifulSoup(html, "html.parser").get_text(" ")
            self.assertNotRegex(visible_demo_text, r"(?i)\bAI\b")
            self.assertNotIn("gemini", visible_demo_text.lower())

            # Mode 1: Demo Mode sample preview works with no key and is clearly labeled DEMO / SAMPLE
            demo_resp = self.client.post(
                "/api/summarize",
                json={"sample_id": "hr-onboarding", "mode": "demo", "output_language": "en"},
            )
            self.assertEqual(demo_resp.status_code, 200)
            demo_item = demo_resp.get_json()["item"]
            self.assertEqual(demo_item["mode_used"], "demo_extractive")
            self.assertEqual(demo_item["source_kind"], "offline_sample")
            self.assertIn("DEMO / SAMPLE", demo_item["summary"]["mode_label"])

            # Mode 2: Cloud Mode without API key gives clear error + can_switch_to_demo=True
            gem_missing = self.client.post(
                "/api/summarize",
                json={"url": "https://www.youtube.com/watch?v=abc123def45", "mode": "gemini"},
            )
            self.assertEqual(gem_missing.status_code, 400)
            gem_body = gem_missing.get_json()
            self.assertEqual(gem_body["reason_code"], "gemini_not_configured")
            self.assertTrue(gem_body["can_switch_to_demo"])

        with patch.dict(os.environ, {"GEMINI_API_KEY": "AIzaSyVisibleCheckTest1234567890"}):
            configured_html = self.client.get("/").get_data(as_text=True)
            from bs4 import BeautifulSoup
            visible_cloud_text = BeautifulSoup(configured_html, "html.parser").get_text(" ")
            self.assertNotRegex(visible_cloud_text, r"(?i)\bAI\b")
            self.assertNotIn("gemini", visible_cloud_text.lower())

        # 2. Mode 2 failure (e.g. quota exceeded) returns clear error, no leaked key, and can_switch_to_demo=True
        fake_secret = "AQ.Ab8RFakeQuotaTestKey123456789012"
        fake_transcript = {
            "video_id": "abc123def45",
            "video_url": "https://www.youtube.com/watch?v=abc123def45",
            "content_category": "youtube_video",
            "detected_spoken_language": "English",
            "title": "Sample HR Talk",
            "author_name": "HR Channel",
            "thumbnail_url": "",
            "transcript_language": "English",
            "transcript_language_code": "en",
            "transcript_type": "manual",
            "source_kind": "youtube_live",
            "segments": [{"start": 0.0, "duration": 10.0, "timestamp": "00:00", "text": "Structured onboarding improves employee retention."}],
            "transcript_text": "Structured onboarding improves employee retention.",
            "word_count": 6,
            "duration_seconds": 10,
        }
        with patch.dict(os.environ, {"GEMINI_API_KEY": fake_secret}), patch(
            "app.fetch_youtube_transcript", return_value=fake_transcript
        ), patch("summarizer.genai.Client") as mock_client:
            mock_client.return_value.models.generate_content.side_effect = RuntimeError(
                f"429 RESOURCE_EXHAUSTED for key={fake_secret}"
            )
            err_resp = self.client.post(
                "/api/summarize",
                json={"url": "https://www.youtube.com/watch?v=abc123def45", "mode": "gemini", "output_language": "hi"},
            )
        self.assertEqual(err_resp.status_code, 502)
        err_json = err_resp.get_json()
        self.assertTrue(err_json["can_switch_to_demo"])
        self.assertNotIn(fake_secret, err_json["error"])

    def test_503_spike_reuses_saved_gemini_translation_or_honest_local_fallback(self):
        fake_secret = "AIzaSyTestSecretKey1234567890ABCDEF"
        fake_web = {
            "video_id": "WEB_test503",
            "video_url": "https://www.bbc.com/culture/article/test-podcasts",
            "content_category": "news_article",
            "title": "The Best Podcasts of 2026",
            "author_name": "BBC Culture",
            "publisher": "BBC",
            "published_at": "2026-03-18",
            "thumbnail_url": "",
            "transcript_language": "Web Text",
            "transcript_language_code": "en",
            "transcript_type": "web_article",
            "source_kind": "web_live",
            "segments": [
                {"start": 1, "duration": 0.0, "timestamp": "P1", "text": "Storytelling podcasts explore history and investigative journalism across new audio formats."},
                {"start": 2, "duration": 0.0, "timestamp": "P2", "text": "Critics highlight independent narrative shows for thoughtful reporting and production quality."},
            ],
            "transcript_text": "Storytelling podcasts explore history and investigative journalism across new audio formats. Critics highlight independent narrative shows for thoughtful reporting and production quality.",
            "word_count": 24,
            "duration_seconds": 0,
        }

        # 1. Brand-new link during a 503 outage falls back cleanly on real extracted text instead of crashing
        with patch.dict(os.environ, {"GEMINI_API_KEY": fake_secret}), patch(
            "app.fetch_web_page", return_value=fake_web
        ), patch("summarizer.time.sleep"), patch("summarizer.genai.Client") as mock_client, patch(
            "summarizer.translate_texts_batch",
            side_effect=lambda texts, target_lang, source_lang="auto": (
                [f"తెలుగు {t}" for t in texts],
                True,
                "Translated to Telugu.",
            ),
        ):
            mock_client.return_value.models.list.return_value = []
            mock_client.return_value.models.generate_content.side_effect = RuntimeError(
                "503 UNAVAILABLE: high demand"
            )
            fb_resp = self.client.post(
                "/api/summarize",
                json={"url": fake_web["video_url"], "mode": "gemini", "output_language": "te"},
            )
        self.assertEqual(fb_resp.status_code, 200)
        fb_data = fb_resp.get_json()
        self.assertTrue(fb_data["auto_fallback_from_503"])
        self.assertEqual(fb_data["item"]["mode_used"], "demo_extractive")
        self.assertIn("503 Auto-Fallback", fb_data["item"]["model_name"])

        # 2. If a real Gemini English analysis is already saved in SQLite, a 503 during Telugu switch reuses & translates it
        ok_json = {
            "executive_summary": "A curated guide to the top podcasts of 2026.",
            "simple_explanation": "This article picks standout audio shows of 2026.",
            "key_takeaways": ["Investigative and narrative podcasts lead 2026 picks."],
            "main_conclusion": "Independent storytelling remains strong.",
            "hr_learning_fit": ["Audio learning inspiration."],
            "timestamped_highlights": [{"timestamp": "P1", "seconds": 1, "highlight": "Audio highlights."}],
            "visual_observations": [],
            "spoken_observations": [],
            "technical_concepts": [],
            "action_items": ["Listen to one featured series."],
            "detected_topics": ["Podcasts"],
        }
        with patch.dict(os.environ, {"GEMINI_API_KEY": fake_secret}), patch(
            "app.fetch_web_page", return_value=fake_web
        ), patch("summarizer.genai.Client") as mock_client:
            mock_client.return_value.models.generate_content.return_value = SimpleNamespace(
                text=json.dumps(ok_json)
            )
            en_resp = self.client.post(
                "/api/summarize",
                json={"url": fake_web["video_url"], "mode": "gemini", "output_language": "en"},
            )
        self.assertEqual(en_resp.status_code, 200)

        with patch.dict(os.environ, {"GEMINI_API_KEY": fake_secret}), patch(
            "app.fetch_web_page", return_value=fake_web
        ), patch("summarizer.time.sleep"), patch("summarizer.genai.Client") as mock_client, patch(
            "summarizer.translate_texts_batch",
            side_effect=lambda texts, target_lang, source_lang="auto": (
                [f"[te] {t}" for t in texts],
                True,
                "Translated to Telugu.",
            ),
        ):
            mock_client.return_value.models.list.return_value = []
            mock_client.return_value.models.generate_content.side_effect = RuntimeError(
                "503 UNAVAILABLE: high demand"
            )
            te_resp = self.client.post(
                "/api/summarize",
                json={"url": fake_web["video_url"], "mode": "gemini", "output_language": "te"},
            )
        self.assertEqual(te_resp.status_code, 200)
        te_data = te_resp.get_json()
        self.assertTrue(te_data["auto_fallback_from_503"])
        self.assertEqual(te_data["item"]["mode_used"], "gemini")
        self.assertEqual(te_data["item"]["output_language"], "te")
        self.assertIn("saved", te_data["item"]["summary"]["translation_note"].lower())

    def test_regional_news_utf8_fallback_indic_tokenization_and_marathi_to_hindi(self):
        from summarizer import _tokenize, _translate_summary_dict
        from web_service import fetch_web_page

        # 1. Indic words with combining matras stay whole in _tokenize
        tokens = _tokenize("ప్రభుత్వం కొత్త విద్యా విధానం ప్రకటించింది संविधान प्रशिक्षण")
        self.assertIn("ప్రభుత్వం", tokens)
        self.assertIn("విధానం", tokens)
        self.assertIn("संविधान", tokens)
        self.assertIn("प्रशिक्षण", tokens)

        # 2. ISO-8859-1 HTTP header without charset=utf-8 still decodes UTF-8 Telugu news cleanly
        telugu_html = (
            '<html><head><title>ఈనాడు తాజా వార్తలు</title></head><body><article>'
            '<p>తెలంగాణ మరియు ఆంధ్రప్రదేశ్ రాష్ట్రాల్లో కొత్త సాంకేతిక విద్యా కార్యక్రమాలు ప్రారంభమయ్యాయి మరియు విద్యార్థులకు ప్రత్యేక శిక్షణ ఇస్తున్నారు.</p>'
            '<p>ఉపాధి అవకాశాలను మెరుగుపరిచేందుకు పలు విశ్వవిద్యాలయాలు పరిశ్రమలతో ఒప్పందాలు కుదుర్చుకున్నాయి అని అధికారులు తెలిపారు.</p>'
            '<p>ఈ కార్యక్రమంలో భాగంగా ప్రతి జిల్లాలో ఆధునిక డిజిటల్ ప్రయోగశాలలను ఏర్పాటు చేయనున్నట్లు ప్రకటించారు.</p>'
            '</article></body></html>'
        ).encode("utf-8")

        fake_resp = SimpleNamespace(
            status_code=200,
            url="https://www.eenadu.net/telugu-news/andhra-pradesh/test-story",
            headers={"Content-Type": "text/html"},
            encoding="ISO-8859-1",
            apparent_encoding="utf-8",
            content=telugu_html,
            text=telugu_html.decode("latin-1"),
        )
        with patch("web_service._check_robots_txt"), patch("web_service.requests.get", return_value=fake_resp):
            extracted = fetch_web_page("https://www.eenadu.net/telugu-news/andhra-pradesh/test-story")
        self.assertEqual(extracted["content_category"], "news_article")
        self.assertIn("తెలంగాణ", extracted["transcript_text"])

        # 3. Marathi news (Devanagari script) translating to Hindi must NOT skip translation
        marathi_summary = {
            "executive_summary": "महाराष्ट्र सरकारने नवीन शिक्षण धोरण जाहीर केले आहे आणि विद्यार्थ्यांसाठी प्रशिक्षण सुरू केले नाही.",
            "key_takeaways": ["राज्यातील शाळांमध्ये डिजिटल प्रयोगशाळा सुरू केल्या आहेत."],
        }
        with patch(
            "summarizer.translate_texts_batch",
            return_value=(["महाराष्ट्र सरकार ने नई शिक्षा नीति घोषित की है।", "स्कूलों में डिजिटल प्रयोगशालाएं शुरू की हैं।"], True, "Translated to Hindi."),
        ) as mock_tr:
            tr_res = _translate_summary_dict(marathi_summary, target_lang="hi", source_lang_hint="web")
        self.assertTrue(tr_res["translation_applied"])
        mock_tr.assert_called_once()

        # 4. _normalize_gemini_response auto-translates if Gemini leaves Urdu script in Hindi mode
        from summarizer import _normalize_gemini_response
        urdu_payload = {"content_category": "news_article", "title": "Urdu News", "segments": []}
        urdu_parsed = {
            "executive_summary": "انڈیا اور امریکہ کے درمیان حال ہی میں ایک عبوری تجارتی معاہدہ طے پایا ہے",
            "key_takeaways": ["تجارتی معاہدہ"],
            "main_conclusion": "اقتصادی تعاون بڑھے گا۔",
        }
        with patch(
            "summarizer.translate_texts_batch",
            side_effect=lambda texts, target_lang, source_lang="auto": (
                ["भारत और अमेरिका के बीच व्यापार समझौता हुआ।"] * len(texts),
                True,
                "Translated to Hindi.",
            ),
        ) as mock_fix:
            fixed = _normalize_gemini_response(
                parsed=urdu_parsed,
                transcript_payload=urdu_payload,
                chosen_model="gemini-3.1-flash-lite",
                style_desc="Brief",
                output_language="hi",
                frames_used=False,
                frame_analysis_status="",
            )
        self.assertIn("भारत", fixed["executive_summary"])
        mock_fix.assert_called_once()

    def test_dual_original_and_translated_transcripts_and_audio_caption_mismatch(self):
        # Example 1: Telugu audio + Telugu auto captions -> English output keeps BOTH Telugu original & English translation
        te_fetched = SimpleNamespace(
            language="Telugu (auto-generated)",
            language_code="te",
            is_generated=True,
            to_raw_data=lambda: [
                {"text": "ఈ వీడియోలో మనం గిట్ మరియు గిట్‌హబ్ గురించి నేర్చుకుందాం.", "start": 0.0, "duration": 5.0},
                {"text": "కోడ్‌ను సురక్షితంగా భద్రపరచడానికి ఇది చాలా ఉపయోగపడుతుంది.", "start": 5.0, "duration": 5.0},
            ],
        )
        te_track = SimpleNamespace(language="Telugu (auto-generated)", language_code="te", fetch=lambda: te_fetched)

        class TeList:
            def __iter__(self):
                return iter([te_track])

            def find_transcript(self, _langs):
                return te_track

        with patch("youtube_service.YouTubeTranscriptApi") as mock_api_cls, patch(
            "youtube_service.fetch_video_metadata",
            return_value={
                "video_id": "tevid123456",
                "video_url": "https://www.youtube.com/watch?v=tevid123456",
                "title": "Git & GitHub in Telugu",
                "author_name": "Telugu Dev",
                "thumbnail_url": "",
                "description": "",
                "metadata_available": True,
            },
        ), patch(
            "summarizer.translate_texts_batch",
            side_effect=lambda texts, target_lang, source_lang="auto": (
                ["In this video we learn Git and GitHub.", "This is very useful to save code safely."][: len(texts)],
                True,
                "Translated to English.",
            ),
        ):
            mock_api_cls.return_value.list.return_value = TeList()
            resp1 = self.client.post(
                "/api/summarize",
                json={"url": "https://www.youtube.com/watch?v=tevid123456", "mode": "demo", "output_language": "en"},
            )
        self.assertEqual(resp1.status_code, 200)
        it1 = resp1.get_json()["item"]
        self.assertEqual(it1["detected_spoken_language"], "Telugu")
        self.assertIn("Telugu", it1["transcript_language"])
        self.assertIn("గిట్", it1["transcript_segments"][0]["text"])
        self.assertIn("Git and GitHub", it1["summary"]["translated_segments"][0]["text"])

        # Example 2: Hindi audio (from metadata) + ONLY English captions -> must NOT assume captions match audio,
        # AND both Original Transcript (English) and Translated Transcript (English) must be populated
        en_fetched = SimpleNamespace(
            language="English",
            language_code="en",
            is_generated=False,
            to_raw_data=lambda: [
                {"text": "Today we will learn Python programming in Hindi.", "start": 0.0, "duration": 5.0},
                {"text": "Variables store values in memory for later use.", "start": 5.0, "duration": 5.0},
            ],
        )
        en_track = SimpleNamespace(language="English", language_code="en", fetch=lambda: en_fetched)

        class EnOnlyList:
            def __iter__(self):
                return iter([en_track])

            def find_transcript(self, _langs):
                return en_track

        with patch("youtube_service.YouTubeTranscriptApi") as mock_api_cls, patch(
            "youtube_service.fetch_video_metadata",
            return_value={
                "video_id": "hi_aud_en_c",
                "video_url": "https://www.youtube.com/watch?v=hi_aud_en_c",
                "title": "Learn Python in Hindi Complete Course",
                "author_name": "Hindi Coding",
                "thumbnail_url": "",
                "description": "Full Python tutorial explained in Hindi",
                "metadata_available": True,
            },
        ):
            mock_api_cls.return_value.list.return_value = EnOnlyList()
            resp2 = self.client.post(
                "/api/summarize",
                json={"url": "https://www.youtube.com/watch?v=hi_aud_en_c", "mode": "demo", "output_language": "en"},
            )
        self.assertEqual(resp2.status_code, 200)
        it2 = resp2.get_json()["item"]
        self.assertEqual(it2["detected_spoken_language"], "Hindi")
        self.assertEqual(it2["transcript_language"], "English")
        self.assertEqual(len(it2["transcript_segments"]), 2)
        self.assertEqual(len(it2["summary"]["translated_segments"]), 2)
        self.assertIn("Today we will learn Python", it2["transcript_segments"][0]["text"])

    def test_social_media_x_public_oembed_fb_unwrapping_and_honest_restrictions(self):
        from web_service import detect_social_platform, unwrap_redirect_url

        # 1. Platform detection & Facebook outbound share link unwrapping
        self.assertEqual(detect_social_platform("https://x.com/NASA/status/12345"), "X (Twitter)")
        self.assertEqual(detect_social_platform("https://www.facebook.com/reel/12345"), "Facebook")
        self.assertEqual(detect_social_platform("https://www.instagram.com/reel/abc/"), "Instagram")
        self.assertEqual(detect_social_platform("https://www.linkedin.com/jobs/view/999"), "LinkedIn")
        self.assertEqual(
            unwrap_redirect_url("https://l.facebook.com/l.php?u=https%3A%2F%2Fwww.bbc.com%2Fnews%2Fworld-123%3Ffbclid%3Dabc"),
            "https://www.bbc.com/news/world-123",
        )

        # 2. X (Twitter) public post via official oEmbed -> works cleanly & translates into Tamil
        oembed_json = {
            "url": "https://x.com/HRDaily/status/1234567890",
            "author_name": "HR Daily News",
            "html": (
                '<blockquote class="twitter-tweet"><p lang="en" dir="ltr">'
                "Breaking Workplace Update: Employers expand flexible learning stipends for 2027 hires."
                '</p>&mdash; HR Daily News (@HRDaily) '
                '<a href="https://x.com/HRDaily/status/1234567890">December 16, 2026</a></blockquote>'
            ),
        }
        mock_resp = SimpleNamespace(status_code=200, json=lambda: oembed_json)
        with patch("web_service.requests.get", return_value=mock_resp), patch(
            "summarizer.translate_texts_batch",
            side_effect=lambda texts, target_lang, source_lang="auto": (
                [f"தமிழ்: {t}" if t else "" for t in texts],
                True,
                "Translated to Tamil.",
            ),
        ):
            x_resp = self.client.post(
                "/api/summarize",
                json={"url": "https://x.com/HRDaily/status/1234567890", "mode": "demo", "output_language": "ta"},
            )
        self.assertEqual(x_resp.status_code, 200)
        x_item = x_resp.get_json()["item"]
        self.assertEqual(x_item["output_language"], "ta")
        self.assertIn("தமிழ்: ", x_item["summary"]["executive_summary"])
        self.assertIn("HR Daily News", x_item["author_name"])

        # 3. Facebook, Instagram, and LinkedIn restricted URLs return honest 422 fallback (never fabricate video/post)
        for social_url, plat in (
            ("https://www.facebook.com/FreeleyNews/videos/123456/", "Facebook"),
            ("https://www.instagram.com/reel/Cy12345/", "Instagram"),
            ("https://www.linkedin.com/jobs/view/3987654321/", "LinkedIn"),
        ):
            r = self.client.post("/api/summarize", json={"url": social_url, "mode": "demo", "output_language": "en"})
            self.assertEqual(r.status_code, 422)
            body = r.get_json()
            self.assertTrue(body["needs_fallback"])
            self.assertTrue(body["is_social_fallback"])
            self.assertEqual(body["social_platform"], plat)
            self.assertIn(plat, body["detail_reason"])
            self.assertIn("paste_transcript", body["fallback_options"])

        # 4. Pasting a short copied social joke / job / news snippet (>= 4 words) works in all modes
        paste_r = self.client.post(
            "/api/analyze-transcript",
            json={
                "title": "LinkedIn HR Job",
                "transcript_text": "Hiring Python Flask Engineer remote benefits provided.",
                "mode": "demo",
                "output_language": "en",
            },
        )
        self.assertEqual(paste_r.status_code, 200)
        self.assertIn("Hiring Python Flask Engineer", paste_r.get_json()["item"]["summary"]["executive_summary"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
