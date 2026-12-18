"""Dual-mode summarizer: Optional Gemini API + Local Extractive Demonstration Mode."""

from __future__ import annotations

import copy
import json
import math
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import requests
from deep_translator import MyMemoryTranslator
from google import genai
from google.genai import types

from config import (
    RECOMMENDED_GEMINI_MODELS,
    get_gemini_api_key,
    get_gemini_model,
    is_deprecated_gemini_model,
)
from youtube_service import detect_yoga_video, format_timestamp

SUPPORTED_OUTPUT_LANGUAGES: dict[str, str] = {
    "en": "English",
    "hi": "Hindi",
    "te": "Telugu",
    "ta": "Tamil",
}

MYMEMORY_LANG_MAP = {
    "en": "en-IN",
    "hi": "hi-IN",
    "te": "te-IN",
    "mr": "mr-IN",
    "ta": "ta-IN",
    "kn": "kn-IN",
    "ml": "ml-IN",
    "ur": "ur-PK",
}

HINDI_STOPWORDS = {
    "और", "का", "के", "की", "को", "में", "से", "पर", "है", "हैं", "था", "थे", "थी",
    "यह", "वह", "इस", "उस", "एक", "भी", "ही", "तो", "ने", "कर", "करना", "किया",
    "लिए", "साथ", "या", "जो", "कि", "नहीं", "आप", "हम", "मैं", "गया", "गई", "होता",
}

TELUGU_STOPWORDS = {
    "మరియు", "ఈ", "ఆ", "ఒక", "లో", "కు", "కి", "నుండి", "తో", "పై", "అని", "ఉంది",
    "ఉన్నాయి", "చేసి", "కోసం", "కానీ", "అది", "ఇది", "మీరు", "మేము", "నేను", "కూడా",
    "చాలా", "ద్వారా", "అయినా", "గా", "కాదు", "వల్ల",
}

TAMIL_STOPWORDS = {
    "மற்றும்", "இந்த", "அந்த", "ஒரு", "இல்", "கு", "க்கு", "இருந்து", "உடன்", "மேல்", "என்று",
    "உள்ளது", "உள்ளன", "செய்து", "ஆனால்", "அது", "இது", "நீங்கள்", "நாம்", "நான்", "கூட",
    "மிகவும்", "மூலம்", "என", "இல்லை", "உங்கள்", "என்", "அவர்", "அவர்கள்",
}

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

PROGRAMMING_CONCEPTS_GLOSSARY: list[tuple[str, str, str]] = [
    (r"\bpython\b", "Python", "A popular, beginner-friendly programming language used for web apps, automation, and AI."),
    (r"\bflask\b", "Flask", "A lightweight Python web framework used to build websites and API routes."),
    (r"\bapi\b|\bapis\b", "API (Application Programming Interface)", "A structured way for two software programs to talk to each other and exchange data."),
    (r"\brest\s+api[s]?\b|\brestful\b", "REST API", "A web API style that uses standard HTTP methods like GET and POST to send and receive JSON data."),
    (r"\bjson\b", "JSON", "A human-readable text format (key-value pairs) used to send structured data between servers and browsers."),
    (r"\bsql\b", "SQL", "Structured Query Language used to store, search, update, and delete data in relational databases."),
    (r"\bsqlite\b", "SQLite", "A lightweight, file-based SQL database that stores all tables in a single portable file."),
    (r"\bhtml\b", "HTML", "The standard markup language that defines the structure and sections of a web page."),
    (r"\bcss\b", "CSS", "The styling language that controls colors, spacing, fonts, and responsive layout on a web page."),
    (r"\bjavascript\b|\bjs\b", "JavaScript", "The programming language that makes web pages interactive inside the browser."),
    (r"\breact\b", "React", "A JavaScript library for building reusable user interface components."),
    (r"\bvariable[s]?\b", "Variable", "A named container in code that stores a value such as text, numbers, or lists."),
    (r"\bfunction[s]?\b|\bdef\b", "Function", "A reusable block of code designed to perform one specific task when called."),
    (r"\bloop[s]?\b|\bfor loop\b|\bwhile loop\b", "Loop", "A programming structure that repeats a block of instructions multiple times."),
    (r"\brecursion\b|\brecursive\b", "Recursion", "A technique where a function solves a problem by calling itself on smaller inputs."),
    (r"\barray[s]?\b|\blist[s]?\b", "List / Array", "An ordered collection of multiple values stored together in one variable."),
    (r"\bdictionar(?:y|ies)\b|\bhash ?map\b", "Dictionary / Map", "A data structure that stores values under unique keys for fast lookup."),
    (r"\bclass(?:es)?\b|\boop\b", "Class / Object-Oriented Programming", "A blueprint for creating objects that bundle data and functions together."),
    (r"\binheritance\b", "Inheritance", "An object-oriented feature where a new class reuses properties and methods from an existing class."),
    (r"\bdatabase[s]?\b", "Database", "An organized system for storing and retrieving structured information reliably."),
    (r"\bserver[s]?\b|\bbackend\b", "Server / Backend", "The program or computer that processes requests, runs logic, and sends responses to users."),
    (r"\bhttp\b|\bhttps\b", "HTTP / HTTPS", "The web protocol browsers and servers use to request and deliver web pages and data."),
    (r"\bgit\b|\bgithub\b", "Git / Version Control", "A tool that tracks code changes over time so developers can collaborate and revert safely."),
    (r"\bdocker\b|\bcontainer[s]?\b", "Docker / Containers", "A tool that packages code and its dependencies together so it runs consistently anywhere."),
    (r"\balgorithm[s]?\b", "Algorithm", "A clear step-by-step procedure for solving a problem or processing data."),
    (r"\bexception[s]?\b|\btry[- ]except\b", "Exception Handling", "Code that catches runtime errors cleanly so a program does not crash unexpectedly."),
    (r"\basync(?:hronous)?\b|\bawait\b", "Asynchronous Programming", "Running slow tasks like network calls without freezing the rest of the program."),
    (r"\bvirtual environment\b|\bvenv\b", "Virtual Environment", "An isolated Python folder that keeps a project's package versions separate from system Python."),
    (r"\bmachine learning\b|\bneural network[s]?\b", "Machine Learning / AI", "Software methods that learn patterns from data to make predictions, recognize speech, or summarize text."),
    (r"\bcompiler\b|\binterpreter\b", "Compiler / Interpreter", "A program that translates human-written source code into instructions a computer can run."),
    (r"\bc language\b|\bc programming\b|\bstdio\.h\b|\bint main\b", "C Programming Language", "A foundational, fast programming language used to build operating systems, compilers, and embedded software."),
    (r"\bpointer[s]?\b", "Pointer", "A variable in C/C++ that stores the memory address of another variable."),
    (r"\bheader file[s]?\b|\b#include\b", "Header File (#include)", "A file containing function declarations and library definitions imported at the top of a C program."),
    (r"\bprintf\b|\bscanf\b", "printf / scanf", "Standard C functions used to print output to the screen (printf) and read user input (scanf)."),
    (r"\bdata type[s]?\b|\bint\b|\bfloat\b|\bchar\b", "Data Types (int, float, char)", "Categories that tell the compiler what kind of value a variable holds, such as integers, decimals, or characters."),
    (r"\bstruct(?:ure)?\b", "Struct", "A custom C data type that groups multiple related variables under one name."),
    (r"\bconditional[s]?\b|\bif[- ]else\b|\bswitch\b", "Conditional Statements (if / else)", "Control structures that run different code blocks depending on whether a condition is true or false."),
    (r"\bsyntax\b", "Syntax", "The exact grammar and punctuation rules a programming language requires for code to compile or run."),
]


def _extract_technical_concepts(text: str, max_items: int = 8) -> list[dict[str, str]]:
    """Identify programming or technical terms actually mentioned in the text and explain them simply."""
    low = (text or "").lower()
    found: list[dict[str, str]] = []
    for pattern, term, explanation in PROGRAMMING_CONCEPTS_GLOSSARY:
        if re.search(pattern, low):
            found.append({"term": term, "explanation": explanation})
            if len(found) >= max_items:
                break
    return found


class SummarizerError(Exception):
    """Raised when summarization fails safely without leaking secrets."""

    def __init__(self, message: str, status_code: int = 500):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _sanitize_error(err: Exception, secret_key: str = "") -> str:
    msg = str(err).strip()
    err_type = type(err).__name__
    if not msg:
        msg = err_type
    elif "timeout" in err_type.lower() and "timeout" not in msg.lower():
        msg = f"{err_type}: {msg}"
    if secret_key:
        msg = msg.replace(secret_key, "[REDACTED]")
    msg = re.sub(r"AIza[0-9A-Za-z_-]{20,}", "[REDACTED]", msg)
    msg = re.sub(r"AQ\.[0-9A-Za-z._-]{16,}", "[REDACTED]", msg)
    return msg


