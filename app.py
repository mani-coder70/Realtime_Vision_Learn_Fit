"""Flask web application for Realtime-Vision Learn Fit Multi-Source AI Link Analyzer (CSE-2261)."""

from __future__ import annotations

import mimetypes
import os
import platform
import sqlite3
import tempfile
import threading
import webbrowser
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, render_template, request
from werkzeug.utils import secure_filename

from audio_service import (
    AudioTranscriptionError,
    transcribe_media_file_with_speech_recognition,
)
from config import (
    HOST,
    PORT,
    PROJECT_ID,
    PROJECT_NAME,
    SECRET_KEY,
    UPLOAD_TEMP_DIR,
    get_gemini_diagnostics,
    is_gemini_configured,
)
from database import (
    clear_summaries,
    delete_summary,
    find_latest_gemini_summary,
    get_stats,
    get_summary,
    init_db,
    list_summaries,
    save_summary,
)
from summarizer import (
    SUPPORTED_OUTPUT_LANGUAGES,
    SummarizerError,
    analyze_uploaded_video_with_gemini,
    generate_summary,
    is_transient_gemini_outage,
    normalize_output_language,
    summarize_demo_extractive,
    test_gemini_text_connection,
    translate_cached_gemini_summary,
    try_gemini_youtube_multimodal_fallback,
)
from web_service import (
    SAMPLE_WEB_DEMOS,
    WebPageError,
    detect_social_platform,
    fetch_web_page,
    get_sample_web_demo,
    list_sample_web_demos,
    unwrap_redirect_url,
)
from youtube_service import (
    YouTubeTranscriptError,
    build_manual_transcript_payload,
    fetch_youtube_transcript,
    get_sample_demo,
    is_youtube_url,
    list_sample_demos,
)

ALLOWED_MEDIA_EXTENSIONS = {".mp4", ".webm", ".mov", ".m4v", ".avi", ".mkv", ".mp3", ".wav", ".m4a", ".ogg", ".flac"}
MAX_UPLOAD_BYTES = 200 * 1024 * 1024  # 200 MB


def _all_sample_demos() -> list[dict[str, str]]:
    return list_sample_demos() + list_sample_web_demos()


def _resolve_analysis_method(source_data: dict[str, Any]) -> str:
    kind = source_data.get("source_kind", "")
    if kind == "youtube_live":
        return "method_1_captions"
    if kind == "youtube_multimodal":
        return "method_2_multimodal"
    if kind == "uploaded_audio_stt":
        return "method_2_speech_to_text"
    if kind == "uploaded_video":
        return "uploaded_video"
    if kind == "manual_transcript":
        return "manual_transcript"
    if kind == "web_live":
        return "web_extraction"
    return "offline_sample"


def _persist_result(
    source_data: dict[str, Any],
    summary_data: dict[str, Any],
    style: str,
    output_language: str,
    db_path,
) -> dict[str, Any]:
    return save_summary(
        {
            "video_id": source_data["video_id"],
            "video_url": source_data["video_url"],
            "content_category": source_data.get("content_category", "youtube_video"),
            "output_language": normalize_output_language(output_language),
            "analysis_method": _resolve_analysis_method(source_data),
            "detected_spoken_language": source_data.get("detected_spoken_language", ""),
            "title": source_data["title"],
            "author_name": source_data["author_name"],
            "publisher": source_data.get("publisher", ""),
            "published_at": source_data.get("published_at", ""),
            "thumbnail_url": source_data["thumbnail_url"],
            "transcript_language": source_data["transcript_language"],
            "transcript_type": source_data["transcript_type"],
            "source_kind": source_data["source_kind"],
            "summary_style": style,
            "mode_used": summary_data["mode_used"],
            "model_name": summary_data["model_name"],
            "word_count": source_data["word_count"],
            "duration_seconds": source_data["duration_seconds"],
            "summary": summary_data,
            "transcript_text": source_data["transcript_text"],
            "transcript_segments": source_data["segments"],
        },
        db_path=db_path,
    )


