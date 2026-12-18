"""Flask web application for Realtime-Vision Learn Fit for Human Resources (CSE-2261)."""

from __future__ import annotations

import os
import platform
import sqlite3
import threading
import webbrowser
from typing import Any

from flask import Flask, jsonify, render_template, request

from config import (
    DEFAULT_GEMINI_MODEL,
    HOST,
    PORT,
    PROJECT_ID,
    PROJECT_NAME,
    SECRET_KEY,
    is_gemini_configured,
)
from database import (
    clear_summaries,
    delete_summary,
    get_stats,
    get_summary,
    init_db,
    list_summaries,
    save_summary,
)
from summarizer import SummarizerError, generate_summary
from youtube_service import (
    YouTubeTranscriptError,
    fetch_youtube_transcript,
    get_sample_demo,
    list_sample_demos,
)


def create_app(db_path=None) -> Flask:
    """Create and configure the Flask application."""
    app = Flask(__name__)
    app.config["SECRET_KEY"] = SECRET_KEY
    app.config["DB_PATH"] = db_path
    app.config["JSON_AS_ASCII"] = False

    init_db(db_path=db_path)

    def _db():
        return app.config.get("DB_PATH")

    @app.get("/")
    def index():
        return render_template(
            "index.html",
            project_name=PROJECT_NAME,
            project_id=PROJECT_ID,
            gemini_configured=is_gemini_configured(),
            gemini_model=DEFAULT_GEMINI_MODEL,
            sample_demos=list_sample_demos(),
        )

    @app.get("/api/health")
    def api_health():
        return jsonify({"status": "ok", "project_id": PROJECT_ID})

    @app.get("/api/status")
    def api_status():
        return jsonify(
            {
                "project_name": PROJECT_NAME,
                "project_id": PROJECT_ID,
                "gemini_configured": is_gemini_configured(),
                "gemini_model": DEFAULT_GEMINI_MODEL,
                "python_version": platform.python_version(),
                "sqlite_version": sqlite3.sqlite_version,
                "stats": get_stats(db_path=_db()),
                "sample_demos": list_sample_demos(),
            }
        )

    @app.post("/api/summarize")
    def api_summarize():
        payload: dict[str, Any] = request.get_json(silent=True) or {}
        url = str(payload.get("url") or "").strip()
        sample_id = str(payload.get("sample_id") or "").strip()
        mode = str(payload.get("mode") or "auto").strip().lower()
        style = str(payload.get("style") or "executive").strip().lower()
        language = str(payload.get("language") or "auto").strip()

        if style not in {"executive", "detailed", "actionable"}:
            style = "executive"
        if mode not in {"auto", "demo", "gemini"}:
            mode = "auto"

        try:
            if sample_id:
                transcript_data = get_sample_demo(sample_id)
            else:
                transcript_data = fetch_youtube_transcript(url, preferred_language=language)

            summary_data = generate_summary(
                transcript_data,
                mode=mode,
                summary_style=style,
            )

            saved = save_summary(
                {
                    "video_id": transcript_data["video_id"],
                    "video_url": transcript_data["video_url"],
                    "title": transcript_data["title"],
                    "author_name": transcript_data["author_name"],
                    "thumbnail_url": transcript_data["thumbnail_url"],
                    "transcript_language": transcript_data["transcript_language"],
                    "transcript_type": transcript_data["transcript_type"],
                    "source_kind": transcript_data["source_kind"],
                    "summary_style": style,
                    "mode_used": summary_data["mode_used"],
                    "model_name": summary_data["model_name"],
                    "word_count": transcript_data["word_count"],
                    "duration_seconds": transcript_data["duration_seconds"],
                    "summary": summary_data,
                    "transcript_text": transcript_data["transcript_text"],
                    "transcript_segments": transcript_data["segments"],
                },
                db_path=_db(),
            )
            return jsonify({"ok": True, "item": saved, "stats": get_stats(db_path=_db())})
        except YouTubeTranscriptError as exc:
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": exc.message,
                        "reason_code": exc.reason_code,
                    }
                ),
                exc.status_code,
            )
        except SummarizerError as exc:
            return jsonify({"ok": False, "error": exc.message, "reason_code": "summarizer_error"}), exc.status_code
        except Exception:
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": "An unexpected server error occurred while summarizing.",
                        "reason_code": "internal_error",
                    }
                ),
                500,
            )

    @app.get("/api/history")
    def api_history_list():
        search = request.args.get("q", "")
        try:
            limit = max(1, min(200, int(request.args.get("limit", "50"))))
        except ValueError:
            limit = 50
        items = list_summaries(search=search, limit=limit, db_path=_db())
        return jsonify({"ok": True, "items": items, "stats": get_stats(db_path=_db())})

    @app.get("/api/history/<int:summary_id>")
    def api_history_detail(summary_id: int):
        item = get_summary(summary_id, db_path=_db())
        if item is None:
            return jsonify({"ok": False, "error": "Summary record not found."}), 404
        return jsonify({"ok": True, "item": item})

    @app.delete("/api/history/<int:summary_id>")
    def api_history_delete(summary_id: int):
        deleted = delete_summary(summary_id, db_path=_db())
        if not deleted:
            return jsonify({"ok": False, "error": "Summary record not found."}), 404
        return jsonify({"ok": True, "stats": get_stats(db_path=_db())})

    @app.post("/api/history/clear")
    def api_history_clear():
        removed = clear_summaries(db_path=_db())
        return jsonify({"ok": True, "removed": removed, "stats": get_stats(db_path=_db())})

    return app


app = create_app()


if __name__ == "__main__":
    if os.environ.get("OPEN_BROWSER") == "1":
        threading.Timer(1.2, lambda: webbrowser.open(f"http://{HOST}:{PORT}")).start()
    app.run(host=HOST, port=PORT, debug=False, use_reloader=False)