def normalize_output_language(lang: str | None) -> str:
    """Restrict output language strictly to English ('en'), Hindi ('hi'), or Telugu ('te')."""
    code = (lang or "en").strip().lower()
    if code in SUPPORTED_OUTPUT_LANGUAGES:
        return code
    return "en"


def detect_text_script(text: str) -> str:
    """Detect whether text is primarily Devanagari ('hi'), Telugu ('te'), Tamil ('ta'), or Latin ('en')."""
    devanagari = len(re.findall(r"[\u0900-\u097F]", text or ""))
    telugu = len(re.findall(r"[\u0C00-\u0C7F]", text or ""))
    tamil = len(re.findall(r"[\u0B80-\u0BFF]", text or ""))
    latin = len(re.findall(r"[A-Za-z]", text or ""))
    if devanagari > telugu and devanagari > tamil and devanagari > latin and devanagari >= 10:
        return "hi"
    if telugu > devanagari and telugu > tamil and telugu > latin and telugu >= 10:
        return "te"
    if tamil > devanagari and tamil > telugu and tamil > latin and tamil >= 10:
        return "ta"
    return "en"


_GTX_COOLDOWN_UNTIL = 0.0


def _translate_single_gtx(text: str, target_lang: str, source_lang: str = "auto") -> str | None:
    global _GTX_COOLDOWN_UNTIL
    if time.time() < _GTX_COOLDOWN_UNTIL:
        return None
    try:
        params = {"client": "gtx", "sl": source_lang or "auto", "tl": target_lang, "dt": "t"}
        resp = requests.post(
            "https://translate.googleapis.com/translate_a/single",
            params=params,
            data={"q": text},
            timeout=12,
        )
        if resp.status_code == 429:
            _GTX_COOLDOWN_UNTIL = time.time() + 45.0
            return None
        if resp.status_code == 200:
            data = resp.json()
            if isinstance(data, list) and data and isinstance(data[0], list):
                joined = "".join(str(part[0]) for part in data[0] if isinstance(part, list) and part and part[0])
                if joined.strip():
                    return joined.strip()
    except (requests.RequestException, ValueError, IndexError, TypeError):
        pass
    return None


def _translate_single_mymemory(text: str, target_lang: str, source_lang: str) -> str | None:
    src = MYMEMORY_LANG_MAP.get(source_lang)
    tgt = MYMEMORY_LANG_MAP.get(target_lang)
    if not src or not tgt or src == tgt:
        return None
    try:
        out = MyMemoryTranslator(source=src, target=tgt).translate(text[:490])
        if out and out.strip():
            return out.strip()
    except Exception:
        pass
    return None


def translate_texts_batch(
    texts: list[str],
    target_lang: str,
    source_lang: str = "auto",
) -> tuple[list[str], bool, str]:
    """Translate a list of strings into English, Hindi, Telugu, or Tamil using free endpoints without faking."""
    target = normalize_output_language(target_lang)
    if not texts:
        return [], False, ""

    indexed_non_empty = [(i, t.strip()) for i, t in enumerate(texts) if t and t.strip()]
    if not indexed_non_empty:
        return list(texts), False, ""

    results = list(texts)
    delimiter = "\n[[RV_SPLIT]]\n"
    # Group into batches <= 3400 chars (sent via POST) to translate full transcripts quickly.
    batches: list[list[tuple[int, str]]] = []
    current_batch: list[tuple[int, str]] = []
    current_len = 0
    for idx, txt in indexed_non_empty:
        if current_batch and current_len + len(txt) + len(delimiter) > 3400:
            batches.append(current_batch)
            current_batch = []
            current_len = 0
        current_batch.append((idx, txt))
        current_len += len(txt) + len(delimiter)
    if current_batch:
        batches.append(current_batch)

    translated_indices: set[int] = set()
    detected_src = source_lang if source_lang in {"en", "hi", "te", "ta"} else detect_text_script(" ".join(t for _, t in indexed_non_empty))

    for batch in batches:
        combined = delimiter.join(t for _, t in batch)
        translated_combined = _translate_single_gtx(combined, target_lang=target, source_lang="auto")
        if translated_combined:
            parts = [p.strip() for p in re.split(r"\[\s*\[\s*rv[_\s-]*split\s*\]\s*\]", translated_combined, flags=re.IGNORECASE)]
            if len(parts) == len(batch) and all(parts):
                for (orig_idx, _), tr_val in zip(batch, parts):
                    results[orig_idx] = tr_val
                    translated_indices.add(orig_idx)
                continue

        # Fast line-by-line retry in one request before individual item fallback.
        newline_combined = "\n".join(t.replace("\n", " ").strip() for _, t in batch)
        translated_lines = _translate_single_gtx(newline_combined, target_lang=target, source_lang="auto")
        if translated_lines:
            line_parts = [p.strip() for p in translated_lines.splitlines() if p.strip()]
            if len(line_parts) == len(batch):
                for (orig_idx, _), tr_val in zip(batch, line_parts):
                    results[orig_idx] = tr_val
                    translated_indices.add(orig_idx)
                continue

        # Bounded sub-batch fallback (10 items at a time), collecting unresolved items for fast parallel translation
        unresolved: list[tuple[int, str]] = []
        for start in range(0, len(batch), 10):
            sub = batch[start : start + 10]
            sub_joined = "\n".join(t.replace("\n", " ").strip() for _, t in sub)
            sub_tr = _translate_single_gtx(sub_joined, target_lang=target, source_lang="auto")
            sub_parts = [p.strip() for p in (sub_tr or "").splitlines() if p.strip()]
            if sub_tr and len(sub_parts) == len(sub):
                for (orig_idx, _), tr_val in zip(sub, sub_parts):
                    results[orig_idx] = tr_val
                    translated_indices.add(orig_idx)
            else:
                unresolved.extend(sub)

        if unresolved:
            def _tr_one(pair: tuple[int, str]) -> tuple[int, str | None]:
                idx, raw_t = pair
                tr_item = _translate_single_gtx(raw_t, target_lang=target, source_lang="auto")
                if not tr_item and len(unresolved) <= 5:
                    tr_item = _translate_single_mymemory(raw_t, target_lang=target, source_lang=detected_src)
                return idx, tr_item

            with ThreadPoolExecutor(max_workers=min(3, len(unresolved))) as pool:
                for orig_idx, tr_item in pool.map(_tr_one, unresolved):
                    if tr_item:
                        results[orig_idx] = tr_item
                        translated_indices.add(orig_idx)

    min_required = max(1, int(len(indexed_non_empty) * 0.7))
    if len(translated_indices) >= min_required:
        return results, True, f"Translated to {SUPPORTED_OUTPUT_LANGUAGES[target]}."
    return (
        list(texts),
        False,
        f"Could not translate full text to {SUPPORTED_OUTPUT_LANGUAGES[target]} right now (free endpoint limit).",
    )


def _group_segments_for_translation(
    segments: list[dict[str, Any]],
    max_words: int = 24,
) -> list[dict[str, Any]]:
    """Combine short auto-caption fragments into readable timestamped clauses for fast translation."""
    grouped: list[dict[str, Any]] = []
    buf_words: list[str] = []
    buf_start = 0.0
    buf_ts = "00:00"
    for seg in segments:
        words = str(seg.get("text") or "").strip().split()
        if not words:
            continue
        if not buf_words:
            buf_start = float(seg.get("start", 0.0) or 0.0)
            buf_ts = str(seg.get("timestamp") or format_timestamp(buf_start))
        buf_words.extend(words)
        if len(buf_words) >= max_words:
            grouped.append(
                {
                    "start": buf_start,
                    "duration": 0.0,
                    "timestamp": buf_ts,
                    "text": " ".join(buf_words),
                }
            )
            buf_words = []
    if buf_words:
        grouped.append(
            {
                "start": buf_start,
                "duration": 0.0,
                "timestamp": buf_ts,
                "text": " ".join(buf_words),
            }
        )
    return grouped


def translate_segments_batch(
    segments: list[dict[str, Any]],
    target_lang: str,
    source_lang: str = "auto",
) -> tuple[list[dict[str, Any]], bool, str]:
    """Translate full transcript segments while keeping original timestamps unchanged."""
    if not segments:
        return [], False, ""
    working = _group_segments_for_translation(segments) if len(segments) > 220 else segments
    raw_texts = [str(seg.get("text") or "").strip() for seg in working]
    translated_texts, applied, note = translate_texts_batch(
        raw_texts,
        target_lang=target_lang,
        source_lang=source_lang,
    )
    if not applied:
        return [], False, note
    out_segments: list[dict[str, Any]] = []
    for seg, tr_txt in zip(working, translated_texts):
        out_segments.append(
            {
                "start": seg.get("start", 0.0),
                "duration": seg.get("duration", 0.0),
                "timestamp": seg.get("timestamp", "00:00"),
                "text": tr_txt,
            }
        )
    return out_segments, True, note


