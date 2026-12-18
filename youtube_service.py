"""YouTube URL parsing, metadata lookup, transcript extraction, and offline HR sample demos."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import parse_qs, urlparse

import requests
from bs4 import BeautifulSoup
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
        "content_category": "youtube_video",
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
    "yoga-desk-stretch": {
        "id": "yoga-desk-stretch",
        "video_id": "DEMO_YOGA_001",
        "video_url": "offline://sample/yoga-desk-stretch",
        "content_category": "yoga_video",
        "title": "Sample Yoga Demo: 5-Minute Morning Spine & Desk Relief Yoga Flow",
        "author_name": "Mindful Movement Studio (Offline Yoga Sample)",
        "thumbnail_url": "",
        "transcript_language": "English (Sample Yoga Demo)",
        "transcript_language_code": "en",
        "transcript_type": "sample_demo",
        "source_kind": "offline_sample",
        "segments": [
            {
                "start": 0.0,
                "duration": 20.0,
                "text": "Welcome to your yoga mat for a gentle five-minute mobility sequence. Start in Mountain Pose (Tadasana) with feet hip-width apart, shoulders relaxed down, and take three slow breaths.",
            },
            {
                "start": 20.0,
                "duration": 25.0,
                "text": "Next, move into Cat-Cow Pose on hands and knees. Inhale as you drop your belly and lift your chest for Cow Pose, then exhale as you round your spine toward the ceiling for Cat Pose.",
            },
            {
                "start": 45.0,
                "duration": 28.0,
                "text": "Tuck your toes and press your hips up and back into Downward Facing Dog. Keep a slight bend in your knees, spread your fingers wide, and lengthen through your spine.",
            },
            {
                "start": 73.0,
                "duration": 26.0,
                "text": "Lower your knees gently to the mat and sit your hips back toward your heels for Child's Pose (Balasana). Walk your fingertips forward and rest your forehead down for five steady breaths.",
            },
            {
                "start": 99.0,
                "duration": 22.0,
                "text": "Come up to a comfortable Seated Twist. Place your right hand behind your hip, inhale to lengthen your spine, and exhale as you twist gently to the right before switching sides.",
            },
        ],
    },
}

YOGA_TITLE_KEYWORDS = {
    "yoga",
    "asana",
    "pranayama",
    "vinyasa",
    "hatha",
    "yin yoga",
    "surya namaskar",
    "sun salutation",
    "yoga flow",
    "yoga stretch",
    "योग",
    "आसन",
    "प्राणायाम",
    "योगा",
    "సూర్య నమస్కారం",
}

YOGA_TRANSCRIPT_TERMS = {
    "yoga",
    "yoga mat",
    "mountain pose",
    "tadasana",
    "downward dog",
    "downward facing dog",
    "child's pose",
    "balasana",
    "cobra pose",
    "bhujangasana",
    "cat-cow",
    "cat cow",
    "warrior",
    "virabhadrasana",
    "tree pose",
    "vrikshasana",
    "plank pose",
    "savasana",
    "corpse pose",
    "seated twist",
    "triangle pose",
    "bridge pose",
    "pigeon pose",
    "sun salutation",
    "surya namaskar",
    "inhale",
    "exhale",
    "योग",
    "आसन",
    "प्राणायाम",
    "शवासन",
    "తాడాసన",
    "ఆసనం",
    "శ్వాస",
}


class YouTubeTranscriptError(Exception):
    """Raised when a YouTube URL is invalid or captions cannot be retrieved."""

    def __init__(
        self,
        message: str,
        status_code: int = 400,
        reason_code: str = "transcript_error",
        metadata: dict[str, Any] | None = None,
        can_fallback: bool = False,
    ):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.reason_code = reason_code
        self.metadata = metadata
        self.can_fallback = can_fallback


def format_timestamp(seconds: float) -> str:
    """Format seconds as MM:SS or H:MM:SS."""
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def is_youtube_url(url_or_id: str) -> bool:
    """Return True if the input looks like a YouTube URL or 11-char video ID."""
    raw = (url_or_id or "").strip()
    if not raw:
        return False
    if VIDEO_ID_RE.match(raw):
        return True
    candidate = raw if "://" in raw else f"https://{raw}"
    host = (urlparse(candidate).netloc or "").lower().split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    return host in {
        "youtube.com",
        "m.youtube.com",
        "music.youtube.com",
        "youtube-nocookie.com",
        "youtu.be",
    }


def detect_yoga_video(title: str, author_name: str, transcript_text: str) -> bool:
    """Detect whether a YouTube video is a yoga instruction video from real metadata/transcript."""
    meta_text = f"{title} {author_name}".lower()
    if any(kw in meta_text for kw in YOGA_TITLE_KEYWORDS):
        return True
    low_transcript = (transcript_text or "").lower()
    matched_terms = sum(1 for term in YOGA_TRANSCRIPT_TERMS if term in low_transcript)
    return matched_terms >= 3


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


def detect_spoken_language(
    *,
    title: str = "",
    author_name: str = "",
    description: str = "",
    transcript_language: str = "",
    transcript_language_code: str = "",
    transcript_text: str = "",
) -> str:
    """Detect the video's spoken audio language without assuming captions always match audio."""
    meta_combined = f"{title} {author_name} {description}"
    if re.search(r"[\u0900-\u097F]", meta_combined) or re.search(
        r"\b(in\s+)?hindi\b|\bhindi\s+tutorial\b|\bहिंदी\b|\bहिन्दी\b",
        meta_combined,
        re.IGNORECASE,
    ):
        return "Hindi"
    if re.search(r"[\u0C00-\u0C7F]", meta_combined) or re.search(
        r"\b(in\s+)?telugu\b|\btelugu\s+tutorial\b|\bతెలుగు\b",
        meta_combined,
        re.IGNORECASE,
    ):
        return "Telugu"
    for lang_name, pattern in (
        ("Tamil", r"\b(in\s+)?tamil\b|\bதமிழ்\b|[\u0B80-\u0BFF]"),
        ("Marathi", r"\b(in\s+)?marathi\b|\bमराठी\b"),
        ("Kannada", r"\b(in\s+)?kannada\b|\bಕನ್ನಡ\b|[\u0C80-\u0CFF]"),
        ("Malayalam", r"\b(in\s+)?malayalam\b|\bമലയാളം\b|[\u0D00-\u0D7F]"),
        ("Urdu", r"\b(in\s+)?urdu\b|\bاردو\b|[\u0600-\u06FF]"),
    ):
        if re.search(pattern, meta_combined, re.IGNORECASE):
            return lang_name

    code = (transcript_language_code or "").split("-")[0].lower().strip()
    if code == "hi":
        return "Hindi"
    if code == "te":
        return "Telugu"
    if code == "ta":
        return "Tamil"
    if code == "en" and transcript_text:
        # Verify caption text isn't mislabeled Devanagari/Telugu/Tamil.
        if re.search(r"[\u0900-\u097F]", transcript_text):
            return "Hindi"
        if re.search(r"[\u0C00-\u0C7F]", transcript_text):
            return "Telugu"
        if re.search(r"[\u0B80-\u0BFF]", transcript_text):
            return "Tamil"
        return "English"
    if transcript_language and code not in {"", "auto", "manual", "multimodal"}:
        return transcript_language.split(" (")[0].strip()

    if re.search(r"[\u0900-\u097F]", transcript_text):
        return "Hindi"
    if re.search(r"[\u0C00-\u0C7F]", transcript_text):
        return "Telugu"
    if re.search(r"[\u0B80-\u0BFF]", transcript_text):
        return "Tamil"
    if transcript_text or re.search(r"[A-Za-z]", title):
        return "English"
    return "Unknown"


