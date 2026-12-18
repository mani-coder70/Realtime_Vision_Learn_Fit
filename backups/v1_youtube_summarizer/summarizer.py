"""Dual-mode summarizer: Optional Gemini API + Local Extractive Demonstration Mode."""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from typing import Any

from google import genai
from google.genai import types

from config import DEFAULT_GEMINI_MODEL, get_gemini_api_key
from youtube_service import format_timestamp

STOPWORDS = {
    "a", "about", "above", "after", "again", "against", "all", "also", "am", "an", "and",
    "any", "are", "aren't", "as", "at", "be", "because", "been", "before", "being", "below",
    "between", "both", "but", "by", "can", "can't", "cannot", "could", "couldn't", "did",
    "didn't", "do", "does", "doesn't", "doing", "don't", "down", "during", "each", "few",
    "for", "from", "further", "get", "going", "got", "had", "hadn't", "has", "hasn't",
    "have", "haven't", "having", "he", "her", "here", "hers", "herself", "him", "himself",
    "his", "how", "i", "i'm", "if", "in", "into", "is", "isn't", "it", "it's", "its",
    "itself", "just", "know", "like", "let's", "make", "me", "more", "most", "much", "my",
    "myself", "need", "no", "nor", "not", "now", "of", "off", "on", "once", "only", "or",
    "other", "our", "ours", "ourselves", "out", "over", "own", "really", "right", "same",
    "see", "she", "should", "shouldn't", "so", "some", "such", "than", "that", "that's",
    "the", "their", "theirs", "them", "themselves", "then", "there", "there's", "these",
    "they", "they're", "thing", "things", "think", "this", "those", "through", "to",
    "too", "under", "until", "up", "use", "very", "want", "was", "wasn't", "way", "we",
    "we're", "well", "were", "weren't", "what", "when", "where", "which", "while", "who",
    "whom", "why", "will", "with", "won't", "would", "wouldn't", "yeah", "yes", "you",
    "you're", "your", "yours", "yourself", "yourselves", "um", "uh", "okay", "alright",
}

HR_COMPETENCY_THEMES: dict[str, tuple[str, set[str]]] = {
    "Onboarding & New Hire Enablement": {
        "onboarding", "orientation", "buddy", "ninety", "starter", "retention", "hire", "hiring",
    },
    "Talent Acquisition & Interviewing": {
        "interview", "interviewer", "candidate", "recruiting", "talent", "rubric", "scorecard",
        "competency", "star", "bias", "debrief",
    },
    "Leadership & People Management": {
        "leader", "leadership", "manager", "managers", "coaching", "mentor", "delegation",
        "accountability", "vision", "alignment",
    },
    "Learning & Upskilling (L&D)": {
        "learning", "training", "upskilling", "reskilling", "skill", "skills", "workshop",
        "curriculum", "course", "knowledge", "practice",
    },
    "Communication & Team Collaboration": {
        "communication", "feedback", "listening", "collaboration", "team", "meeting", "culture",
        "empathy", "conflict", "trust",
    },
    "Performance & Productivity": {
        "performance", "productivity", "metrics", "deliverables", "goals", "okr", "kpi",
        "efficiency", "workflow", "review",
    },
    "Wellbeing, Inclusion & Compliance": {
        "wellbeing", "burnout", "inclusion", "diversity", "equity", "fair", "compliance",
        "policy", "safety", "engagement",
    },
}

STYLE_LABELS = {
    "executive": "HR & L&D Executive Brief",
    "detailed": "Detailed Learning Notes",
    "actionable": "Actionable Takeaways & Team Guide",
}


class SummarizerError(Exception):
    """Raised when summarization fails safely without leaking secrets."""

    def __init__(self, message: str, status_code: int = 500):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _sanitize_error(err: Exception, secret_key: str = "") -> str:
    msg = str(err)
    if secret_key:
        msg = msg.replace(secret_key, "[REDACTED]")
    msg = re.sub(r"AIza[0-9A-Za-z_-]{20,}", "[REDACTED]", msg)
    return msg