def _translate_segments_with_gemini_fallback(
    client: genai.Client,
    model_name: str,
    segments: list[dict[str, Any]],
    target_lang_name: str,
    target_lang: str = "en",
) -> tuple[list[dict[str, Any]], bool]:
    """Translate grouped transcript segments cleanly via Gemini using numbered lines."""
    if not segments:
        return [], False
    if len(segments) > 220:
        working = _group_segments_for_translation(segments, max_words=55)
    elif len(segments) > 100:
        working = _group_segments_for_translation(segments, max_words=30)
    else:
        working = list(segments)

    working = working[:180]
    translated_map: dict[int, str] = {}
    chunks = [working[start : start + 30] for start in range(0, len(working), 30)]

    def _translate_chunk(chunk_info: tuple[int, list[dict[str, Any]]]) -> list[tuple[int, str]]:
        base_idx, chunk = chunk_info
        numbered = "\n".join(
            f"[{base_idx + j}] {str(seg.get('text') or '').replace(chr(10), ' ').strip()}"
            for j, seg in enumerate(chunk)
        )
        tr_prompt = (
            f"Translate each numbered line below by meaning into natural {target_lang_name} ({target_lang}) script ONLY. "
            f"Keep EVERY [number] prefix at the start of its line and output ONLY the translated lines in order:\n\n{numbered}"
        )
        try:
            resp, _ = _generate_content_with_model_fallback(
                client=client,
                preferred_model=model_name,
                contents=tr_prompt,
                config=types.GenerateContentConfig(temperature=0.1),
            )
            parsed_pairs: list[tuple[int, str]] = []
            for raw_ln in (resp.text or "").splitlines():
                m = re.match(r"^\s*\[(\d+)\]\s*(.+)$", raw_ln)
                if m:
                    parsed_pairs.append((int(m.group(1)), m.group(2).strip()))
            return parsed_pairs
        except Exception:
            return []

    with ThreadPoolExecutor(max_workers=min(2, len(chunks))) as pool:
        for pairs in pool.map(_translate_chunk, [(i * 30, ch) for i, ch in enumerate(chunks)]):
            for idx, txt in pairs:
                if txt:
                    translated_map[idx] = txt

    if len(translated_map) < max(1, int(len(working) * 0.5)):
        return [], False

    out: list[dict[str, Any]] = []
    for idx, seg in enumerate(working):
        tr_txt = translated_map.get(idx) or str(seg.get("text") or "").strip()
        out.append(
            {
                "start": seg.get("start", 0.0),
                "duration": seg.get("duration", 0.0),
                "timestamp": seg.get("timestamp", "00:00"),
                "text": tr_txt,
            }
        )
    return out, True


WORD_TOKEN_RE = re.compile(
    r"(?:[^\W\d_]|[\u0900-\u0DFF\u0600-\u06FF\u0750-\u077F\u200C\u200D]){2,}",
    flags=re.UNICODE,
)
MARATHI_MARKER_RE = re.compile(r"(?:^|\s)(?:आहे|आहेत|नाही|यांनी|केले|केला|येथे|मध्ये|पासून|मुळे|त्यांनी|झाले)(?=\s|$)")


def _tokenize(text: str) -> list[str]:
    all_stops = STOPWORDS | HINDI_STOPWORDS | TELUGU_STOPWORDS | TAMIL_STOPWORDS
    return [
        w
        for w in WORD_TOKEN_RE.findall((text or "").lower())
        if w not in all_stops
    ]


def _build_sentences_from_segments(segments: list[dict[str, Any]], transcript_text: str) -> list[dict[str, Any]]:
    """Split transcript into well-formed sentences or natural timestamped clauses."""
    # Check if punctuation exists in the transcript (supports English .!?, Hindi/Marathi ।/॥, Urdu ۔).
    punct_sentences = [
        s.strip()
        for s in re.split(r"(?<=[.!?।॥۔])\s+", transcript_text)
        if len(s.strip().split()) >= 4
    ]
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


def _translate_summary_dict(
    summary: dict[str, Any],
    target_lang: str,
    source_lang_hint: str = "auto",
) -> dict[str, Any]:
    """Translate summary fields into English, Hindi, Telugu, or Tamil while keeping timestamps unchanged."""
    target = normalize_output_language(target_lang)
    target_name = SUPPORTED_OUTPUT_LANGUAGES[target]
    sample_text = f"{summary.get('executive_summary', '')} {' '.join(summary.get('key_takeaways', []))}"
    detected_script = detect_text_script(sample_text)

    # Skip translation ONLY when text genuinely matches target language (never skip Marathi -> Hindi just for Devanagari script).
    src_code = (source_lang_hint or "auto").split("-")[0].lower()
    looks_marathi = bool(MARATHI_MARKER_RE.search(sample_text))
    same_lang = (
        detected_script == target
        and (src_code == target or (src_code in {"auto", "manual", "web", "multimodal"} and not (target == "hi" and looks_marathi)))
    )
    if same_lang:
        summary["output_language"] = target
        summary["output_language_name"] = target_name
        summary["translation_applied"] = False
        summary["translation_note"] = f"Output in {target_name}."
        return summary

    flat_texts: list[str] = []
    setters: list[Any] = []

    def queue_str(val: str, setter_fn: Any) -> None:
        if val and val.strip():
            idx = len(flat_texts)
            flat_texts.append(val)
            setters.append((idx, setter_fn))

    queue_str(summary.get("executive_summary", ""), lambda v: summary.__setitem__("executive_summary", v))
    queue_str(summary.get("simple_explanation", ""), lambda v: summary.__setitem__("simple_explanation", v))
    queue_str(summary.get("main_conclusion", ""), lambda v: summary.__setitem__("main_conclusion", v))

    for list_key in ("key_takeaways", "hr_learning_fit", "action_items", "detected_topics"):
        arr = summary.get(list_key) or []
        for i, item in enumerate(arr):
            queue_str(str(item), lambda v, k=list_key, idx=i: summary[k].__setitem__(idx, v))

    for h in summary.get("timestamped_highlights") or []:
        queue_str(str(h.get("highlight", "")), lambda v, obj=h: obj.__setitem__("highlight", v))

    for sp in summary.get("spoken_observations") or []:
        queue_str(str(sp.get("statement", "")), lambda v, obj=sp: obj.__setitem__("statement", v))

    for tc in summary.get("technical_concepts") or []:
        queue_str(str(tc.get("term", "")), lambda v, obj=tc: obj.__setitem__("term", v))
        queue_str(str(tc.get("explanation", "")), lambda v, obj=tc: obj.__setitem__("explanation", v))

    yoga = summary.get("yoga_analysis")
    if isinstance(yoga, dict):
        queue_str(str(yoga.get("frame_analysis_status", "")), lambda v, y=yoga: y.__setitem__("frame_analysis_status", v))
        for p in yoga.get("poses_identified") or []:
            queue_str(str(p.get("pose_name", "")), lambda v, obj=p: obj.__setitem__("pose_name", v))
            queue_str(str(p.get("how_performed", "")), lambda v, obj=p: obj.__setitem__("how_performed", v))
            queue_str(str(p.get("instructor_cue", "")), lambda v, obj=p: obj.__setitem__("instructor_cue", v))
        for s in yoga.get("spoken_instructions") or []:
            queue_str(str(s.get("instruction", "")), lambda v, obj=s: obj.__setitem__("instruction", v))
        for c in yoga.get("instructor_cues") or []:
            queue_str(str(c.get("cue", "")), lambda v, obj=c: obj.__setitem__("cue", v))
        step_re = re.compile(r"^((?:Step\s+\d+\s*)?\[[^\]]+\]\s*[—-]?\s*)(.+)$")
        for i, step_text in enumerate(yoga.get("step_by_step_sequence") or []):
            m = step_re.match(str(step_text))
            if m:
                prefix, body = m.group(1), m.group(2)
                queue_str(
                    body,
                    lambda v, y=yoga, idx=i, pfx=prefix: y["step_by_step_sequence"].__setitem__(idx, f"{pfx}{v}"),
                )
            else:
                queue_str(
                    str(step_text),
                    lambda v, y=yoga, idx=i: y["step_by_step_sequence"].__setitem__(idx, v),
                )

    translated, applied, note = translate_texts_batch(flat_texts, target_lang=target, source_lang=src_code)
    if applied:
        for idx, setter_fn in setters:
            setter_fn(translated[idx])

    summary["output_language"] = target
    summary["output_language_name"] = target_name
    summary["translation_applied"] = applied
    summary["translation_note"] = note
    return summary