def fetch_video_metadata(video_id: str) -> dict[str, Any]:
    """Fetch public YouTube title, channel, thumbnail, and description without an API key."""
    watch_url = f"https://www.youtube.com/watch?v={video_id}"
    meta: dict[str, Any] = {
        "video_id": video_id,
        "video_url": watch_url,
        "title": f"YouTube Video ({video_id})",
        "author_name": "Unknown Channel",
        "thumbnail_url": f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
        "description": "",
        "detected_spoken_language": "Unknown",
        "metadata_available": False,
    }
    try:
        resp = requests.get(
            "https://www.youtube.com/oembed",
            params={"url": watch_url, "format": "json"},
            timeout=5,
        )
        if resp.status_code == 200:
            data = resp.json()
            meta["title"] = (data.get("title") or meta["title"]).strip()
            meta["author_name"] = (data.get("author_name") or meta["author_name"]).strip()
            meta["thumbnail_url"] = (data.get("thumbnail_url") or meta["thumbnail_url"]).strip()
            meta["metadata_available"] = True
    except requests.RequestException:
        pass

    # Try reading public meta description from the YouTube watch page HTML (never bypasses restricted videos).
    try:
        page = requests.get(
            watch_url,
            headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en-US,en;q=0.9"},
            timeout=5,
        )
        if page.status_code == 200 and page.text:
            soup = BeautifulSoup(page.text, "html.parser")
            desc_tag = soup.find("meta", attrs={"name": "description"}) or soup.find(
                "meta", attrs={"property": "og:description"}
            )
            if desc_tag and desc_tag.get("content"):
                desc_text = _clean_text(str(desc_tag["content"]))
                if desc_text and "enjoy the videos and music you love" not in desc_text.lower():
                    meta["description"] = desc_text
            if not meta["metadata_available"]:
                og_title = soup.find("meta", attrs={"property": "og:title"})
                if og_title and og_title.get("content"):
                    t_val = _clean_text(str(og_title["content"]))
                    if t_val and t_val.lower() != "youtube":
                        meta["title"] = t_val
                        meta["metadata_available"] = True
    except requests.RequestException:
        pass

    meta["detected_spoken_language"] = detect_spoken_language(
        title=str(meta.get("title") or ""),
        author_name=str(meta.get("author_name") or ""),
        description=str(meta.get("description") or ""),
    )
    return meta


