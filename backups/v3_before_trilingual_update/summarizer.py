"""Dual-mode summarizer: Optional Gemini API + Local Extractive Demonstration Mode."""

from __future__ import annotations

import json
import math
import re
import time
from collections import Counter
from pathlib import Path
from typing import Any

from google import genai
from google.genai import types

from config import get_gemini_api_key, get_gemini_model
from youtube_service import detect_yoga_video, format_timestamp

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

KNOWN_YOGA_POSES: list[tuple[str, str]] = [
    ("mountain pose", "Mountain Pose (Tadasana)"),
    ("tadasana", "Mountain Pose (Tadasana)"),
    ("cat-cow", "Cat-Cow Pose (Marjaryasana-Bitilasana)"),
    ("cat cow", "Cat-Cow Pose (Marjaryasana-Bitilasana)"),
    ("cow pose", "Cow Pose (Bitilasana)"),
    ("cat pose", "Cat Pose (Marjaryasana)"),
    ("downward facing dog", "Downward Facing Dog (Adho Mukha Svanasana)"),
    ("downward dog", "Downward Facing Dog (Adho Mukha Svanasana)"),
    ("child's pose", "Child's Pose (Balasana)"),
    ("balasana", "Child's Pose (Balasana)"),
    ("cobra pose", "Cobra Pose (Bhujangasana)"),
    ("bhujangasana", "Cobra Pose (Bhujangasana)"),
    ("warrior i", "Warrior I (Virabhadrasana I)"),
    ("warrior ii", "Warrior II (Virabhadrasana II)"),
    ("warrior iii", "Warrior III (Virabhadrasana III)"),
    ("warrior pose", "Warrior Pose (Virabhadrasana)"),
    ("tree pose", "Tree Pose (Vrikshasana)"),
    ("vrikshasana", "Tree Pose (Vrikshasana)"),
    ("plank pose", "Plank Pose (Phalakasana)"),
    ("bridge pose", "Bridge Pose (Setu Bandhasana)"),
    ("seated twist", "Seated Twist (Ardha Matsyendrasana)"),
    ("triangle pose", "Triangle Pose (Trikonasana)"),
    ("pigeon pose", "Pigeon Pose (Eka Pada Rajakapotasana)"),
    ("savasana", "Savasana (Corpse Pose)"),
    ("corpse pose", "Savasana (Corpse Pose)"),
    ("sun salutation", "Sun Salutation (Surya Namaskar)"),
    ("surya namaskar", "Sun Salutation (Surya Namaskar)"),
    ("forward fold", "Forward Fold (Uttanasana)"),
    ("uttanasana", "Forward Fold (Uttanasana)"),
]