def summarize_demo_extractive(
    transcript_payload: dict[str, Any],
    summary_style: str = "executive",
    output_language: str = "en",
) -> dict[str, Any]:
    """Generate an honest local extractive summary from real text/captions without an API key."""
    target_lang = normalize_output_language(output_language)
    orig_segments = transcript_payload.get("segments", [])
    orig_text = transcript_payload.get("transcript_text", "")
    content_category = transcript_payload.get("content_category", "youtube_video")
    src_code = str(transcript_payload.get("transcript_language_code") or "auto").split("-")[0].lower()
    detected_script = detect_text_script(orig_text)

    translated_segments: list[dict[str, Any]] = []
    pre_translated_note = ""
    working_segments = orig_segments
    working_text = orig_text
    already_translated = False

    # If the source language differs from output_language, translate full transcript segments first
    # so both the Full Translation view and English/Hindi/Telugu summary come from translated content.
    # For same-language video transcripts (e.g. English captions + English output), keep a separate
    # translated_segments copy too so BOTH Original and Translated transcripts render clearly.
    needs_translation = detected_script != target_lang or (
        src_code not in {"auto", target_lang, "manual", "web", "multimodal"}
    )
    is_video_cat = content_category in {"youtube_video", "yoga_video"}
    if needs_translation and orig_segments:
        translated_segments, tr_ok, pre_translated_note = translate_segments_batch(
            orig_segments,
            target_lang=target_lang,
            source_lang=src_code if src_code in {"en", "hi", "te", "ta"} else "auto",
        )
        if tr_ok and translated_segments:
            working_segments = translated_segments
            working_text = " ".join(s["text"] for s in translated_segments)
            already_translated = True
    elif is_video_cat and orig_segments:
        translated_segments = [dict(s) for s in orig_segments]
        cap_lang = str(transcript_payload.get("transcript_language") or SUPPORTED_OUTPUT_LANGUAGES[target_lang])
        spoken_lang = str(transcript_payload.get("detected_spoken_language") or "")
        if transcript_payload.get("caption_language_mismatch") and spoken_lang:
            pre_translated_note = (
                f"Available captions ({cap_lang}) already match {SUPPORTED_OUTPUT_LANGUAGES[target_lang]} output "
                f"(audio detected as {spoken_lang}; captions extracted in {cap_lang})."
            )
        else:
            pre_translated_note = f"Original captions ({cap_lang}) already match {SUPPORTED_OUTPUT_LANGUAGES[target_lang]} output."

    sentences = _build_sentences_from_segments(working_segments, working_text)

    if not sentences:
        raise SummarizerError("Cannot summarize empty content.", 422)

    scored = _score_sentences(sentences)
    all_tokens = _tokenize(working_text)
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

    # Simple plain-language explanation grounded in the opening + core points.
    first_sentence = sentences[0]["text"] if sentences else ""
    last_sentence = sentences[-1]["text"] if len(sentences) > 1 else ""
    topic_label = ", ".join(top_keywords[:4]) if top_keywords else "this topic"
    if content_category == "yoga_video":
        yoga_analysis = _extract_yoga_analysis_from_transcript(working_segments)
        pose_names = [p["pose_name"] for p in yoga_analysis["poses_identified"]]
        pose_summary = ", ".join(pose_names) if pose_names else "the guided breathing and movement cues"
        simple_explanation = (
            f"In simple terms, this yoga session guides you step by step through {pose_summary}. "
            f"{first_sentence}"
        ).strip()
        main_conclusion = last_sentence or "Follow each pose at your own comfortable pace using the instructor's breathing cues."
    elif is_web:
        yoga_analysis = None
        pub = transcript_payload.get("publisher") or transcript_payload.get("author_name") or "the publisher"
        simple_explanation = (
            f"In simple terms, this article from {pub} focuses on {topic_label}. "
            f"{first_sentence}"
        ).strip()
        main_conclusion = last_sentence or executive_summary
    else:
        yoga_analysis = None
        simple_explanation = (
            f"In simple terms, this video explains {topic_label}. "
            f"{first_sentence}"
        ).strip()
        main_conclusion = last_sentence or executive_summary

    # Identify HR & L&D / workplace themes and technical/programming concepts actually present.
    technical_concepts = [] if content_category == "yoga_video" else _extract_technical_concepts(f"{orig_text} {working_text}")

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
            "General knowledge / technical learning content — key recurring concepts are listed below."
        )

    if top_keywords:
        hr_learning_fit.append(f"Most frequent concepts: {', '.join(top_keywords[:5])}.")

    word_count = int(transcript_payload.get("word_count", 0))
    est_read_min = max(1, round(word_count / 200))
    source_noun = "article text" if is_web else "extracted speech/captions"
    hr_learning_fit.append(
        f"Digest length: {word_count} words (~{est_read_min} min read) from {source_noun}."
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
            "Review the timestamped highlights above and tag clips relevant to your current learning modules.",
            "Document 1–2 measurable takeaways to practice from this session.",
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

    spoken_obs = (
        [{"timestamp": h["timestamp"], "seconds": h["seconds"], "statement": h["highlight"]} for h in highlights]
        if not is_web
        else []
    )

    result = {
        "content_category": content_category,
        "executive_summary": executive_summary,
        "simple_explanation": simple_explanation,
        "key_takeaways": key_takeaways,
        "main_conclusion": main_conclusion,
        "technical_concepts": technical_concepts,
        "translated_segments": translated_segments,
        "translated_transcript_text": " ".join(s["text"] for s in translated_segments) if translated_segments else "",
        "hr_learning_fit": hr_learning_fit,
        "timestamped_highlights": highlights,
        "visual_observations": [],
        "spoken_observations": spoken_obs,
        "action_items": action_items,
        "detected_topics": detected_themes[:4] if detected_themes else top_keywords[:4],
        "yoga_analysis": yoga_analysis,
        "news_metadata": news_metadata,
        "style_label": STYLE_LABELS.get(summary_style, STYLE_LABELS["executive"]),
        "mode_used": "demo_extractive",
        "mode_label": (
            "DEMO / SAMPLE (Preloaded Offline Example — No API Key)"
            if transcript_payload.get("source_kind") == "offline_sample"
            else "Demo Mode (Local Extractive Engine — No Paid API)"
        ),
        "model_name": "Local Extractive NLP Engine",
    }

    if already_translated:
        # Summary body was extracted from translated segments; only translate remaining English wrapper phrases if target_lang != en.
        if target_lang != "en":
            return _translate_summary_dict(result, target_lang=target_lang, source_lang_hint="en")
        result["output_language"] = target_lang
        result["output_language_name"] = SUPPORTED_OUTPUT_LANGUAGES[target_lang]
        result["translation_applied"] = True
        result["translation_note"] = pre_translated_note or f"Translated to {SUPPORTED_OUTPUT_LANGUAGES[target_lang]}."
        return result

    return _translate_summary_dict(
        result,
        target_lang=target_lang,
        source_lang_hint=src_code,
    )


def _extract_json_block(raw_text: str) -> dict[str, Any]:
    cleaned = (raw_text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end > start:
            candidate = re.sub(r",\s*([}\]])", r"\1", cleaned[start : end + 1])
            return json.loads(candidate)
        raise


def _create_genai_client(api_key: str, timeout_ms: int = 16000) -> genai.Client:
    """Create a Gemini SDK client with fail-fast timeout and single-attempt routing across models."""
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            timeout=timeout_ms,
            retry_options=types.HttpRetryOptions(attempts=1),
        ),
    )


def _is_auth_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(
        marker in msg
        for marker in ("api_key_invalid", "api key not valid", "401", "403", "unauthenticated", "permission_denied")
    )


def _should_fallback_to_next_model(exc: Exception) -> bool:
    if _is_auth_error(exc):
        return False
    msg = str(exc).lower()
    return any(
        marker in msg
        for marker in (
            "404",
            "not_found",
            "not found",
            "no longer available",
            "is not supported for generatecontent",
            "429",
            "resource_exhausted",
            "quota",
            "rate limit",
            "503",
            "unavailable",
            "high demand",
            "overloaded",
            "504",
            "deadline_exceeded",
            "timed out",
            "readtimeout",
        )
    )


def _model_sort_key(name: str) -> tuple[int, int, int, str]:
    """Rank newer Gemini versions and fast flash-lite / flash variants ahead of older/preview models."""
    low = name.lower()
    m = re.search(r"gemini-(\d+)(?:\.(\d+))?", low)
    major = int(m.group(1)) if m else 0
    minor = int(m.group(2)) if m and m.group(2) else 0
    tier_bonus = 2 if "flash-lite" in low else (1 if "flash" in low else 0)
    stable_bonus = 0 if ("preview" in low or "exp" in low) else 1
    return (major, minor, tier_bonus * 10 + stable_bonus, low)


