"""YouTube URL parsing, metadata lookup, transcript extraction, and offline HR sample demos."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import parse_qs, urlparse

import requests
from youtube_transcript_api import YouTubeTranscriptApi
from youtube_transcript_api._errors import (
    AgeRestricted,
    CouldNotRetrieveTranscript,
    InvalidVideoId,
    IpBlocked,
    NoTranscriptFound,
    PoTokenRequired,
    RequestBlocked,
    TranscriptsDisabled,
    VideoUnavailable,
    VideoUnplayable,
    YouTubeRequestFailed,
    YouTubeTranscriptApiException,
)

VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
WHITESPACE_RE = re.compile(r"\s+")

# Curated offline HR learning sample transcripts for Demonstration Mode.
# Clearly labeled as offline sample demos so real YouTube videos are never faked.
SAMPLE_DEMOS: dict[str, dict[str, Any]] = {
    "hr-onboarding": {
        "id": "hr-onboarding",
        "video_id": "DEMO_HR_001",
        "video_url": "offline://sample/hr-onboarding",
        "title": "Sample Demo: Structured 30-60-90 Day Employee Onboarding for HR Teams",
        "author_name": "Realtime-Vision Learn Fit (Offline HR Sample)",
        "thumbnail_url": "",
        "transcript_language": "English (Sample Demo)",
        "transcript_language_code": "en",
        "transcript_type": "sample_demo",
        "source_kind": "offline_sample",
        "segments": [
            {
                "start": 0.0,
                "duration": 18.0,
                "text": "Welcome to this HR training briefing on building a structured 30-60-90 day onboarding framework that improves new hire retention.",
            },
            {
                "start": 18.0,
                "duration": 22.0,
                "text": "Research across workplace learning shows that employees who experience a clear first ninety days reach full productivity significantly faster than those given ad-hoc orientation.",
            },
            {
                "start": 40.0,
                "duration": 24.0,
                "text": "During the first thirty days, focus on cultural clarity, tool readiness, compliance completion, and pairing every new hire with a peer onboarding buddy.",
            },
            {
                "start": 64.0,
                "duration": 26.0,
                "text": "In days thirty-one to sixty, shift from passive observation to guided ownership. Managers should schedule bi-weekly coaching check-ins and assign one scoped starter project.",
            },
            {
                "start": 90.0,
                "duration": 25.0,
                "text": "Between days sixty-one and ninety, evaluate role fit through measurable deliverables, gather two-way feedback on the hiring experience, and establish long-term upskilling goals.",
            },
            {
                "start": 115.0,
                "duration": 24.0,
                "text": "Finally, HR teams should track three core onboarding metrics: time to first contribution, thirty-day engagement pulse score, and six-month retention rate.",
            },
        ],
    },
    "hr-interviewing": {
        "id": "hr-interviewing",
        "video_id": "DEMO_HR_002",
        "video_url": "offline://sample/hr-interviewing",
        "title": "Sample Demo: Competency-Based Structured Interviewing & Bias Reduction",
        "author_name": "Realtime-Vision Learn Fit (Offline HR Sample)",
        "thumbnail_url": "",
        "transcript_language": "English (Sample Demo)",
        "transcript_language_code": "en",
        "transcript_type": "sample_demo",
        "source_kind": "offline_sample",
        "segments": [
            {
                "start": 0.0,
                "duration": 20.0,
                "text": "Structured competency interviewing replaces unstructured gut-feel conversations with consistent role-aligned evaluation rubrics.",
            },
            {
                "start": 20.0,
                "duration": 22.0,
                "text": "Before opening applications, hiring managers and HR partners should define four to five core competencies tied directly to day-to-day job performance.",
            },
            {
                "start": 42.0,
                "duration": 24.0,
                "text": "Every candidate should be asked the same core behavioral questions using the STAR method: Situation, Task, Action, and Result.",
            },
            {
                "start": 66.0,
                "duration": 24.0,
                "text": "To reduce affinity and confirmation bias, interviewers should record independent numeric rubric scores immediately after the call before joining any debrief discussion.",
            },
            {
                "start": 90.0,
                "duration": 22.0,
                "text": "Consistent scorecards also create fair documentation, improve candidate experience, and help talent acquisition teams audit which interview signals actually predict on-the-job success.",
            },
        ],
    },
}


class YouTubeTranscriptError(Exception):
    """Raised when a YouTube URL is invalid or captions cannot be retrieved."""

    def __init__(self, message: str, status_code: int = 400, reason_code: str = "transcript_error"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.reason_code = reason_code


def format_timestamp(seconds: float) -> str:
    """Format seconds as MM:SS or H:MM:SS."""
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def extract_video_id(url_or_id: str) -> str:
    """Extract an 11-character YouTube video ID from a URL or direct ID."""
    raw = (url_or_id or "").strip()
    if not raw:
        raise YouTubeTranscriptError("Please enter a YouTube video URL.", 400, "empty_url")

    if VIDEO_ID_RE.match(raw):
        return raw

    if "://" not in raw:
        raw = f"https://{raw}"

    parsed = urlparse(raw)
    host = (parsed.netloc or "").lower().split(":")[0]
    if host.startswith("www."):
        host = host[4:]

    allowed_hosts = {
        "youtube.com",
        "m.youtube.com",
        "music.youtube.com",
        "youtube-nocookie.com",
        "youtu.be",
    }
    if host not in allowed_hosts:
        raise YouTubeTranscriptError(
            "Please provide a valid YouTube URL (for example, https://www.youtube.com/watch?v=...).",
            400,
            "invalid_url",
        )

    candidate = ""
    path_parts = [p for p in parsed.path.split("/") if p]

    if host == "youtu.be":
        if path_parts:
            candidate = path_parts[0]
    else:
        query_v = parse_qs(parsed.query).get("v", [])
        if query_v:
            candidate = query_v[0]
        elif len(path_parts) >= 2 and path_parts[0] in {"shorts", "embed", "live", "v"}:
            candidate = path_parts[1]

    if not VIDEO_ID_RE.match(candidate):
        raise YouTubeTranscriptError(
            "Could not find a valid 11-character YouTube video ID in that URL.",
            400,
            "invalid_video_id",
        )
    return candidate


def fetch_video_metadata(video_id: str) -> dict[str, str]:
    """Fetch public YouTube title & channel via oEmbed without an API key."""
    watch_url = f"https://www.youtube.com/watch?v={video_id}"
    default_meta = {
        "title": f"YouTube Video ({video_id})",
        "author_name": "YouTube Creator",
        "thumbnail_url": f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
    }
    try:
        resp = requests.get(
            "https://www.youtube.com/oembed",
            params={"url": watch_url, "format": "json"},
            timeout=5,
        )
        if resp.status_code == 200:
            data = resp.json()
            return {
                "title": (data.get("title") or default_meta["title"]).strip(),
                "author_name": (data.get("author_name") or default_meta["author_name"]).strip(),
                "thumbnail_url": (data.get("thumbnail_url") or default_meta["thumbnail_url"]).strip(),
            }
    except requests.RequestException:
        pass
    return default_meta


def _clean_text(text: str) -> str:
    return WHITESPACE_RE.sub(" ", (text or "").replace("\n", " ")).strip()


def _build_transcript_payload(
    *,
    video_id: str,
    video_url: str,
    title: str,
    author_name: str,
    thumbnail_url: str,
    language: str,
    language_code: str,
    transcript_type: str,
    source_kind: str,
    raw_segments: list[dict[str, Any]],
    available_languages: list[str] | None = None,
) -> dict[str, Any]:
    segments: list[dict[str, Any]] = []
    plain_parts: list[str] = []
    max_end = 0.0

    for item in raw_segments:
        cleaned = _clean_text(str(item.get("text", "")))
        if not cleaned:
            continue
        start = float(item.get("start", 0.0) or 0.0)
        duration = float(item.get("duration", 0.0) or 0.0)
        max_end = max(max_end, start + duration)
        segments.append(
            {
                "start": round(start, 2),
                "duration": round(duration, 2),
                "timestamp": format_timestamp(start),
                "text": cleaned,
            }
        )
        plain_parts.append(cleaned)

    if not segments:
        raise YouTubeTranscriptError(
            "The transcript for this video is empty and contains no caption text.",
            422,
            "empty_transcript",
        )

    transcript_text = " ".join(plain_parts)
    word_count = len(transcript_text.split())

    return {
        "video_id": video_id,
        "video_url": video_url,
        "title": title,
        "author_name": author_name,
        "thumbnail_url": thumbnail_url,
        "transcript_language": language,
        "transcript_language_code": language_code,
        "transcript_type": transcript_type,
        "source_kind": source_kind,
        "segments": segments,
        "transcript_text": transcript_text,
        "word_count": word_count,
        "duration_seconds": int(round(max_end)),
        "available_languages": available_languages or [language_code],
    }


def get_sample_demo(sample_id: str) -> dict[str, Any]:
    """Return a built-in offline HR sample transcript payload."""
    sample = SAMPLE_DEMOS.get(sample_id)
    if sample is None:
        raise YouTubeTranscriptError("Selected offline sample demo was not found.", 404, "sample_not_found")
    return _build_transcript_payload(
        video_id=sample["video_id"],
        video_url=sample["video_url"],
        title=sample["title"],
        author_name=sample["author_name"],
        thumbnail_url=sample["thumbnail_url"],
        language=sample["transcript_language"],
        language_code=sample["transcript_language_code"],
        transcript_type=sample["transcript_type"],
        source_kind=sample["source_kind"],
        raw_segments=sample["segments"],
        available_languages=["en"],
    )


def list_sample_demos() -> list[dict[str, str]]:
    """Return metadata about built-in offline HR sample demos."""
    return [
        {
            "id": item["id"],
            "title": item["title"],
            "description": item["segments"][0]["text"],
        }
        for item in SAMPLE_DEMOS.values()
    ]


def fetch_youtube_transcript(url_or_id: str, preferred_language: str = "auto") -> dict[str, Any]:
    """Extract real available captions/transcript from a YouTube video."""
    video_id = extract_video_id(url_or_id)
    watch_url = f"https://www.youtube.com/watch?v={video_id}"
    api = YouTubeTranscriptApi()

    try:
        transcript_list = api.list(video_id)
        available = list(transcript_list)
        if not available:
            raise YouTubeTranscriptError(
                "No captions or transcripts are available for this video.",
                404,
                "no_transcript",
            )

        lang_priority: list[str] = []
        pref = (preferred_language or "auto").strip()
        if pref and pref.lower() != "auto":
            lang_priority.append(pref)
        for fallback_code in ("en", "en-US", "en-GB"):
            if fallback_code not in lang_priority:
                lang_priority.append(fallback_code)

        selected_transcript = None
        try:
            selected_transcript = transcript_list.find_transcript(lang_priority)
        except NoTranscriptFound:
            # Honestly pick the first available manual or generated caption track.
            selected_transcript = available[0]

        fetched = selected_transcript.fetch()
        raw_segments = fetched.to_raw_data()
        transcript_type = "auto_generated" if fetched.is_generated else "manual"
        available_languages = [f"{t.language} ({t.language_code})" for t in available]

    except YouTubeTranscriptError:
        raise
    except TranscriptsDisabled as exc:
        raise YouTubeTranscriptError(
            "Captions/transcripts are disabled by the uploader for this YouTube video.",
            422,
            "transcripts_disabled",
        ) from exc
    except NoTranscriptFound as exc:
        raise YouTubeTranscriptError(
            "No captions or transcripts were found for this video.",
            404,
            "no_transcript",
        ) from exc
    except (VideoUnavailable, VideoUnplayable, InvalidVideoId) as exc:
        raise YouTubeTranscriptError(
            "This YouTube video is unavailable, private, or unplayable.",
            404,
            "video_unavailable",
        ) from exc
    except AgeRestricted as exc:
        raise YouTubeTranscriptError(
            "This YouTube video is age-restricted and its captions cannot be accessed without authentication.",
            403,
            "age_restricted",
        ) from exc
    except (IpBlocked, RequestBlocked, PoTokenRequired) as exc:
        raise YouTubeTranscriptError(
            "YouTube temporarily blocked caption requests from this network/IP. Try again later or use an Offline HR Sample Demo.",
            503,
            "youtube_blocked",
        ) from exc
    except (YouTubeRequestFailed, CouldNotRetrieveTranscript, YouTubeTranscriptApiException, requests.RequestException) as exc:
        raise YouTubeTranscriptError(
            f"Could not retrieve captions from YouTube ({type(exc).__name__}). Check your internet connection or verify the video has captions.",
            502,
            "youtube_request_failed",
        ) from exc

    meta = fetch_video_metadata(video_id)
    return _build_transcript_payload(
        video_id=video_id,
        video_url=watch_url,
        title=meta["title"],
        author_name=meta["author_name"],
        thumbnail_url=meta["thumbnail_url"],
        language=fetched.language,
        language_code=fetched.language_code,
        transcript_type=transcript_type,
        source_kind="youtube_live",
        raw_segments=raw_segments,
        available_languages=available_languages,
    )