YOGA_CUE_WORDS = {
    "inhale", "exhale", "breathe", "breath", "knees", "spine", "shoulders",
    "hips", "feet", "hands", "mat", "lengthen", "press", "lower", "lift",
    "twist", "relax", "bend", "hold", "forehead", "fingers", "toes",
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


def _extract_yoga_analysis_from_transcript(
    segments: list[dict[str, Any]],
) -> dict[str, Any]:
    """Extract yoga poses, step-by-step instructions, and cues strictly from real captions."""
    poses_identified: list[dict[str, Any]] = []
    seen_pose_names: set[str] = set()
    instructor_cues: list[dict[str, Any]] = []
    step_by_step: list[str] = []

    for idx, seg in enumerate(segments):
        text = str(seg.get("text") or "").strip()
        if not text:
            continue
        low = text.lower()
        ts = str(seg.get("timestamp") or format_timestamp(float(seg.get("start", 0.0))))
        sec = max(0, int(round(float(seg.get("start", 0.0) or 0.0))))

        # Collect genuine instructor movement/breathing cues from the segment.
        if any(cue in low for cue in YOGA_CUE_WORDS):
            instructor_cues.append({"timestamp": ts, "seconds": sec, "cue": text})

        # Match only poses explicitly mentioned in this segment.
        matched_in_seg: list[str] = []
        for pattern, canonical_name in KNOWN_YOGA_POSES:
            if pattern in low and canonical_name not in matched_in_seg:
                matched_in_seg.append(canonical_name)

        # Also check explicit "<Word> Pose" phrases not already matched.
        for phrase in re.findall(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\s+Pose)\b", text):
            if not any(phrase.lower() in m.lower() for m in matched_in_seg):
                matched_in_seg.append(phrase)

        if matched_in_seg:
            for pose_name in matched_in_seg:
                if pose_name in seen_pose_names:
                    continue
                seen_pose_names.add(pose_name)
                # Use the actual segment text (and next short continuation if any) for how it is performed.
                how_text = text
                if len(how_text.split()) < 10 and idx + 1 < len(segments):
                    next_text = str(segments[idx + 1].get("text") or "").strip()
                    if next_text:
                        how_text = f"{how_text} {next_text}"
                poses_identified.append(
                    {
                        "pose_name": pose_name,
                        "timestamp": ts,
                        "seconds": sec,
                        "how_performed": how_text,
                        "instructor_cue": text,
                    }
                )
                step_by_step.append(f"Step {len(step_by_step) + 1} [{ts}] — {pose_name}: {how_text}")

    if not poses_identified:
        step_by_step = [
            f"Step {i + 1} [{c['timestamp']}] — {c['cue']}"
            for i, c in enumerate(instructor_cues[:8])
        ]

    spoken_instructions = [
        {"timestamp": c["timestamp"], "seconds": c["seconds"], "instruction": c["cue"]}
        for c in instructor_cues[:12]
    ]

    return {
        "poses_identified": poses_identified,
        "visually_observed_movements": [],
        "spoken_instructions": spoken_instructions,
        "step_by_step_sequence": step_by_step,
        "instructor_cues": instructor_cues[:12],
        "frame_analysis_status": (
            "Transcript-only analysis (no video frames were inspected; visually observed movements are empty). "
            "All poses and spoken instructions above come strictly from spoken captions."
        ),
    }


def summarize_demo_extractive(
    transcript_payload: dict[str, Any],
    summary_style: str = "executive",
) -> dict[str, Any]:
    """Generate an honest local extractive summary from real text/captions without an API key."""
    segments = transcript_payload.get("segments", [])
    transcript_text = transcript_payload.get("transcript_text", "")
    content_category = transcript_payload.get("content_category", "youtube_video")
    sentences = _build_sentences_from_segments(segments, transcript_text)

    if not sentences:
        raise SummarizerError("Cannot summarize empty content.", 422)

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

    is_web = content_category in {"news_article", "webpage"}

    # Pick chronological highlights across buckets.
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
                "timestamp": f"Section {sec}" if is_web else format_timestamp(sec),
                "seconds": sec,
                "highlight": best[2]["text"],
            }
        )

    # Simple plain-English explanation grounded in the opening + core points.
    first_sentence = sentences[0]["text"] if sentences else ""
    last_sentence = sentences[-1]["text"] if len(sentences) > 1 else ""
    topic_label = ", ".join(top_keywords[:4]) if top_keywords else "this topic"
    if content_category == "yoga_video":
        yoga_analysis = _extract_yoga_analysis_from_transcript(segments)
        pose_names = [p["pose_name"] for p in yoga_analysis["poses_identified"]]
        pose_summary = ", ".join(pose_names) if pose_names else "the guided breathing and movement cues"
        simple_explanation = (
            f"In simple English, this yoga session guides you step by step through {pose_summary}. "
            f"{first_sentence}"
        ).strip()
        main_conclusion = last_sentence or "Follow each pose at your own comfortable pace using the instructor's breathing cues."
    elif is_web:
        yoga_analysis = None
        pub = transcript_payload.get("publisher") or transcript_payload.get("author_name") or "the publisher"
        simple_explanation = (
            f"In simple English, this article from {pub} focuses on {topic_label}. "
            f"{first_sentence}"
        ).strip()
        main_conclusion = last_sentence or executive_summary
    else:
        yoga_analysis = None
        simple_explanation = (
            f"In simple English, this video discusses {topic_label}. "
            f"{first_sentence}"
        ).strip()
        main_conclusion = last_sentence or executive_summary

    # Identify HR & L&D / workplace themes actually evidenced in text tokens.
    token_set = set(all_tokens)
    detected_themes: list[str] = []
    for theme_name, theme_words in HR_COMPETENCY_THEMES.items():
        if token_set & theme_words:
            detected_themes.append(theme_name)

    hr_learning_fit: list[str] = []
    if detected_themes:
        hr_learning_fit.append(
            f"Matched HR & L&D competency areas found in content: {', '.join(detected_themes[:3])}."
        )
    else:
        hr_learning_fit.append(
            "General knowledge content — no specialized HR terminology matched directly; key recurring concepts are listed below."
        )

    if top_keywords:
        hr_learning_fit.append(f"Most frequent concepts: {', '.join(top_keywords[:5])}.")

    word_count = int(transcript_payload.get("word_count", 0))
    est_read_min = max(1, round(word_count / 200))
    source_noun = "article text" if is_web else "available captions"
    hr_learning_fit.append(
        f"Digest length: {word_count} words (~{est_read_min} min read) extracted directly from {source_noun}."
    )

    if content_category == "yoga_video":
        action_items = [
            "Follow the step-by-step yoga sequence in order using a comfortable mat or chair.",
            "Pay attention to the instructor's inhale/exhale cues before moving into each stretch.",
            "Pause or modify any pose if you feel strain; consult the timestamped cues above.",
        ]
    elif is_web:
        action_items = [
            f"Verify key details against the original source ({transcript_payload.get('publisher') or 'publisher'}) if making decisions.",
            f"Share the main conclusion and key points on {topic_label} with relevant team members.",
        ]
    elif summary_style == "actionable":
        action_items = [
            f"Share this digest with team leads and facilitate a 10-minute discussion around {topic_label}.",
            "Review the timestamped highlights above and tag clips relevant to your current HR onboarding or L&D modules.",
            "Document 1–2 measurable team practices to pilot from the key takeaways above.",
        ]
    else:
        action_items = [
            f"Review the timestamped highlights for deeper context on {topic_label}.",
            "Save or export this brief into your knowledge base if relevant.",
        ]

    news_metadata = None
    if is_web:
        news_metadata = {
            "headline": transcript_payload.get("title", ""),
            "publisher": transcript_payload.get("publisher") or transcript_payload.get("author_name", ""),
            "published_at": transcript_payload.get("published_at") or "Not specified on page",
            "author": transcript_payload.get("author_name", ""),
        }

    return {
        "content_category": content_category,
        "executive_summary": executive_summary,
        "simple_explanation": simple_explanation,
        "key_takeaways": key_takeaways,
        "main_conclusion": main_conclusion,
        "hr_learning_fit": hr_learning_fit,
        "timestamped_highlights": highlights,
        "action_items": action_items,
        "detected_topics": detected_themes[:4] if detected_themes else top_keywords[:4],
        "yoga_analysis": yoga_analysis,
        "news_metadata": news_metadata,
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
    """Generate a structured summary using the optional Gemini API across video, yoga, news, and web links."""
    resolved_key = (api_key or get_gemini_api_key()).strip()
    if not resolved_key:
        raise SummarizerError(
            "Gemini API key is not configured. Add GEMINI_API_KEY in your .env file or switch to Demonstration Mode.",
            400,
        )

    chosen_model = (model_name or get_gemini_model()).strip()
    segments = transcript_payload.get("segments", [])
    content_category = transcript_payload.get("content_category", "youtube_video")
    source_kind = transcript_payload.get("source_kind", "youtube_live")
    is_web = content_category in {"news_article", "webpage"}

    # Build timestamped text up to ~55,000 characters to fit cleanly within prompt limits.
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

    content_body = "\n".join(lines)
    style_desc = STYLE_LABELS.get(summary_style, STYLE_LABELS["executive"])

    yoga_schema_hint = ""
    if content_category == "yoga_video":
        yoga_schema_hint = """
  "yoga_analysis": {
    "poses_identified": [
      {
        "pose_name": "Exact yoga pose name mentioned/demonstrated",
        "timestamp": "MM:SS",
        "seconds": 0,
        "how_performed": "Step-by-step explanation of how the pose is performed according to the video",
        "instructor_cue": "Direct or close cue given by the instructor"
      }
    ],
    "visually_observed_movements": [
      {"timestamp": "MM:SS", "seconds": 0, "movement": "Visible movement/posture ONLY if video frames were attached; otherwise []"}
    ],
    "spoken_instructions": [
      {"timestamp": "MM:SS", "seconds": 0, "instruction": "Spoken instruction or breathing cue from transcript"}
    ],
    "step_by_step_sequence": ["Step 1 [MM:SS] — ..."],
    "instructor_cues": [{"timestamp": "MM:SS", "seconds": 0, "cue": "Instructor breathing or alignment cue"}]
  },"""

    extra_rules = ""
    if content_category == "yoga_video":
        extra_rules = (
            "- This is a YOGA VIDEO. List ONLY yoga poses and movements actually demonstrated in attached video frames or spoken in the transcript.\n"
            "- NEVER invent or guess poses, counts, or movements that are not in the video/transcript.\n"
            "- Separate visually_observed_movements (only when video frames are attached; leave [] if text-only) from spoken_instructions.\n"
            "- Organize the pose sequence step by step with timestamps.\n"
        )
    elif is_web:
        extra_rules = (
            "- This is an accessible NEWS ARTICLE or WEB PAGE.\n"
            "- Provide a detailed summary, important points, a plain-English explanation, and a clear main conclusion.\n"
        )
    else:
        extra_rules = (
            "- Explain the actual video content in simple English alongside detailed summary points and timestamps.\n"
        )

    prompt = f"""You are a precise content analyst for "Realtime-Vision Learn Fit (CSE-2261)".
Analyze ONLY the provided real source content below.

CRITICAL RULES:
1. Base EVERY statement strictly on the provided content (and video frames if attached). NEVER invent facts, poses, quotes, or details not present.
2. Content category: {content_category} | Summary style: {style_desc} ({summary_style}).
{extra_rules}3. Return ONLY valid JSON matching this structure:
{{
  "executive_summary": "3-5 clear sentences giving a detailed summary of the actual content.",
  "simple_explanation": "2-4 sentences explaining the content in simple, beginner-friendly English.",
  "key_takeaways": ["4 to 7 concise, accurate important points from the content"],
  "main_conclusion": "1-3 sentences stating the main conclusion or final takeaway.",
  "hr_learning_fit": ["2 to 3 points on workplace, learning, or practical relevance (without forcing fake HR claims)"],
  "timestamped_highlights": [
    {{"timestamp": "MM:SS or Section #", "seconds": 0, "highlight": "Key point at that timestamp or section"}}
  ],
  "action_items": ["2 to 4 practical next steps based strictly on the content"],
  "detected_topics": ["2 to 4 short topic tags"]{yoga_schema_hint}
}}

Title/Headline: {transcript_payload.get('title', '')}
Author/Channel: {transcript_payload.get('author_name', '')}
Publisher: {transcript_payload.get('publisher', '')}
Published Date: {transcript_payload.get('published_at', '')}
Note: {"Content truncated at 55,000 characters due to length." if truncated else "Full extracted content included."}

CONTENT:
{content_body}
"""

    frame_analysis_status = ""
    frames_used = False
    parsed: dict[str, Any] | None = None
    try:
        client = genai.Client(api_key=resolved_key)
        # Attempt multimodal video-frame + transcript analysis for live public YouTube yoga videos.
        if content_category == "yoga_video" and source_kind == "youtube_live" and transcript_payload.get("video_url"):
            try:
                video_part = types.Part.from_uri(
                    file_uri=str(transcript_payload["video_url"]),
                    mime_type="video/mp4",
                )
                response = client.models.generate_content(
                    model=chosen_model,
                    contents=[video_part, prompt],
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=0.2,
                    ),
                )
                parsed = _extract_json_block(response.text or "")
                frames_used = True
                frame_analysis_status = (
                    "Gemini multimodal video-frame + transcript analysis used. "
                    "Visually observed movements and spoken instructions are listed separately."
                )
            except Exception:
                # Fall back to transcript-only Gemini request cleanly (if key/quota fails, text call below will surface it).
                parsed = None

        if parsed is None:
            response = client.models.generate_content(
                model=chosen_model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.25,
                ),
            )
            parsed = _extract_json_block(response.text or "")
            if content_category == "yoga_video":
                frame_analysis_status = (
                    "Transcript-only Gemini analysis (video-frame analysis was unavailable or not applicable; "
                    "visually observed movements are empty)."
                )
    except Exception as exc:
        safe_msg = _sanitize_error(exc, resolved_key)
        raise SummarizerError(
            f"Gemini API request failed ({safe_msg}). You can switch to Demonstration Mode anytime without an API key.",
            502,
        ) from exc

    return _normalize_gemini_response(
        parsed=parsed,
        transcript_payload=transcript_payload,
        chosen_model=chosen_model,
        style_desc=style_desc,
        frames_used=frames_used,
        frame_analysis_status=frame_analysis_status,
    )