def create_app(db_path=None) -> Flask:
    """Create and configure the Flask application."""
    app = Flask(__name__)
    app.config["SECRET_KEY"] = SECRET_KEY
    app.config["DB_PATH"] = db_path
    app.config["JSON_AS_ASCII"] = False
    app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES

    init_db(db_path=db_path)

    def _db():
        return app.config.get("DB_PATH")

    @app.get("/")
    def index():
        diag = get_gemini_diagnostics()
        return render_template(
            "index.html",
            project_name=PROJECT_NAME,
            project_id=PROJECT_ID,
            gemini_configured=diag["gemini_configured"],
            gemini_model=diag["gemini_model"],
            gemini_diagnostics=diag,
            sample_demos=_all_sample_demos(),
            output_languages=SUPPORTED_OUTPUT_LANGUAGES,
        )

    @app.get("/api/health")
    def api_health():
        return jsonify({"status": "ok", "project_id": PROJECT_ID})

    @app.post("/api/gemini/test")
    def api_gemini_test():
        """Verify Gemini text generation using the configured .env API key."""
        try:
            result = test_gemini_text_connection()
            return jsonify(result)
        except SummarizerError as exc:
            return jsonify({"ok": False, "error": exc.message}), exc.status_code

    @app.get("/api/status")
    def api_status():
        diag = get_gemini_diagnostics()
        return jsonify(
            {
                "project_name": PROJECT_NAME,
                "project_id": PROJECT_ID,
                "gemini_configured": diag["gemini_configured"],
                "gemini_model": diag["gemini_model"],
                "gemini_diagnostics": diag,
                "supported_languages": [
                    {"code": k, "name": v} for k, v in SUPPORTED_OUTPUT_LANGUAGES.items()
                ],
                "python_version": platform.python_version(),
                "sqlite_version": sqlite3.sqlite_version,
                "stats": get_stats(db_path=_db()),
                "sample_demos": _all_sample_demos(),
            }
        )

    @app.post("/api/summarize")
    def api_summarize():
        payload: dict[str, Any] = request.get_json(silent=True) or {}
        url = str(payload.get("url") or "").strip()
        sample_id = str(payload.get("sample_id") or "").strip()
        mode = str(payload.get("mode") or "auto").strip().lower()
        style = str(payload.get("style") or "executive").strip().lower()
        raw_lang = str(payload.get("output_language") or payload.get("language") or "en").strip().lower()
        output_language = normalize_output_language(raw_lang)

        if style not in {"executive", "detailed", "actionable"}:
            style = "executive"
        if mode not in {"auto", "demo", "gemini"}:
            mode = "auto"

        if mode == "gemini" and not is_gemini_configured():
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": (
                            "Cloud Engine Mode was selected, but no Cloud API key is configured in your .env file. "
                            "Add a free-tier Cloud API key in .env or switch to Demo Mode."
                        ),
                        "reason_code": "gemini_not_configured",
                        "can_switch_to_demo": True,
                    }
                ),
                400,
            )

        method2_reason = ""
        try:
            if sample_id:
                if sample_id in SAMPLE_WEB_DEMOS:
                    source_data = get_sample_web_demo(sample_id)
                else:
                    source_data = get_sample_demo(sample_id)
            else:
                url = unwrap_redirect_url(url)
                if is_youtube_url(url):
                    try:
                        # Method 1: YouTube WITH captions (prefers Hindi on Hindi videos, or output_language/en/hi/te).
                        source_data = fetch_youtube_transcript(url, preferred_language=output_language)
                    except YouTubeTranscriptError as yt_exc:
                        # Method 2: YouTube WITHOUT captions -> automatically try Gemini audio/video understanding when configured.
                        if yt_exc.can_fallback and yt_exc.metadata and mode in {"auto", "gemini"}:
                            if is_gemini_configured():
                                mm_result, method2_reason = try_gemini_youtube_multimodal_fallback(
                                    yt_exc.metadata,
                                    summary_style=style,
                                    output_language=output_language,
                                )
                                if mm_result is not None:
                                    mm_source, mm_summary = mm_result
                                    saved_mm = _persist_result(
                                        mm_source, mm_summary, style, output_language, _db()
                                    )
                                    return jsonify(
                                        {
                                            "ok": True,
                                            "item": saved_mm,
                                            "stats": get_stats(db_path=_db()),
                                            "workflow_steps": [
                                                {"step": "1. YouTube URL Validated", "status": "done", "detail": mm_source["video_id"]},
                                                {"step": "2. Video Metadata Retrieved", "status": "done", "detail": mm_source["title"]},
                                                {"step": "3. Spoken Language Detected", "status": "done", "detail": mm_source.get("detected_spoken_language", "Unknown")},
                                                {"step": "4. Method 1 (Captions)", "status": "skipped", "detail": "Captions unavailable; switched automatically to Method 2"},
                                                {"step": "5. Method 2 (Audio/Video Analysis)", "status": "done", "detail": method2_reason},
                                            ],
                                        }
                                    )
                            else:
                                method2_reason = "Cloud API key is not configured in .env for automatic YouTube audio/video analysis."
                        elif yt_exc.can_fallback and mode == "demo":
                            method2_reason = "Demonstration Mode was selected; automatic Cloud Engine audio/video analysis was skipped."
                        raise
                else:
                    source_data = fetch_web_page(url)

            auto_fallback_503 = False
            try:
                summary_data = generate_summary(
                    source_data,
                    mode=mode,
                    summary_style=style,
                    output_language=output_language,
                )
            except SummarizerError as sum_exc:
                err_low = sum_exc.message.lower()
                is_auth_err = any(k in err_low for k in ("invalid or unauthorized", "api_key_invalid", "401", "403"))
                # 1. If we already saved a real Gemini analysis of this exact link, translate it cleanly on any non-auth failure.
                cached_gemini = (
                    None
                    if is_auth_err
                    else find_latest_gemini_summary(
                        source_data.get("video_url", ""),
                        summary_style=style,
                        db_path=_db(),
                    )
                )
                if cached_gemini is not None:
                    summary_data = translate_cached_gemini_summary(
                        cached_gemini,
                        source_data,
                        target_lang=output_language,
                    )
                    auto_fallback_503 = True
                elif is_transient_gemini_outage(sum_exc) or any(
                    parse_err in err_low for parse_err in ("expecting", "delimiter", "unterminated string", "json")
                ):
                    # 2. Honest fallback on REAL extracted article/captions instead of crashing on 503/504/timeout/JSON glitch.
                    summary_data = summarize_demo_extractive(
                        source_data,
                        summary_style=style,
                        output_language=output_language,
                    )
                    summary_data["mode_label"] = "Free Local Engine (Auto-Fallback — Cloud Server Busy 503)"
                    summary_data["model_name"] = "Local Extractive NLP Engine (503 Auto-Fallback)"
                    base_note = str(summary_data.get("translation_note") or "").strip()
                    summary_data["translation_note"] = (
                        f"{base_note} · Cloud servers were temporarily overloaded (503), so real extracted text was summarized locally."
                        if base_note
                        else "Cloud servers were temporarily overloaded (503), so real extracted text was summarized locally."
                    )
                    auto_fallback_503 = True
                else:
                    raise

            saved = _persist_result(source_data, summary_data, style, output_language, _db())
            workflow_steps = []
            if source_data.get("source_kind") == "youtube_live":
                workflow_steps = [
                    {"step": "1. YouTube URL Validated", "status": "done", "detail": source_data["video_id"]},
                    {"step": "2. Video Metadata Retrieved", "status": "done", "detail": source_data["title"]},
                    {"step": "3. Spoken Language Detected", "status": "done", "detail": source_data.get("detected_spoken_language", "Unknown")},
                    {"step": "4. Method 1 (Captions)", "status": "done", "detail": f"Extracted {len(source_data.get('segments', []))} caption segments"},
                    {"step": "5. Translation & Summary", "status": "done", "detail": f"Output ready in {SUPPORTED_OUTPUT_LANGUAGES[output_language]}"},
                ]
            return jsonify(
                {
                    "ok": True,
                    "item": saved,
                    "stats": get_stats(db_path=_db()),
                    "workflow_steps": workflow_steps,
                    "auto_fallback_from_503": auto_fallback_503,
                }
            )
        except YouTubeTranscriptError as exc:
            meta = exc.metadata or {}
            spoken_lang = str(meta.get("detected_spoken_language") or "Unknown")
            gemini_ready = is_gemini_configured()
            if not method2_reason:
                method2_reason = (
                    "Method 2 could not access the video stream directly."
                    if gemini_ready
                    else "Cloud API key is not configured in .env (required for automatic YouTube audio/video analysis)."
                )
            detail_map = {
                "transcripts_disabled": f"Method 1 failed: captions/subtitles are disabled by the uploader. Method 2: {method2_reason}",
                "no_transcript": f"Method 1 failed: no manual or auto-generated captions were found. Method 2: {method2_reason}",
                "age_restricted": "This video is age-restricted and its captions/media cannot be accessed without sign-in.",
                "youtube_blocked": f"Method 1 failed: YouTube temporarily blocked caption requests from this network. Method 2: {method2_reason}",
                "youtube_request_failed": f"Method 1 failed: could not retrieve captions from YouTube right now. Method 2: {method2_reason}",
            }
            workflow_steps = []
            if exc.can_fallback:
                workflow_steps = [
                    {"step": "1. YouTube URL Validated", "status": "done", "detail": str(meta.get("video_id") or "")},
                    {
                        "step": "2. Video Metadata Retrieved",
                        "status": "done" if meta.get("metadata_available") else "failed",
                        "detail": str(meta.get("title") or "Metadata unavailable"),
                    },
                    {"step": "3. Spoken Language Detected", "status": "done" if spoken_lang != "Unknown" else "skipped", "detail": spoken_lang},
                    {"step": "4. Method 1 (YouTube Captions)", "status": "failed", "detail": exc.message},
                    {"step": "5. Method 2 (Automatic Audio/Video Engine)", "status": "failed", "detail": method2_reason},
                ]
            return (
                jsonify(
                    {
                        "ok": False,
                        "needs_fallback": bool(exc.can_fallback),
                        "error": (
                            "Captions are unavailable for this video. Choose another available analysis method."
                            if exc.can_fallback
                            else exc.message
                        ),
                        "detail_reason": detail_map.get(exc.reason_code, exc.message),
                        "reason_code": exc.reason_code,
                        "missing_config": "" if gemini_ready else "GEMINI_API_KEY",
                        "detected_spoken_language": spoken_lang,
                        "method2_status": method2_reason,
                        "workflow_steps": workflow_steps,
                        "metadata": exc.metadata,
                        "gemini_configured": gemini_ready,
                        "fallback_options": (
                            ["upload_video", "paste_transcript", "view_info", "retry"]
                            if exc.can_fallback
                            else []
                        ),
                    }
                ),
                exc.status_code,
            )
        except WebPageError as exc:
            platform = exc.social_platform or detect_social_platform(url)
            if exc.reason_code == "social_platform_restricted" and platform:
                return (
                    jsonify(
                        {
                            "ok": False,
                            "needs_fallback": True,
                            "is_social_fallback": True,
                            "social_platform": platform,
                            "error": f"{platform} Link Detected — Direct Reading Restricted",
                            "detail_reason": exc.message,
                            "reason_code": exc.reason_code,
                            "missing_config": "",
                            "metadata": {
                                "title": f"{platform} Post / News / Job",
                                "author_name": platform,
                                "video_url": url,
                                "metadata_available": False,
                            },
                            "workflow_steps": [
                                {"step": "1. Link Validated", "status": "done", "detail": f"Detected {platform} link"},
                                {
                                    "step": "2. Platform Access Policy Check",
                                    "status": "failed",
                                    "detail": f"{platform} restricts unauthenticated automated post/video extraction without login or official API approval",
                                },
                                {
                                    "step": "3. Ready Options",
                                    "status": "done",
                                    "detail": "Paste copied post/news/joke/job text below or upload a permitted video file (works in all 4 languages)",
                                },
                            ],
                            "fallback_options": ["paste_transcript", "upload_video"],
                        }
                    ),
                    exc.status_code,
                )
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
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": exc.message,
                        "reason_code": "summarizer_error",
                        "can_switch_to_demo": True,
                    }
                ),
                exc.status_code,
            )
        except Exception:
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": "An unexpected server error occurred while analyzing this link.",
                        "reason_code": "internal_error",
                    }
                ),
                500,
            )

    @app.post("/api/analyze-transcript")
    def api_analyze_transcript():
        """Fallback Option B: Analyze a transcript manually pasted by the user."""
        payload: dict[str, Any] = request.get_json(silent=True) or {}
        transcript_text = str(payload.get("transcript_text") or "").strip()
        title = str(payload.get("title") or "").strip()
        author_name = str(payload.get("author_name") or "").strip()
        video_url = str(payload.get("video_url") or "").strip()
        video_id = str(payload.get("video_id") or "").strip()
        thumbnail_url = str(payload.get("thumbnail_url") or "").strip()
        mode = str(payload.get("mode") or "auto").strip().lower()
        style = str(payload.get("style") or "executive").strip().lower()
        output_language = normalize_output_language(
            str(payload.get("output_language") or payload.get("language") or "en")
        )

        if style not in {"executive", "detailed", "actionable"}:
            style = "executive"
        if mode not in {"auto", "demo", "gemini"}:
            mode = "auto"

        try:
            source_data = build_manual_transcript_payload(
                transcript_text=transcript_text,
                title=title,
                author_name=author_name,
                video_url=video_url,
                video_id=video_id,
                thumbnail_url=thumbnail_url,
            )
            summary_data = generate_summary(
                source_data,
                mode=mode,
                summary_style=style,
                output_language=output_language,
            )
            saved = _persist_result(source_data, summary_data, style, output_language, _db())
            return jsonify({"ok": True, "item": saved, "stats": get_stats(db_path=_db())})
        except YouTubeTranscriptError as exc:
            return jsonify({"ok": False, "error": exc.message, "reason_code": exc.reason_code}), exc.status_code
        except SummarizerError as exc:
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": exc.message,
                        "reason_code": "summarizer_error",
                        "can_switch_to_demo": True,
                    }
                ),
                exc.status_code,
            )

    @app.post("/api/analyze-upload")
    def api_analyze_upload():
        """Fallback Option A: Analyze a user-uploaded video or audio file via Gemini or free Speech-to-Text."""
        permission = str(request.form.get("permission_confirmed") or "").strip().lower()
        if permission not in {"true", "1", "yes", "on"}:
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": "Please confirm that you own or have permission to analyze this video/audio file.",
                        "reason_code": "permission_required",
                    }
                ),
                400,
            )

        uploaded = request.files.get("video")
        if uploaded is None or not uploaded.filename:
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": "Please choose a video or audio file (.mp4, .webm, .mov, .mp3, .wav, .m4a) to upload.",
                        "reason_code": "missing_file",
                    }
                ),
                400,
            )

        safe_name = secure_filename(uploaded.filename) or "uploaded_media.mp4"
        ext = Path(safe_name).suffix.lower()
        if ext not in ALLOWED_MEDIA_EXTENSIONS:
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": f"Unsupported media format '{ext or 'unknown'}'. Supported formats: {', '.join(sorted(ALLOWED_MEDIA_EXTENSIONS))}.",
                        "reason_code": "unsupported_video_format",
                    }
                ),
                400,
            )

        title = str(request.form.get("title") or Path(safe_name).stem).strip()
        video_url = str(request.form.get("video_url") or "").strip()
        video_id = str(request.form.get("video_id") or "UPLOADED_MEDIA").strip()
        mode = str(request.form.get("mode") or "auto").strip().lower()
        audio_language = str(request.form.get("audio_language") or "hi").strip().lower()
        style = str(request.form.get("style") or "executive").strip().lower()
        output_language = normalize_output_language(
            str(request.form.get("output_language") or request.form.get("language") or "en")
        )
        if style not in {"executive", "detailed", "actionable"}:
            style = "executive"
        if mode not in {"auto", "demo", "gemini"}:
            mode = "auto"

        if mode == "gemini" and not is_gemini_configured():
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": (
                            "Cloud Engine Mode was selected for uploaded media, but no Cloud API key is configured in .env. "
                            "Switch to Auto or Demonstration Mode to use free Speech-to-Text instead."
                        ),
                        "reason_code": "gemini_not_configured",
                    }
                ),
                400,
            )

        mime_type = uploaded.mimetype or mimetypes.guess_type(safe_name)[0] or "video/mp4"
        UPLOAD_TEMP_DIR.mkdir(parents=True, exist_ok=True)
        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=ext, dir=str(UPLOAD_TEMP_DIR)) as tmp:
                tmp_path = Path(tmp.name)
            uploaded.save(str(tmp_path))

            if is_gemini_configured() and mode in {"auto", "gemini"}:
                source_data, summary_data = analyze_uploaded_video_with_gemini(
                    file_path=tmp_path,
                    mime_type=mime_type,
                    title=title,
                    video_url=video_url,
                    video_id=video_id,
                    summary_style=style,
                    output_language=output_language,
                )
            else:
                source_data = transcribe_media_file_with_speech_recognition(
                    file_path=tmp_path,
                    title=title,
                    audio_language=audio_language,
                    video_url=video_url,
                    video_id=video_id,
                )
                summary_data = generate_summary(
                    source_data,
                    mode="demo",
                    summary_style=style,
                    output_language=output_language,
                )

            saved = _persist_result(source_data, summary_data, style, output_language, _db())
            return jsonify({"ok": True, "item": saved, "stats": get_stats(db_path=_db())})
        except AudioTranscriptionError as exc:
            return jsonify({"ok": False, "error": exc.message, "reason_code": exc.reason_code}), exc.status_code
        except SummarizerError as exc:
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": exc.message,
                        "reason_code": "summarizer_error",
                        "can_switch_to_demo": True,
                    }
                ),
                exc.status_code,
            )
        except Exception:
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": "An unexpected error occurred while processing the uploaded file.",
                        "reason_code": "upload_error",
                    }
                ),
                500,
            )
        finally:
            if tmp_path is not None and tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass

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