def _discover_available_gemini_models(client: genai.Client) -> list[str]:
    """Query Gemini Models API for active non-legacy generateContent text/multimodal models."""
    try:
        discovered: list[str] = []
        for m in client.models.list():
            name = str(getattr(m, "name", "") or "").removeprefix("models/")
            if not name.startswith("gemini-") or is_deprecated_gemini_model(name):
                continue
            low = name.lower()
            if any(skip in low for skip in ("embedding", "tts", "image", "live", "nano-banana", "omni")):
                continue
            actions = [str(a) for a in (getattr(m, "supported_actions", None) or [])]
            if not actions or "generateContent" in actions:
                discovered.append(name)
        discovered.sort(key=_model_sort_key, reverse=True)
        return discovered
    except Exception:
        return []


def is_transient_gemini_outage(err_or_msg: Exception | str) -> bool:
    """Return True if an error indicates temporary Gemini server overload/timeout (503/504)."""
    low = str(err_or_msg).lower()
    if any(auth in low for auth in ("401", "403", "api_key_invalid", "api key not valid", "unauthenticated", "permission_denied", "429", "resource_exhausted", "quota")):
        return False
    return any(
        marker in low
        for marker in ("503", "unavailable", "high demand", "overloaded", "504", "deadline_exceeded", "timed out", "readtimeout")
    )


def _format_gemini_user_error(exc: Exception, secret_key: str) -> str:
    safe_msg = _sanitize_error(exc, secret_key)
    low = safe_msg.lower()
    if _is_auth_error(exc):
        return f"Invalid or unauthorized Gemini API key ({safe_msg}). Check GEMINI_API_KEY in .env or switch to Demo Mode."
    if any(k in low for k in ("429", "resource_exhausted", "quota", "rate limit")):
        return f"Gemini free-tier quota or rate limit exceeded ({safe_msg}). Wait briefly or switch to Demo Mode."
    if any(k in low for k in ("503", "unavailable", "high demand", "504", "deadline_exceeded", "timed out")):
        return f"Google Gemini servers are temporarily overloaded or timed out ({safe_msg}). Try again shortly or switch to Demo Mode."
    return f"Gemini API request failed ({safe_msg}). You can switch to Demo Mode anytime without an API key."


def _generate_content_with_model_fallback(
    client: genai.Client,
    preferred_model: str,
    contents: Any,
    config: types.GenerateContentConfig,
) -> tuple[Any, str]:
    """Call Gemini generate_content and fall back cleanly across active non-legacy models."""
    candidates: list[str] = []
    for m in (preferred_model, *RECOMMENDED_GEMINI_MODELS):
        if m and not is_deprecated_gemini_model(m) and m not in candidates:
            candidates.append(m)
    if not candidates and preferred_model:
        candidates.append(preferred_model)

    last_exc: Exception | None = None
    primary_exc: Exception | None = None
    tried: set[str] = set()
    for candidate in candidates:
        tried.add(candidate)
        try:
            resp = client.models.generate_content(model=candidate, contents=contents, config=config)
            return resp, candidate
        except Exception as exc:
            if not _should_fallback_to_next_model(exc):
                raise
            last_exc = exc
            if primary_exc is None or "404" not in str(exc).lower():
                primary_exc = exc

    # Dynamic discovery fallback for future model rotations (legacy 1.x/2.x excluded).
    extra_attempts = 0
    for discovered in _discover_available_gemini_models(client):
        if discovered in tried or is_deprecated_gemini_model(discovered):
            continue
        if extra_attempts >= 4:
            break
        tried.add(discovered)
        extra_attempts += 1
        try:
            resp = client.models.generate_content(model=discovered, contents=contents, config=config)
            return resp, discovered
        except Exception as exc:
            if not _should_fallback_to_next_model(exc):
                raise
            last_exc = exc
            if primary_exc is None or "404" not in str(exc).lower():
                primary_exc = exc

    # Pass 2: brief cooldown recovery if every active model returned a transient 503/504 spike.
    if primary_exc is not None and is_transient_gemini_outage(primary_exc):
        time.sleep(1.5)
        for quick_model in candidates[:2]:
            try:
                resp = client.models.generate_content(model=quick_model, contents=contents, config=config)
                return resp, quick_model
            except Exception as exc:
                if not _should_fallback_to_next_model(exc):
                    raise
                last_exc = exc
                if "404" not in str(exc).lower():
                    primary_exc = exc

    final_exc = primary_exc or last_exc
    assert final_exc is not None
    raise final_exc


def test_gemini_text_connection(
    api_key: str | None = None,
    model_name: str | None = None,
) -> dict[str, Any]:
    """Test Gemini text generation using the configured .env key and active model."""
    resolved_key = (api_key or get_gemini_api_key()).strip()
    if not resolved_key:
        raise SummarizerError(
            "GEMINI_API_KEY is missing in .env. Add your Google AI Studio API key first.",
            400,
        )
    chosen_model = (model_name or get_gemini_model()).strip()
    try:
        client = _create_genai_client(resolved_key, timeout_ms=12000)
        resp, active_model = _generate_content_with_model_fallback(
            client=client,
            preferred_model=chosen_model,
            contents="Reply in JSON with {\"ok\": true, \"message\": \"Gemini text analysis working\"}",
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.0,
            ),
        )
        parsed = _extract_json_block(resp.text or "{}")
        return {
            "ok": True,
            "model_used": active_model,
            "response": parsed,
        }
    except Exception as exc:
        safe_msg = _sanitize_error(exc, resolved_key)
        raise SummarizerError(f"Gemini text test failed ({safe_msg}).", 502) from exc