def _parse_timestamp_to_seconds(ts_str: str) -> float:
    parts = [int(p) for p in ts_str.split(":")]
    if len(parts) == 2:
        return float(parts[0] * 60 + parts[1])
    if len(parts) == 3:
        return float(parts[0] * 3600 + parts[1] * 60 + parts[2])
    return 0.0


def build_manual_transcript_payload(
    *,
    transcript_text: str,
    title: str = "",
    author_name: str = "",
    video_url: str = "",
    video_id: str = "",
    thumbnail_url: str = "",
) -> dict[str, Any]:
    """Parse user-pasted transcript text (with optional timestamps) into a standard payload."""
    cleaned_raw = (transcript_text or "").strip()
    if len(cleaned_raw.split()) < 4:
        raise YouTubeTranscriptError(
            "Please paste at least 4 words of text (transcript, post, news, joke, or job description) so an accurate summary can be generated.",
            400,
            "transcript_too_short",
        )

    line_ts_re = re.compile(r"^\s*\[?(\d{1,2}:\d{2}(?::\d{2})?)\]?\s*[-–—]?\s*(.+)$")
    raw_segments: list[dict[str, Any]] = []
    lines = [ln.strip() for ln in cleaned_raw.splitlines() if ln.strip()]

    for idx, line in enumerate(lines):
        m = line_ts_re.match(line)
        if m:
            sec = _parse_timestamp_to_seconds(m.group(1))
            raw_segments.append({"start": sec, "duration": 5.0, "text": m.group(2).strip()})
        else:
            raw_segments.append({"start": float(idx * 15), "duration": 15.0, "text": line})

    resolved_id = video_id.strip() or "MANUAL_TRANSCRIPT"
    resolved_url = video_url.strip() or "manual://pasted-transcript"
    resolved_title = title.strip() or "Manually Pasted Video Transcript"
    resolved_author = author_name.strip() or "User-Provided Transcript"

    return _build_transcript_payload(
        video_id=resolved_id,
        video_url=resolved_url,
        title=resolved_title,
        author_name=resolved_author,
        thumbnail_url=thumbnail_url.strip(),
        language="User-Provided Text",
        language_code="manual",
        transcript_type="user_pasted",
        source_kind="manual_transcript",
        raw_segments=raw_segments,
        available_languages=["manual"],
    )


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
    content_category: str | None = None,
    description: str = "",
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
    resolved_category = content_category or (
        "yoga_video" if detect_yoga_video(title, author_name, transcript_text) else "youtube_video"
    )
    detected_spoken = detect_spoken_language(
        title=title,
        author_name=author_name,
        description=description,
        transcript_language=language,
        transcript_language_code=language_code,
        transcript_text=transcript_text,
    )

    clean_cap_lang = str(language or "").split(" (")[0].strip()
    caption_mismatch = bool(
        detected_spoken != "Unknown"
        and clean_cap_lang
        and detected_spoken.lower() != clean_cap_lang.lower()
    )

    return {
        "video_id": video_id,
        "video_url": video_url,
        "content_category": resolved_category,
        "detected_spoken_language": detected_spoken,
        "caption_language_mismatch": caption_mismatch,
        "title": title,
        "author_name": author_name,
        "publisher": author_name,
        "published_at": "",
        "description": description,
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
    """Return a built-in offline sample transcript payload."""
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
        content_category=sample.get("content_category"),
    )