def _normalize_gemini_response(
    *,
    parsed: dict[str, Any],
    transcript_payload: dict[str, Any],
    chosen_model: str,
    style_desc: str,
    frames_used: bool,
    frame_analysis_status: str,
) -> dict[str, Any]:
    segments = transcript_payload.get("segments", [])
    content_category = transcript_payload.get("content_category", "youtube_video")
    is_web = content_category in {"news_article", "webpage"}

    raw_highlights = parsed.get("timestamped_highlights") or []
    normalized_highlights: list[dict[str, Any]] = []
    for h in raw_highlights[:6]:
        if not isinstance(h, dict):
            continue
        ts = str(h.get("timestamp") or ("Section 1" if is_web else "00:00")).strip()
        try:
            sec = int(h.get("seconds", 0))
        except (TypeError, ValueError):
            sec = 0
        text = str(h.get("highlight") or "").strip()
        if text:
            normalized_highlights.append({"timestamp": ts, "seconds": max(0, sec), "highlight": text})

    yoga_analysis = None
    if content_category == "yoga_video":
        raw_yoga = parsed.get("yoga_analysis")
        if isinstance(raw_yoga, dict) and (
            raw_yoga.get("poses_identified")
            or raw_yoga.get("step_by_step_sequence")
            or raw_yoga.get("visually_observed_movements")
        ):
            cues = [
                c for c in (raw_yoga.get("instructor_cues") or []) if isinstance(c, dict) and c.get("cue")
            ]
            spoken = [
                s for s in (raw_yoga.get("spoken_instructions") or []) if isinstance(s, dict) and s.get("instruction")
            ]
            if not spoken and cues:
                spoken = [
                    {
                        "timestamp": c.get("timestamp", "00:00"),
                        "seconds": int(c.get("seconds", 0) or 0),
                        "instruction": c.get("cue", ""),
                    }
                    for c in cues
                ]
            visual = (
                [
                    v
                    for v in (raw_yoga.get("visually_observed_movements") or [])
                    if isinstance(v, dict) and v.get("movement")
                ]
                if frames_used
                else []
            )
            yoga_analysis = {
                "poses_identified": [
                    p for p in (raw_yoga.get("poses_identified") or []) if isinstance(p, dict) and p.get("pose_name")
                ],
                "visually_observed_movements": visual,
                "spoken_instructions": spoken,
                "step_by_step_sequence": [
                    str(s).strip() for s in (raw_yoga.get("step_by_step_sequence") or []) if str(s).strip()
                ],
                "instructor_cues": cues,
                "frame_analysis_status": frame_analysis_status,
            }
        else:
            yoga_analysis = _extract_yoga_analysis_from_transcript(segments)
            yoga_analysis["frame_analysis_status"] = frame_analysis_status

    news_metadata = None
    if is_web:
        news_metadata = {
            "headline": transcript_payload.get("title", ""),
            "publisher": transcript_payload.get("publisher") or transcript_payload.get("author_name", ""),
            "published_at": transcript_payload.get("published_at") or "Not specified on page",
            "author": transcript_payload.get("author_name", ""),
        }

    return {
        "content_category": content_category,
        "executive_summary": str(parsed.get("executive_summary") or "").strip(),
        "simple_explanation": str(parsed.get("simple_explanation") or parsed.get("executive_summary") or "").strip(),
        "key_takeaways": [str(x).strip() for x in (parsed.get("key_takeaways") or []) if str(x).strip()],
        "main_conclusion": str(parsed.get("main_conclusion") or "").strip(),
        "hr_learning_fit": [str(x).strip() for x in (parsed.get("hr_learning_fit") or []) if str(x).strip()],
        "timestamped_highlights": normalized_highlights,
        "action_items": [str(x).strip() for x in (parsed.get("action_items") or []) if str(x).strip()],
        "detected_topics": [str(x).strip() for x in (parsed.get("detected_topics") or []) if str(x).strip()],
        "yoga_analysis": yoga_analysis,
        "news_metadata": news_metadata,
        "style_label": style_desc,
        "mode_used": "gemini",
        "mode_label": f"Gemini AI Mode ({chosen_model})",
        "model_name": chosen_model,
    }