def summarize_with_gemini(
    transcript_payload: dict[str, Any],
    summary_style: str = "executive",
    output_language: str = "en",
    api_key: str | None = None,
    model_name: str | None = None,
) -> dict[str, Any]:
    """Generate a structured summary in English, Hindi, Telugu, or Tamil using the optional Gemini API."""
    resolved_key = (api_key or get_gemini_api_key()).strip()
    if not resolved_key:
        raise SummarizerError(
            "Gemini API key is not configured. Add GEMINI_API_KEY in your .env file or switch to Demonstration Mode.",
            400,
        )

    target_lang = normalize_output_language(output_language)
    target_lang_name = SUPPORTED_OUTPUT_LANGUAGES[target_lang]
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
            "- Provide a detailed summary, important points, a plain-language explanation, and a clear main conclusion.\n"
        )
    else:
        extra_rules = (
            "- Explain the actual video content clearly alongside detailed summary points and timestamps.\n"
        )

    prompt = f"""You are a precise multilingual analyst for "Realtime-Vision Learn Fit (CSE-2261)".
Analyze ONLY the provided real source content below (which may be in English, Hindi, Telugu, Tamil, or another language).

CRITICAL RULES:
1. Base EVERY statement strictly on the provided content (and video frames if attached). NEVER invent facts, poses, quotes, or details not present.
2. OUTPUT LANGUAGE: Translate and write ALL summary values (executive_summary, simple_explanation, key_takeaways, main_conclusion, hr_learning_fit, timestamped_highlights.highlight, action_items, detected_topics, visual_observations, spoken_observations, and yoga_analysis explanations) strictly in simple, natural {target_lang_name} ({target_lang}) script ONLY. Even if the source article is in Marathi, Urdu, Tamil, Malayalam, Kannada, Telugu, or Hindi, do NOT leave sentences in the original source language unless the user selected that language.
3. Keep all timestamps (e.g. MM:SS or Section #) UNCHANGED.
4. Content category: {content_category} | Summary style: {style_desc} ({summary_style}).
{extra_rules}5. Return ONLY valid JSON (do NOT put unescaped double quotes " inside string values; use single quotes ' instead) matching this structure:
{{
  "executive_summary": "3-5 clear sentences in {target_lang_name} giving a detailed summary of the actual content.",
  "simple_explanation": "2-4 sentences in simple {target_lang_name} explaining the content clearly.",
  "key_takeaways": ["4 to 7 concise, accurate important points in {target_lang_name}"],
  "main_conclusion": "1-3 sentences in {target_lang_name} stating the main conclusion.",
  "hr_learning_fit": ["2 to 3 points in {target_lang_name} on workplace, learning, or practical relevance"],
  "timestamped_highlights": [
    {{"timestamp": "MM:SS or Section #", "seconds": 0, "highlight": "Key point in {target_lang_name} at that timestamp or section"}}
  ],
  "visual_observations": [
    {{"timestamp": "MM:SS", "seconds": 0, "observation": "Visible activity, object, demonstration, or event ONLY if video frames attached; otherwise []"}}
  ],
  "spoken_observations": [
    {{"timestamp": "MM:SS", "seconds": 0, "statement": "Important spoken point in {target_lang_name}"}}
  ],
  "technical_concepts": [
    {{"term": "Programming or technical term actually mentioned", "explanation": "Simple {target_lang_name} explanation of what it means in this content (return [] if none)"}}
  ],
  "action_items": ["2 to 4 practical next steps in {target_lang_name}"],
  "detected_topics": ["2 to 4 short topic tags in {target_lang_name}"]{yoga_schema_hint}
}}

Title/Headline: {transcript_payload.get('title', '')}
Author/Channel: {transcript_payload.get('author_name', '')}
Publisher: {transcript_payload.get('publisher', '')}
Published Date: {transcript_payload.get('published_at', '')}
Detected Spoken Audio Language: {transcript_payload.get('detected_spoken_language', 'Unknown')}
Available Caption / Source Text Language: {transcript_payload.get('transcript_language', '')}
Caption vs Audio Note: {"Available captions are in a different language from the detected spoken audio; analyze only what is stated in the available captions without guessing uncaptioned audio." if transcript_payload.get('caption_language_mismatch') else "Summarize faithfully from the provided content."}
Note: {"Content truncated at 55,000 characters due to length." if truncated else "Full extracted content included."}

CONTENT:
{content_body}
"""

    sys_inst = (
        f"You are an expert multilingual analyst and translator for Realtime-Vision Learn Fit. "
        f"ALL natural-language JSON values in your output MUST be translated by meaning into pure, natural {target_lang_name} ({target_lang}) script ONLY. "
        f"Never transliterate words phonetically and never reply in Tamil, Malayalam, Kannada, Marathi, Urdu, or another unrequested script."
    )
    frame_analysis_status = ""
    frames_used = False
    actual_model = chosen_model
    parsed: dict[str, Any] | None = None
    try:
        client = _create_genai_client(resolved_key, timeout_ms=18000)
        # Attempt multimodal video-frame + transcript analysis for live public YouTube yoga videos.
        if content_category == "yoga_video" and source_kind == "youtube_live" and transcript_payload.get("video_url"):
            try:
                video_part = types.Part.from_uri(
                    file_uri=str(transcript_payload["video_url"]),
                    mime_type="video/mp4",
                )
                response, actual_model = _generate_content_with_model_fallback(
                    client=client,
                    preferred_model=chosen_model,
                    contents=[video_part, prompt],
                    config=types.GenerateContentConfig(
                        system_instruction=sys_inst,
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
                parsed = None

        if parsed is None:
            response, actual_model = _generate_content_with_model_fallback(
                client=client,
                preferred_model=chosen_model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=sys_inst,
                    response_mime_type="application/json",
                    temperature=0.25,
                ),
            )
            parsed = _extract_json_block(response.text or "")

        if parsed and _needs_target_script_fix(str(parsed.get("executive_summary") or ""), target_lang):
            try:
                fix_prompt = (
                    f"Translate the MEANING of every human-readable string value in this JSON into fluent, natural {target_lang_name} ({target_lang}) script ONLY. "
                    f"Do NOT transliterate words sound-for-sound and do NOT leave un-translated sentences from any other source language. "
                    "Keep ALL JSON keys, numbers, and timestamps (like MM:SS or P1) unchanged. Return valid JSON only.\n\n"
                    + json.dumps(parsed, ensure_ascii=False)
                )
                fix_resp, actual_model = _generate_content_with_model_fallback(
                    client=client,
                    preferred_model=actual_model,
                    contents=fix_prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=sys_inst,
                        response_mime_type="application/json",
                        temperature=0.1,
                    ),
                )
                fixed_parsed = _extract_json_block(fix_resp.text or "")
                if isinstance(fixed_parsed, dict) and fixed_parsed.get("executive_summary"):
                    parsed = fixed_parsed
            except Exception:
                pass
            if content_category == "yoga_video":
                frame_analysis_status = (
                    "Transcript-only Gemini analysis (video-frame analysis was unavailable or not applicable; "
                    "visually observed movements are empty)."
                )
    except Exception as exc:
        raise SummarizerError(_format_gemini_user_error(exc, resolved_key), 502) from exc

    gemini_out = _normalize_gemini_response(
        parsed=parsed,
        transcript_payload=transcript_payload,
        chosen_model=actual_model,
        style_desc=style_desc,
        output_language=target_lang,
        frames_used=frames_used,
        frame_analysis_status=frame_analysis_status,
    )
    tr_sample = " ".join(
        str(s.get("text") or "") for s in (gemini_out.get("translated_segments") or [])[:4]
    )
    needs_gemini_seg_tr = (
        not gemini_out.get("translated_segments")
        or _needs_target_script_fix(tr_sample, target_lang)
    )
    if (
        needs_gemini_seg_tr
        and segments
        and content_category in {"youtube_video", "yoga_video"}
    ):
        tr_gem, ok_gem = _translate_segments_with_gemini_fallback(
            client=client,
            model_name=actual_model,
            segments=segments,
            target_lang_name=target_lang_name,
            target_lang=target_lang,
        )
        if ok_gem and tr_gem:
            gemini_out["translated_segments"] = tr_gem
            gemini_out["translated_transcript_text"] = " ".join(s["text"] for s in tr_gem)
            gemini_out["translation_applied"] = True
    return gemini_out


def _needs_target_script_fix(text: str, target_lang: str) -> bool:
    """Return True if generated summary text is still in a different script/language than target_lang."""
    txt = (text or "").strip()
    if not txt:
        return False
    script = detect_text_script(txt)
    if target_lang == "en":
        return bool(re.search(r"[\u0600-\u0DFF]", txt))
    if target_lang == "hi":
        return script != "hi" or bool(MARATHI_MARKER_RE.search(txt)) or bool(re.search(r"[\u0600-\u06FF\u0B80-\u0DFF]", txt))
    if target_lang == "te":
        return script != "te" or bool(re.search(r"[\u0600-\u0BFF\u0C80-\u0D7F]", txt))
    if target_lang == "ta":
        return script != "ta" or bool(re.search(r"[\u0600-\u0B7F\u0C00-\u0D7F]", txt))
    return False