def list_sample_demos() -> list[dict[str, str]]:
    """Return metadata about built-in offline sample demos."""
    return [
        {
            "id": item["id"],
            "title": item["title"],
            "category": item.get("content_category", "youtube_video"),
            "description": item["segments"][0]["text"],
        }
        for item in SAMPLE_DEMOS.values()
    ]


def fetch_youtube_transcript(url_or_id: str, preferred_language: str = "auto") -> dict[str, Any]:
    """Extract real available captions/transcript from a YouTube video, preserving metadata for fallbacks."""
    video_id = extract_video_id(url_or_id)
    watch_url = f"https://www.youtube.com/watch?v={video_id}"
    meta = fetch_video_metadata(video_id)
    api = YouTubeTranscriptApi()

    try:
        transcript_list = api.list(video_id)
        available = list(transcript_list)
        if not available:
            raise YouTubeTranscriptError(
                "Captions are unavailable for this video. Choose another available analysis method.",
                422,
                "no_transcript",
                metadata=meta,
                can_fallback=True,
            )

        lang_priority: list[str] = []
        meta_text = f"{meta.get('title', '')} {meta.get('author_name', '')}".lower()
        is_hindi_video = "hindi" in meta_text or bool(re.search(r"[\u0900-\u097F]", meta_text))
        is_telugu_video = "telugu" in meta_text or bool(re.search(r"[\u0C00-\u0C7F]", meta_text))
        is_tamil_video = "tamil" in meta_text or bool(re.search(r"[\u0B80-\u0BFF]", meta_text))
        pref = (preferred_language or "en").strip().lower()

        if is_hindi_video:
            lang_priority.extend(["hi", "hi-IN"])
        elif is_telugu_video:
            lang_priority.extend(["te", "te-IN"])
        elif is_tamil_video:
            lang_priority.extend(["ta", "ta-IN"])

        if pref in {"en", "hi", "te", "ta"} and pref not in lang_priority:
            lang_priority.append(pref)
        for fallback_code in ("en", "en-US", "en-GB", "hi", "hi-IN", "te", "te-IN", "ta", "ta-IN"):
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
            metadata=meta,
            can_fallback=True,
        ) from exc
    except NoTranscriptFound as exc:
        raise YouTubeTranscriptError(
            "Captions are unavailable for this video. Choose another available analysis method.",
            422,
            "no_transcript",
            metadata=meta,
            can_fallback=True,
        ) from exc
    except (VideoUnavailable, VideoUnplayable, InvalidVideoId) as exc:
        raise YouTubeTranscriptError(
            "This YouTube video is unavailable, private, or unplayable.",
            404,
            "video_unavailable",
            metadata=meta,
            can_fallback=False,
        ) from exc
    except AgeRestricted as exc:
        raise YouTubeTranscriptError(
            "This YouTube video is age-restricted and its captions cannot be accessed without authentication.",
            403,
            "age_restricted",
            metadata=meta,
            can_fallback=True,
        ) from exc
    except (IpBlocked, RequestBlocked, PoTokenRequired) as exc:
        raise YouTubeTranscriptError(
            "YouTube temporarily blocked caption requests from this network/IP. Choose another available analysis method or retry.",
            503,
            "youtube_blocked",
            metadata=meta,
            can_fallback=True,
        ) from exc
    except (YouTubeRequestFailed, CouldNotRetrieveTranscript, YouTubeTranscriptApiException, requests.RequestException) as exc:
        raise YouTubeTranscriptError(
            f"Could not retrieve captions from YouTube ({type(exc).__name__}). Choose another available analysis method or retry.",
            502,
            "youtube_request_failed",
            metadata=meta,
            can_fallback=True,
        ) from exc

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
        description=str(meta.get("description") or ""),
    )