def _wait_for_uploaded_file_active(client: genai.Client, file_obj: Any, max_wait_sec: int = 60) -> Any:
    current = file_obj
    waited = 0
    while getattr(current, "state", None) is not None and str(getattr(current.state, "name", current.state)).upper() == "PROCESSING":
        if waited >= max_wait_sec:
            raise SummarizerError("Uploaded video is still processing on Gemini; please try a shorter clip.", 504)
        time.sleep(2)
        waited += 2
        current = client.files.get(name=current.name)
    state_str = str(getattr(getattr(current, "state", None), "name", getattr(current, "state", "ACTIVE"))).upper()
    if state_str == "FAILED":
        raise SummarizerError("Gemini could not process the uploaded video file format.", 422)
    return current


def analyze_uploaded_video_with_gemini(
    *,
    file_path: Path,
    mime_type: str,
    title: str,
    video_url: str = "",
    video_id: str = "UPLOADED_VIDEO",
    summary_style: str = "executive",
    api_key: str | None = None,
    model_name: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Analyze a user-uploaded video file (frames + audio) using Gemini multimodal API."""
    resolved_key = (api_key or get_gemini_api_key()).strip()
    if not resolved_key:
        raise SummarizerError(
            "Analyzing uploaded video frames and audio requires a GEMINI_API_KEY in your .env file "
            "(Google AI Studio offers a free tier with no paid subscription required). "
            "Without an API key, please use the 'Paste Transcript' option instead.",
            400,
        )

    chosen_model = (model_name or get_gemini_model()).strip()
    style_desc = STYLE_LABELS.get(summary_style, STYLE_LABELS["executive"])

    prompt = f"""You are a precise multimodal video analyst for "Realtime-Vision Learn Fit (CSE-2261)".
Watch and listen to the uploaded video file carefully.

CRITICAL RULES:
1. Report ONLY what is actually visible in the video frames or spoken in the audio. NEVER invent movements, yoga poses, or dialogue.
2. Detect whether this video is a yoga instruction video ("yoga_video") or a general video ("youtube_video").
3. Separate visually observed movements/poses from spoken instructions.
4. Return ONLY valid JSON matching this structure:
{{
  "detected_category": "yoga_video or youtube_video",
  "executive_summary": "3-5 clear sentences summarizing the actual video.",
  "simple_explanation": "2-4 sentences explaining the video in simple English.",
  "key_takeaways": ["4 to 7 accurate key points from the video"],
  "main_conclusion": "1-3 sentences giving the main conclusion.",
  "hr_learning_fit": ["2 to 3 points on workplace, wellness, or learning relevance"],
  "timestamped_highlights": [{{"timestamp": "MM:SS", "seconds": 0, "highlight": "Key moment observed"}}],
  "extracted_transcript_segments": [{{"timestamp": "MM:SS", "seconds": 0, "text": "Spoken line or narration heard in video"}}],
  "action_items": ["2 to 4 practical next steps"],
  "detected_topics": ["2 to 4 topic tags"],
  "yoga_analysis": {{
    "poses_identified": [
      {{"pose_name": "Pose name", "timestamp": "MM:SS", "seconds": 0, "how_performed": "How performed visibly/instructed", "instructor_cue": "Spoken cue"}}
    ],
    "visually_observed_movements": [{{"timestamp": "MM:SS", "seconds": 0, "movement": "Visible movement in frames"}}],
    "spoken_instructions": [{{"timestamp": "MM:SS", "seconds": 0, "instruction": "Spoken instruction heard"}}],
    "step_by_step_sequence": ["Step 1 [MM:SS] — ..."],
    "instructor_cues": [{{"timestamp": "MM:SS", "seconds": 0, "cue": "Cue heard"}}]
  }}
}}
If it is NOT a yoga video, set "yoga_analysis" to null.
Video Title: {title}
Summary Style: {style_desc}
"""

    uploaded_file = None
    client = genai.Client(api_key=resolved_key)
    try:
        uploaded_file = client.files.upload(file=str(file_path), config={"mime_type": mime_type})
        active_file = _wait_for_uploaded_file_active(client, uploaded_file)
        response = client.models.generate_content(
            model=chosen_model,
            contents=[active_file, prompt],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.2,
            ),
        )
        parsed = _extract_json_block(response.text or "")
    except SummarizerError:
        raise
    except Exception as exc:
        safe_msg = _sanitize_error(exc, resolved_key)
        raise SummarizerError(
            f"Gemini video analysis failed ({safe_msg}). You can also paste the transcript manually in Demonstration Mode.",
            502,
        ) from exc
    finally:
        if uploaded_file is not None and getattr(uploaded_file, "name", None):
            try:
                client.files.delete(name=uploaded_file.name)
            except Exception:
                pass

    raw_segments = parsed.get("extracted_transcript_segments") or []
    segments: list[dict[str, Any]] = []
    for seg in raw_segments:
        if not isinstance(seg, dict):
            continue
        txt = str(seg.get("text") or "").strip()
        if not txt:
            continue
        sec = max(0, int(seg.get("seconds", 0) or 0))
        segments.append(
            {
                "start": float(sec),
                "duration": 0.0,
                "timestamp": str(seg.get("timestamp") or format_timestamp(sec)),
                "text": txt,
            }
        )
    if not segments:
        for h in parsed.get("timestamped_highlights") or []:
            if isinstance(h, dict) and h.get("highlight"):
                sec = max(0, int(h.get("seconds", 0) or 0))
                segments.append(
                    {
                        "start": float(sec),
                        "duration": 0.0,
                        "timestamp": str(h.get("timestamp") or format_timestamp(sec)),
                        "text": str(h["highlight"]).strip(),
                    }
                )

    transcript_text = " ".join(s["text"] for s in segments) or str(parsed.get("executive_summary") or "")
    cat_hint = str(parsed.get("detected_category") or "").strip().lower()
    is_yoga = cat_hint == "yoga_video" or detect_yoga_video(title, "", transcript_text)
    content_category = "yoga_video" if is_yoga else "youtube_video"

    source_data = {
        "video_id": video_id or "UPLOADED_VIDEO",
        "video_url": video_url or f"upload://{file_path.name}",
        "content_category": content_category,
        "title": title or file_path.name,
        "author_name": "User-Uploaded Video",
        "publisher": "User Upload",
        "published_at": "",
        "thumbnail_url": "",
        "transcript_language": "Video Frames + Audio (Gemini)",
        "transcript_language_code": "multimodal",
        "transcript_type": "uploaded_video",
        "source_kind": "uploaded_video",
        "segments": segments,
        "transcript_text": transcript_text,
        "word_count": len(transcript_text.split()),
        "duration_seconds": max((int(s["start"]) for s in segments), default=0),
    }
    summary_data = _normalize_gemini_response(
        parsed=parsed,
        transcript_payload=source_data,
        chosen_model=chosen_model,
        style_desc=style_desc,
        frames_used=True,
        frame_analysis_status=(
            "Gemini multimodal video-frame + audio analysis used on your uploaded video. "
            "Visually observed movements and spoken instructions are listed separately."
        ),
    )
    return source_data, summary_data


def try_gemini_youtube_multimodal_fallback(
    metadata: dict[str, Any],
    summary_style: str = "executive",
    api_key: str | None = None,
    model_name: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """When captions are disabled and Gemini is configured, check if Gemini can analyze the public YouTube URL."""
    resolved_key = (api_key or get_gemini_api_key()).strip()
    if not resolved_key:
        return None
    chosen_model = (model_name or get_gemini_model()).strip()
    style_desc = STYLE_LABELS.get(summary_style, STYLE_LABELS["executive"])
    title = str(metadata.get("title") or "")
    video_url = str(metadata.get("video_url") or "")
    if not video_url:
        return None

    prompt = f"""You are a precise multimodal analyst for "Realtime-Vision Learn Fit (CSE-2261)".
Analyze the attached YouTube video directly (frames and audio) because captions were unavailable.

CRITICAL RULES:
1. Report ONLY what is actually visible or spoken in this video. If you cannot actually access the video content, return {{"accessible": false}}.
2. NEVER invent poses, dialogue, or facts.
3. Return ONLY valid JSON:
{{
  "accessible": true,
  "detected_category": "yoga_video or youtube_video",
  "executive_summary": "3-5 clear sentences summarizing the actual video.",
  "simple_explanation": "2-4 sentences explaining the video in simple English.",
  "key_takeaways": ["4 to 6 accurate key points"],
  "main_conclusion": "1-3 sentences giving the main conclusion.",
  "hr_learning_fit": ["2 to 3 points on practical or workplace relevance"],
  "timestamped_highlights": [{{"timestamp": "MM:SS", "seconds": 0, "highlight": "Observed moment"}}],
  "extracted_transcript_segments": [{{"timestamp": "MM:SS", "seconds": 0, "text": "Spoken line heard"}}],
  "action_items": ["2 to 4 practical next steps"],
  "detected_topics": ["2 to 4 short topic tags"],
  "yoga_analysis": null
}}
Video Title: {title}
Style: {style_desc}
"""
    try:
        client = genai.Client(api_key=resolved_key)
        video_part = types.Part.from_uri(file_uri=video_url, mime_type="video/mp4")
        response = client.models.generate_content(
            model=chosen_model,
            contents=[video_part, prompt],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.2,
            ),
        )
        parsed = _extract_json_block(response.text or "")
        if parsed.get("accessible") is False or not parsed.get("executive_summary"):
            return None
    except Exception:
        return None

    raw_segments = parsed.get("extracted_transcript_segments") or []
    segments = [
        {
            "start": float(max(0, int(seg.get("seconds", 0) or 0))),
            "duration": 0.0,
            "timestamp": str(seg.get("timestamp") or "00:00"),
            "text": str(seg.get("text") or "").strip(),
        }
        for seg in raw_segments
        if isinstance(seg, dict) and str(seg.get("text") or "").strip()
    ]
    if not segments:
        segments = [
            {
                "start": float(max(0, int(h.get("seconds", 0) or 0))),
                "duration": 0.0,
                "timestamp": str(h.get("timestamp") or "00:00"),
                "text": str(h.get("highlight") or "").strip(),
            }
            for h in (parsed.get("timestamped_highlights") or [])
            if isinstance(h, dict) and str(h.get("highlight") or "").strip()
        ]
    transcript_text = " ".join(s["text"] for s in segments) or str(parsed.get("executive_summary") or "")
    is_yoga = str(parsed.get("detected_category") or "").lower() == "yoga_video" or detect_yoga_video(
        title, str(metadata.get("author_name") or ""), transcript_text
    )
    content_category = "yoga_video" if is_yoga else "youtube_video"

    source_data = {
        "video_id": metadata.get("video_id", ""),
        "video_url": video_url,
        "content_category": content_category,
        "title": title,
        "author_name": metadata.get("author_name", ""),
        "publisher": metadata.get("author_name", ""),
        "published_at": "",
        "thumbnail_url": metadata.get("thumbnail_url", ""),
        "transcript_language": "Video Frames + Audio (Gemini)",
        "transcript_language_code": "multimodal",
        "transcript_type": "gemini_video_direct",
        "source_kind": "youtube_multimodal",
        "segments": segments,
        "transcript_text": transcript_text,
        "word_count": len(transcript_text.split()),
        "duration_seconds": max((int(s["start"]) for s in segments), default=0),
    }
    summary_data = _normalize_gemini_response(
        parsed=parsed,
        transcript_payload=source_data,
        chosen_model=chosen_model,
        style_desc=style_desc,
        frames_used=True,
        frame_analysis_status=(
            "Gemini multimodal video analysis used (captions were disabled by uploader). "
            "Visually observed movements and spoken instructions are separated."
        ),
    )
    return source_data, summary_data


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