def _normalize_gemini_response(
    *,
    parsed: dict[str, Any],
    transcript_payload: dict[str, Any],
    chosen_model: str,
    style_desc: str,
    output_language: str,
    frames_used: bool,
    frame_analysis_status: str,
) -> dict[str, Any]:
    target_lang = normalize_output_language(output_language)
    target_lang_name = SUPPORTED_OUTPUT_LANGUAGES[target_lang]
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

    visual_obs = (
        [
            {
                "timestamp": str(v.get("timestamp") or "00:00").strip(),
                "seconds": max(0, int(v.get("seconds", 0) or 0)),
                "observation": str(v.get("observation") or "").strip(),
            }
            for v in (parsed.get("visual_observations") or [])
            if isinstance(v, dict) and str(v.get("observation") or "").strip()
        ]
        if frames_used
        else []
    )
    spoken_obs = [
        {
            "timestamp": str(s.get("timestamp") or "00:00").strip(),
            "seconds": max(0, int(s.get("seconds", 0) or 0)),
            "statement": str(s.get("statement") or "").strip(),
        }
        for s in (parsed.get("spoken_observations") or [])
        if isinstance(s, dict) and str(s.get("statement") or "").strip()
    ]
    if not spoken_obs and not is_web:
        spoken_obs = [
            {"timestamp": h["timestamp"], "seconds": h["seconds"], "statement": h["highlight"]}
            for h in normalized_highlights
        ]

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

    src_code = str(transcript_payload.get("transcript_language_code") or "en").split("-")[0].lower()
    raw_tech = parsed.get("technical_concepts") or []
    technical_concepts = [
        {"term": str(t.get("term") or "").strip(), "explanation": str(t.get("explanation") or "").strip()}
        for t in raw_tech
        if isinstance(t, dict) and str(t.get("term") or "").strip()
    ]
    if not technical_concepts and target_lang == "en":
        technical_concepts = _extract_technical_concepts(str(transcript_payload.get("transcript_text") or ""))

    # Build full translated transcript segments when source differs from target output language.
    translated_segments: list[dict[str, Any]] = []
    raw_tr_segs = parsed.get("translated_transcript_segments") or []
    for seg in raw_tr_segs:
        if isinstance(seg, dict) and str(seg.get("text") or "").strip():
            sec = max(0, int(seg.get("seconds", 0) or 0))
            translated_segments.append(
                {
                    "start": float(sec),
                    "duration": 0.0,
                    "timestamp": str(seg.get("timestamp") or format_timestamp(sec)),
                    "text": str(seg.get("text") or "").strip(),
                }
            )
    translated_note_override = ""
    if not translated_segments and segments:
        raw_src_txt = str(transcript_payload.get("transcript_text") or "")
        detected_script = detect_text_script(raw_src_txt)
        looks_marathi_src = bool(MARATHI_MARKER_RE.search(raw_src_txt))
        has_other_indic_src = bool(re.search(r"[\u0600-\u06FF\u0C80-\u0D7F]", raw_src_txt)) or (
            target_lang != "ta" and bool(re.search(r"[\u0B80-\u0BFF]", raw_src_txt))
        )
        needs_seg_tr = (
            detected_script != target_lang
            or (src_code not in {"auto", target_lang, "manual", "web", "multimodal"})
            or (target_lang == "hi" and looks_marathi_src)
            or has_other_indic_src
        )
        if needs_seg_tr:
            translated_segments, _, _ = translate_segments_batch(
                segments,
                target_lang=target_lang,
                source_lang=src_code if src_code in {"en", "hi", "te", "ta"} else "auto",
            )
        elif content_category in {"youtube_video", "yoga_video"}:
            # Same-language captions (e.g. Hindi audio with English captions -> English output):
            # Keep Original and Translated sections clearly populated as requested.
            translated_segments = [dict(s) for s in segments]
            cap_lang = str(transcript_payload.get("transcript_language") or target_lang_name)
            spoken_lang = str(transcript_payload.get("detected_spoken_language") or "")
            if transcript_payload.get("caption_language_mismatch") and spoken_lang:
                translated_note_override = (
                    f"Generated in {target_lang_name} · Spoken audio: {spoken_lang} · Available captions: {cap_lang} (already matches {target_lang_name})."
                )
            else:
                translated_note_override = f"Generated in {target_lang_name} · Captions ({cap_lang}) match {target_lang_name}."

    summary_out: dict[str, Any] = {
        "content_category": content_category,
        "output_language": target_lang,
        "output_language_name": target_lang_name,
        "translation_applied": src_code != target_lang or bool(translated_segments),
        "translation_note": translated_note_override or f"Generated in {target_lang_name} by Gemini AI.",
        "executive_summary": str(parsed.get("executive_summary") or "").strip(),
        "simple_explanation": str(parsed.get("simple_explanation") or parsed.get("executive_summary") or "").strip(),
        "key_takeaways": [str(x).strip() for x in (parsed.get("key_takeaways") or []) if str(x).strip()],
        "main_conclusion": str(parsed.get("main_conclusion") or "").strip(),
        "technical_concepts": technical_concepts,
        "translated_segments": translated_segments,
        "translated_transcript_text": " ".join(s["text"] for s in translated_segments) if translated_segments else "",
        "hr_learning_fit": [str(x).strip() for x in (parsed.get("hr_learning_fit") or []) if str(x).strip()],
        "timestamped_highlights": normalized_highlights,
        "visual_observations": visual_obs,
        "spoken_observations": spoken_obs,
        "action_items": [str(x).strip() for x in (parsed.get("action_items") or []) if str(x).strip()],
        "detected_topics": [str(x).strip() for x in (parsed.get("detected_topics") or []) if str(x).strip()],
        "yoga_analysis": yoga_analysis,
        "news_metadata": news_metadata,
        "style_label": style_desc,
        "mode_used": "gemini",
        "mode_label": f"Gemini AI Mode ({chosen_model})",
        "model_name": chosen_model,
    }

    # Verify Gemini output actually matches the requested target script/language; translate if Gemini echoed Marathi/Urdu/Dravidian script.
    exec_txt = summary_out["executive_summary"]
    if _needs_target_script_fix(exec_txt, target_lang):
        summary_out = _translate_summary_dict(summary_out, target_lang=target_lang, source_lang_hint="auto")
        summary_out["translation_note"] = f"Generated in {target_lang_name} (auto-verified & translated from source script)."

    return summary_out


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
    output_language: str = "en",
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

    target_lang = normalize_output_language(output_language)
    target_lang_name = SUPPORTED_OUTPUT_LANGUAGES[target_lang]
    chosen_model = (model_name or get_gemini_model()).strip()
    style_desc = STYLE_LABELS.get(summary_style, STYLE_LABELS["executive"])

    prompt = f"""You are a precise multilingual video analyst for "Realtime-Vision Learn Fit (CSE-2261)".
Watch and listen to the uploaded video file carefully.

CRITICAL RULES:
1. Report ONLY what is actually visible in the video frames or spoken in the audio. NEVER invent movements, yoga poses, or dialogue.
2. OUTPUT LANGUAGE: Write ALL summary values in simple, natural {target_lang_name} ({target_lang}). Keep all timestamps (MM:SS) UNCHANGED.
3. Detect whether this video is a yoga instruction video ("yoga_video") or a general video ("youtube_video").
4. Separate visually observed activities/objects/demonstrations/movements from spoken instructions/audio.
5. Return ONLY valid JSON (do NOT put unescaped double quotes " inside string values; use single quotes ' instead) matching this structure:
{{
  "detected_category": "yoga_video or youtube_video",
  "executive_summary": "3-5 clear sentences in {target_lang_name} summarizing the actual video.",
  "simple_explanation": "2-4 sentences in simple {target_lang_name} explaining the video.",
  "key_takeaways": ["4 to 7 accurate key points in {target_lang_name}"],
  "main_conclusion": "1-3 sentences in {target_lang_name} giving the main conclusion.",
  "hr_learning_fit": ["2 to 3 points in {target_lang_name} on workplace, wellness, or learning relevance"],
  "timestamped_highlights": [{{"timestamp": "MM:SS", "seconds": 0, "highlight": "Key moment in {target_lang_name}"}}],
  "visual_observations": [{{"timestamp": "MM:SS", "seconds": 0, "observation": "Visible activity, object, person, or event in {target_lang_name}"}}],
  "spoken_observations": [{{"timestamp": "MM:SS", "seconds": 0, "statement": "Spoken point in {target_lang_name}"}}],
  "technical_concepts": [{{"term": "Programming/technical term if mentioned", "explanation": "Simple {target_lang_name} explanation (or [])"}}],
  "extracted_transcript_segments": [{{"timestamp": "MM:SS", "seconds": 0, "text": "Spoken line heard in original language"}}],
  "translated_transcript_segments": [{{"timestamp": "MM:SS", "seconds": 0, "text": "Same spoken line translated into {target_lang_name}"}}],
  "action_items": ["2 to 4 practical next steps in {target_lang_name}"],
  "detected_topics": ["2 to 4 topic tags in {target_lang_name}"],
  "yoga_analysis": {{
    "poses_identified": [
      {{"pose_name": "Pose name in {target_lang_name}", "timestamp": "MM:SS", "seconds": 0, "how_performed": "How performed visibly/instructed in {target_lang_name}", "instructor_cue": "Spoken cue"}}
    ],
    "visually_observed_movements": [{{"timestamp": "MM:SS", "seconds": 0, "movement": "Visible movement in frames in {target_lang_name}"}}],
    "spoken_instructions": [{{"timestamp": "MM:SS", "seconds": 0, "instruction": "Spoken instruction heard in {target_lang_name}"}}],
    "step_by_step_sequence": ["Step 1 [MM:SS] — ..."],
    "instructor_cues": [{{"timestamp": "MM:SS", "seconds": 0, "cue": "Cue heard"}}]
  }}
}}
If it is NOT a yoga video, set "yoga_analysis" to null.
Video Title: {title}
Summary Style: {style_desc}
"""

    uploaded_file = None
    actual_model = chosen_model
    client = _create_genai_client(resolved_key, timeout_ms=35000)
    try:
        uploaded_file = client.files.upload(file=str(file_path), config={"mime_type": mime_type})
        active_file = _wait_for_uploaded_file_active(client, uploaded_file)
        response, actual_model = _generate_content_with_model_fallback(
            client=client,
            preferred_model=chosen_model,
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
        chosen_model=actual_model,
        style_desc=style_desc,
        output_language=target_lang,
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
    output_language: str = "en",
    api_key: str | None = None,
    model_name: str | None = None,
) -> tuple[tuple[dict[str, Any], dict[str, Any]] | None, str]:
    """Method 2: When captions are disabled and Gemini is configured, analyze video & audio directly."""
    resolved_key = (api_key or get_gemini_api_key()).strip()
    if not resolved_key:
        return None, "GEMINI_API_KEY is not configured in .env."
    target_lang = normalize_output_language(output_language)
    target_lang_name = SUPPORTED_OUTPUT_LANGUAGES[target_lang]
    chosen_model = (model_name or get_gemini_model()).strip()
    style_desc = STYLE_LABELS.get(summary_style, STYLE_LABELS["executive"])
    title = str(metadata.get("title") or "")
    video_url = str(metadata.get("video_url") or "")
    detected_spoken = str(metadata.get("detected_spoken_language") or "Unknown")
    if not video_url:
        return None, "Video URL was missing for multimodal analysis."

    prompt = f"""You are a precise multimodal video analyst for "Realtime-Vision Learn Fit (CSE-2261)".
Analyze the attached YouTube video directly (Method 2: video frames and audio) because captions were unavailable.
Expected spoken language from metadata: {detected_spoken}.

CRITICAL RULES:
1. Report ONLY what is actually visible (activities, objects, demonstrations, people, events, or genuine yoga poses) or spoken in this video. If you cannot actually access the video content, return {{"accessible": false, "limitation_reason": "Explain why media was inaccessible"}}.
2. NEVER invent poses, dialogue, or facts.
3. OUTPUT LANGUAGE: Write ALL summary values in simple, natural {target_lang_name} ({target_lang}). Keep all timestamps (MM:SS) UNCHANGED.
4. Separate visually observed information from spoken information.
5. Return ONLY valid JSON:
{{
  "accessible": true,
  "detected_spoken_language": "Detected spoken language (e.g. Hindi, English, Telugu, Tamil)",
  "detected_category": "yoga_video or youtube_video",
  "executive_summary": "3-5 clear sentences in {target_lang_name} summarizing the actual video.",
  "simple_explanation": "2-4 sentences in simple {target_lang_name} explaining the video.",
  "key_takeaways": ["4 to 6 accurate key points in {target_lang_name}"],
  "main_conclusion": "1-3 sentences in {target_lang_name} giving the main conclusion.",
  "hr_learning_fit": ["2 to 3 points in {target_lang_name} on practical or workplace relevance"],
  "timestamped_highlights": [{{"timestamp": "MM:SS", "seconds": 0, "highlight": "Observed moment in {target_lang_name}"}}],
  "visual_observations": [{{"timestamp": "MM:SS", "seconds": 0, "observation": "Visible activity, object, demonstration, or event in {target_lang_name}"}}],
  "spoken_observations": [{{"timestamp": "MM:SS", "seconds": 0, "statement": "Spoken point heard in {target_lang_name}"}}],
  "technical_concepts": [{{"term": "Programming/technical term if mentioned", "explanation": "Simple {target_lang_name} explanation (or [])"}}],
  "extracted_transcript_segments": [{{"timestamp": "MM:SS", "seconds": 0, "text": "Spoken line heard in original language"}}],
  "translated_transcript_segments": [{{"timestamp": "MM:SS", "seconds": 0, "text": "Same spoken line translated into {target_lang_name}"}}],
  "action_items": ["2 to 4 practical next steps in {target_lang_name}"],
  "detected_topics": ["2 to 4 short topic tags in {target_lang_name}"],
  "yoga_analysis": {{
    "poses_identified": [
      {{"pose_name": "Pose name in {target_lang_name}", "timestamp": "MM:SS", "seconds": 0, "how_performed": "How performed in {target_lang_name}", "instructor_cue": "Spoken cue"}}
    ],
    "visually_observed_movements": [{{"timestamp": "MM:SS", "seconds": 0, "movement": "Visually observed movement in {target_lang_name}"}}],
    "spoken_instructions": [{{"timestamp": "MM:SS", "seconds": 0, "instruction": "Spoken cue in {target_lang_name}"}}],
    "step_by_step_sequence": ["Step 1 [MM:SS] — ..."],
    "instructor_cues": [{{"timestamp": "MM:SS", "seconds": 0, "cue": "Cue heard"}}]
  }}
}}
If it is NOT a yoga video, set "yoga_analysis" to null.
Video Title: {title}
Style: {style_desc}
"""
    actual_model = chosen_model
    try:
        client = _create_genai_client(resolved_key, timeout_ms=35000)
        video_part = types.Part.from_uri(file_uri=video_url, mime_type="video/mp4")
        response, actual_model = _generate_content_with_model_fallback(
            client=client,
            preferred_model=chosen_model,
            contents=[video_part, prompt],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.2,
            ),
        )
        parsed = _extract_json_block(response.text or "")
        if parsed.get("accessible") is False or not parsed.get("executive_summary"):
            lim_reason = str(parsed.get("limitation_reason") or "").strip()
            return None, (
                lim_reason
                or "Gemini could not access the YouTube video stream directly for this link."
            )
    except Exception as exc:
        safe_reason = _sanitize_error(exc, resolved_key)
        return None, f"Gemini multimodal YouTube URL call failed ({safe_reason})."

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
    resolved_spoken = str(parsed.get("detected_spoken_language") or detected_spoken).strip() or "Unknown"

    source_data = {
        "video_id": metadata.get("video_id", ""),
        "video_url": video_url,
        "content_category": content_category,
        "detected_spoken_language": resolved_spoken,
        "title": title,
        "author_name": metadata.get("author_name", ""),
        "publisher": metadata.get("author_name", ""),
        "published_at": "",
        "description": str(metadata.get("description") or ""),
        "thumbnail_url": metadata.get("thumbnail_url", ""),
        "transcript_language": f"{resolved_spoken} (Video & Audio via Gemini)",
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
        chosen_model=actual_model,
        style_desc=style_desc,
        output_language=target_lang,
        frames_used=True,
        frame_analysis_status=(
            "Method 2: Gemini multimodal video & audio analysis used (captions were disabled/unavailable). "
            "Visually observed movements and spoken instructions are separated."
        ),
    )
    return (source_data, summary_data), "Gemini multimodal video & audio analysis succeeded."