def _tokenize(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-zA-Z][a-zA-Z'-]{1,}", text.lower()) if w not in STOPWORDS]


def _build_sentences_from_segments(segments: list[dict[str, Any]], transcript_text: str) -> list[dict[str, Any]]:
    """Split transcript into well-formed sentences or natural timestamped clauses."""
    # Check if punctuation exists in the transcript (manual captions usually have periods).
    punct_sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", transcript_text) if len(s.strip().split()) >= 5]
    if len(punct_sentences) >= 4:
        # Map each sentence back to an approximate start timestamp from segments.
        results: list[dict[str, Any]] = []
        seg_index = 0
        for sentence in punct_sentences:
            first_words = " ".join(sentence.split()[:3]).lower()
            matched_start = segments[min(seg_index, len(segments) - 1)]["start"] if segments else 0.0
            for idx in range(seg_index, len(segments)):
                if first_words[:12] in segments[idx]["text"].lower():
                    matched_start = segments[idx]["start"]
                    seg_index = idx
                    break
            results.append({"text": sentence, "start": float(matched_start)})
        return results

    # Fallback for auto-generated captions lacking punctuation: group consecutive snippets into ~22-word clauses.
    grouped: list[dict[str, Any]] = []
    buf_words: list[str] = []
    buf_start: float | None = None
    for seg in segments:
        words = seg["text"].split()
        if not words:
            continue
        if buf_start is None:
            buf_start = float(seg["start"])
        buf_words.extend(words)
        if len(buf_words) >= 20:
            clause = " ".join(buf_words).strip().rstrip(",;:")
            if clause and clause[-1] not in ".!?":
                clause += "."
            grouped.append({"text": clause[0].upper() + clause[1:], "start": buf_start})
            buf_words = []
            buf_start = None
    if buf_words and buf_start is not None:
        clause = " ".join(buf_words).strip().rstrip(",;:")
        if clause and clause[-1] not in ".!?":
            clause += "."
        grouped.append({"text": clause[0].upper() + clause[1:], "start": buf_start})
    return grouped


def _score_sentences(sentences: list[dict[str, Any]]) -> list[tuple[int, float, dict[str, Any]]]:
    all_tokens = _tokenize(" ".join(s["text"] for s in sentences))
    if not all_tokens:
        return [(idx, 1.0, s) for idx, s in enumerate(sentences)]

    freq = Counter(all_tokens)
    max_freq = max(freq.values()) or 1
    norm_freq = {word: count / max_freq for word, count in freq.items()}

    scored: list[tuple[int, float, dict[str, Any]]] = []
    total = max(1, len(sentences))
    for idx, item in enumerate(sentences):
        tokens = _tokenize(item["text"])
        if not tokens:
            continue
        tf_score = sum(norm_freq.get(t, 0.0) for t in tokens) / math.sqrt(len(tokens) + 1)
        # Mild boost for intro/conclusion context and medium-length informative sentences.
        pos_ratio = idx / total
        pos_bonus = 0.15 if (pos_ratio < 0.15 or pos_ratio > 0.85) else 0.0
        len_bonus = 0.12 if 10 <= len(item["text"].split()) <= 34 else 0.0
        scored.append((idx, tf_score + pos_bonus + len_bonus, item))
    return scored


def _jaccard_similar(a: str, b: str) -> float:
    sa = set(_tokenize(a))
    sb = set(_tokenize(b))
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def _select_diverse_top(
    scored: list[tuple[int, float, dict[str, Any]]],
    count: int,
    exclude_texts: set[str] | None = None,
) -> list[tuple[int, dict[str, Any]]]:
    excluded = set(exclude_texts or set())
    ranked = sorted(scored, key=lambda x: x[1], reverse=True)
    chosen: list[tuple[int, dict[str, Any]]] = []
    for idx, _score, item in ranked:
        if item["text"] in excluded:
            continue
        if any(_jaccard_similar(item["text"], c[1]["text"]) > 0.55 for c in chosen):
            continue
        chosen.append((idx, item))
        if len(chosen) >= count:
            break
    chosen.sort(key=lambda x: x[0])
    return chosen


def summarize_demo_extractive(
    transcript_payload: dict[str, Any],
    summary_style: str = "executive",
) -> dict[str, Any]:
    """Generate an honest local extractive summary from real transcript text without an API key."""
    segments = transcript_payload.get("segments", [])
    transcript_text = transcript_payload.get("transcript_text", "")
    sentences = _build_sentences_from_segments(segments, transcript_text)

    if not sentences:
        raise SummarizerError("Cannot summarize an empty transcript.", 422)

    scored = _score_sentences(sentences)
    all_tokens = _tokenize(transcript_text)
    top_keywords = [word for word, _ in Counter(all_tokens).most_common(6)]

    exec_count = 3 if summary_style != "detailed" else 4
    takeaway_count = 4 if summary_style == "executive" else 6

    exec_selected = _select_diverse_top(scored, exec_count)
    executive_summary = " ".join(item["text"] for _, item in exec_selected)

    takeaway_selected = _select_diverse_top(
        scored,
        takeaway_count,
        exclude_texts={item["text"] for _, item in exec_selected},
    )
    if len(takeaway_selected) < min(3, len(scored)):
        takeaway_selected = _select_diverse_top(scored, min(takeaway_count, len(scored)))
    key_takeaways = [item["text"] for _, item in takeaway_selected]

    # Pick chronological timestamped highlights across buckets.
    num_highlights = min(5, max(2, len(sentences) // 2 or 1))
    bucket_size = max(1, len(scored) // num_highlights)
    highlights: list[dict[str, Any]] = []
    for b in range(num_highlights):
        start_i = b * bucket_size
        end_i = len(scored) if b == num_highlights - 1 else (b + 1) * bucket_size
        bucket = scored[start_i:end_i]
        if not bucket:
            continue
        best = max(bucket, key=lambda x: x[1])
        sec = max(0, int(round(best[2]["start"])))
        highlights.append(
            {
                "timestamp": format_timestamp(sec),
                "seconds": sec,
                "highlight": best[2]["text"],
            }
        )

    # Identify HR & L&D themes actually evidenced in transcript tokens.
    token_set = set(all_tokens)
    detected_themes: list[str] = []
    for theme_name, theme_words in HR_COMPETENCY_THEMES.items():
        if token_set & theme_words:
            detected_themes.append(theme_name)

    hr_learning_fit: list[str] = []
    if detected_themes:
        hr_learning_fit.append(
            f"Matched HR & L&D competency areas found in transcript: {', '.join(detected_themes[:3])}."
        )
    else:
        hr_learning_fit.append(
            "General workplace learning content — no specialized HR terminology matched directly; review key topics below for role relevance."
        )

    if top_keywords:
        hr_learning_fit.append(
            f"Most frequent transcript concepts: {', '.join(top_keywords[:5])}."
        )

    word_count = int(transcript_payload.get("word_count", 0))
    est_read_min = max(1, round(word_count / 200))
    hr_learning_fit.append(
        f"Training digest length: {word_count} spoken words (~{est_read_min} min read) extracted directly from available captions."
    )

    # Action items grounded in the selected style and real keywords.
    topic_label = ", ".join(top_keywords[:3]) if top_keywords else "the video's core topic"
    if summary_style == "actionable":
        action_items = [
            f"Share this digest with team leads and facilitate a 10-minute discussion around {topic_label}.",
            "Review the timestamped highlights above and tag clips relevant to your current HR onboarding or L&D modules.",
            "Document 1–2 measurable team practices to pilot from the key takeaways above.",
        ]
    else:
        action_items = [
            f"Review the timestamped highlights for deeper context on {topic_label}.",
            "Save or export this brief into your HR & L&D knowledge base if relevant to current team training.",
        ]

    return {
        "executive_summary": executive_summary,
        "key_takeaways": key_takeaways,
        "hr_learning_fit": hr_learning_fit,
        "timestamped_highlights": highlights,
        "action_items": action_items,
        "detected_topics": detected_themes[:4] if detected_themes else top_keywords[:4],
        "style_label": STYLE_LABELS.get(summary_style, STYLE_LABELS["executive"]),
        "mode_used": "demo_extractive",
        "mode_label": "Demonstration Mode (Local Extractive Engine — No Paid API)",
        "model_name": "Local Extractive NLP Engine",
    }


def _extract_json_block(raw_text: str) -> dict[str, Any]:
    cleaned = (raw_text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return json.loads(cleaned)


def summarize_with_gemini(
    transcript_payload: dict[str, Any],
    summary_style: str = "executive",
    api_key: str | None = None,
    model_name: str | None = None,
) -> dict[str, Any]:
    """Generate a structured HR-ready summary using the optional Gemini API."""
    resolved_key = (api_key or get_gemini_api_key()).strip()
    if not resolved_key:
        raise SummarizerError(
            "Gemini API key is not configured. Add GEMINI_API_KEY in your .env file or switch to Demonstration Mode.",
            400,
        )

    chosen_model = (model_name or DEFAULT_GEMINI_MODEL).strip()
    segments = transcript_payload.get("segments", [])

    # Build a timestamped transcript up to ~55,000 characters to fit cleanly within prompt limits.
    lines: list[str] = []
    total_chars = 0
    truncated = False
    for seg in segments:
        line = f"[{seg['timestamp']}] {seg['text']}"
        if total_chars + len(line) > 55000:
            truncated = True
            break
        lines.append(line)
        total_chars += len(line) + 1

    timestamped_transcript = "\n".join(lines)
    style_desc = STYLE_LABELS.get(summary_style, STYLE_LABELS["executive"])

    prompt = f"""You are an expert HR & Learning & Development (L&D) video analyst for "Realtime-Vision Learn Fit for Human Resources (CSE-2261)".
Summarize the following REAL YouTube video transcript accurately.

CRITICAL RULES:
1. Base EVERY statement strictly on the provided transcript. Never invent facts, numbers, or claims not present in the transcript.
2. Summary style requested: {style_desc} ({summary_style}).
3. Return ONLY valid JSON matching this exact structure:
{{
  "executive_summary": "2-4 clear sentences summarizing the core message.",
  "key_takeaways": ["4 to 6 concise, accurate bullet points from the transcript"],
  "hr_learning_fit": ["2 to 4 points explaining how this content fits HR, L&D, workplace skills, or team training (if non-HR content, honestly state the general workplace/learning relevance without forcing fake HR claims)"],
  "timestamped_highlights": [
    {{"timestamp": "MM:SS", "seconds": 0, "highlight": "Key point mentioned at that timestamp"}}
  ],
  "action_items": ["2 to 4 practical next steps or reflection prompts based on the transcript"],
  "detected_topics": ["2 to 4 short topic tags"]
}}

Video Title: {transcript_payload.get('title', '')}
Channel: {transcript_payload.get('author_name', '')}
Transcript Language: {transcript_payload.get('transcript_language', '')}
Note: {"Transcript truncated at 55,000 characters due to length." if truncated else "Full transcript included."}

TRANSCRIPT:
{timestamped_transcript}
"""

    try:
        client = genai.Client(api_key=resolved_key)
        response = client.models.generate_content(
            model=chosen_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.25,
            ),
        )
        raw_text = response.text or ""
        parsed = _extract_json_block(raw_text)
    except Exception as exc:
        safe_msg = _sanitize_error(exc, resolved_key)
        raise SummarizerError(
            f"Gemini API request failed ({safe_msg}). You can switch to Demonstration Mode anytime without an API key.",
            502,
        ) from exc

    raw_highlights = parsed.get("timestamped_highlights") or []
    normalized_highlights: list[dict[str, Any]] = []
    for h in raw_highlights[:6]:
        if not isinstance(h, dict):
            continue
        ts = str(h.get("timestamp") or "00:00").strip()
        try:
            sec = int(h.get("seconds", 0))
        except (TypeError, ValueError):
            sec = 0
        text = str(h.get("highlight") or "").strip()
        if text:
            normalized_highlights.append({"timestamp": ts, "seconds": max(0, sec), "highlight": text})

    return {
        "executive_summary": str(parsed.get("executive_summary") or "").strip(),
        "key_takeaways": [str(x).strip() for x in (parsed.get("key_takeaways") or []) if str(x).strip()],
        "hr_learning_fit": [str(x).strip() for x in (parsed.get("hr_learning_fit") or []) if str(x).strip()],
        "timestamped_highlights": normalized_highlights,
        "action_items": [str(x).strip() for x in (parsed.get("action_items") or []) if str(x).strip()],
        "detected_topics": [str(x).strip() for x in (parsed.get("detected_topics") or []) if str(x).strip()],
        "style_label": style_desc,
        "mode_used": "gemini",
        "mode_label": f"Gemini AI Mode ({chosen_model})",
        "model_name": chosen_model,
    }


def generate_summary(
    transcript_payload: dict[str, Any],
    mode: str = "auto",
    summary_style: str = "executive",
) -> dict[str, Any]:
    """Dispatch summarization according to selected mode without hiding errors."""
    chosen_mode = (mode or "auto").strip().lower()
    has_key = bool(get_gemini_api_key())

    if chosen_mode == "gemini":
        return summarize_with_gemini(transcript_payload, summary_style=summary_style)
    if chosen_mode == "auto" and has_key:
        return summarize_with_gemini(transcript_payload, summary_style=summary_style)
    return summarize_demo_extractive(transcript_payload, summary_style=summary_style)