def translate_cached_gemini_summary(
    cached_item: dict[str, Any],
    source_data: dict[str, Any],
    target_lang: str,
) -> dict[str, Any]:
    """Reuse an already-generated real Gemini summary and translate it cleanly to target_lang."""
    target = normalize_output_language(target_lang)
    target_name = SUPPORTED_OUTPUT_LANGUAGES[target]
    cloned = copy.deepcopy(cached_item.get("summary") or {})
    src_hint = str(cloned.get("output_language") or "en")

    # Preserve existing segments in source_data while populating translated_segments for target_lang.
    segs = source_data.get("segments") or cached_item.get("transcript_segments") or []
    src_code = str(source_data.get("transcript_language_code") or "auto").split("-")[0].lower()
    if segs and target != cloned.get("output_language"):
        tr_segs, seg_ok, seg_note = translate_segments_batch(segs, target_lang=target, source_lang=src_code)
        if seg_ok:
            cloned["translated_segments"] = tr_segs
            cloned["translated_transcript_text"] = " ".join(s["text"] for s in tr_segs)
    translated = _translate_summary_dict(cloned, target_lang=target, source_lang_hint=src_hint)
    orig_model = str(cached_item.get("model_name") or translated.get("model_name") or "gemini")
    translated["mode_used"] = "gemini"
    translated["model_name"] = orig_model
    translated["mode_label"] = f"Gemini AI Mode ({orig_model} — Multilingual Translation)"
    translated["translation_note"] = (
        f"Translated to {target_name} from your saved {orig_model} analysis while Gemini servers had a temporary 503 spike."
    )
    return translated


def generate_summary(
    transcript_payload: dict[str, Any],
    mode: str = "auto",
    summary_style: str = "executive",
    output_language: str = "en",
) -> dict[str, Any]:
    """Dispatch summarization according to selected mode and output language (en, hi, te)."""
    chosen_mode = (mode or "auto").strip().lower()
    target_lang = normalize_output_language(output_language)
    has_key = bool(get_gemini_api_key())

    if chosen_mode == "gemini":
        return summarize_with_gemini(
            transcript_payload,
            summary_style=summary_style,
            output_language=target_lang,
        )
    if chosen_mode == "auto" and has_key:
        try:
            return summarize_with_gemini(
                transcript_payload,
                summary_style=summary_style,
                output_language=target_lang,
            )
        except SummarizerError as exc:
            if is_transient_gemini_outage(exc):
                fallback = summarize_demo_extractive(
                    transcript_payload,
                    summary_style=summary_style,
                    output_language=target_lang,
                )
                fallback["mode_label"] = "Free Local Engine (Auto-Fallback — Gemini Servers Temporarily Busy 503)"
                fallback["model_name"] = "Local Extractive NLP Engine (Gemini 503 Auto-Fallback)"
                base_note = str(fallback.get("translation_note") or "").strip()
                fallback["translation_note"] = (
                    f"{base_note} · Gemini returned 503 high demand, so real extracted text was summarized locally."
                    if base_note
                    else "Gemini returned 503 high demand, so real extracted text was summarized locally."
                )
                return fallback
            raise
    return summarize_demo_extractive(
        transcript_payload,
        summary_style=summary_style,
        output_language=target_lang,
    )
