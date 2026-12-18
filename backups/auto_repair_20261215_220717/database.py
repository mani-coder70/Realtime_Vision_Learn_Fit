"""SQLite persistence layer for YouTube summary history."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from config import DB_PATH


@contextmanager
def _connect(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    target = db_path or DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def init_db(db_path: Path | None = None) -> None:
    """Initialize SQLite tables and safely migrate older schemas if needed."""
    with _connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS summaries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                video_id TEXT NOT NULL,
                video_url TEXT NOT NULL,
                content_category TEXT NOT NULL DEFAULT 'youtube_video',
                output_language TEXT NOT NULL DEFAULT 'en',
                analysis_method TEXT NOT NULL DEFAULT '',
                detected_spoken_language TEXT NOT NULL DEFAULT '',
                title TEXT NOT NULL,
                author_name TEXT NOT NULL DEFAULT '',
                publisher TEXT NOT NULL DEFAULT '',
                published_at TEXT NOT NULL DEFAULT '',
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
        # Safe non-destructive migration for databases created before multi-source/trilingual support.
        existing_cols = {
            row["name"] for row in conn.execute("PRAGMA table_info(summaries)").fetchall()
        }
        migrations = {
            "content_category": "TEXT NOT NULL DEFAULT 'youtube_video'",
            "output_language": "TEXT NOT NULL DEFAULT 'en'",
            "analysis_method": "TEXT NOT NULL DEFAULT ''",
            "detected_spoken_language": "TEXT NOT NULL DEFAULT ''",
            "publisher": "TEXT NOT NULL DEFAULT ''",
            "published_at": "TEXT NOT NULL DEFAULT ''",
        }
        for col_name, col_def in migrations.items():
            if col_name not in existing_cols:
                conn.execute(f"ALTER TABLE summaries ADD COLUMN {col_name} {col_def}")

        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_summaries_created_at ON summaries (created_at DESC)"
        )
        conn.commit()


def save_summary(record: dict[str, Any], db_path: Path | None = None) -> dict[str, Any]:
    """Insert a completed summary into SQLite and return the saved record."""
    created_at = datetime.now(timezone.utc).isoformat()
    with _connect(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO summaries (
                video_id, video_url, content_category, output_language, analysis_method,
                detected_spoken_language, title, author_name, publisher, published_at, thumbnail_url,
                transcript_language, transcript_type, source_kind, summary_style,
                mode_used, model_name, word_count, duration_seconds,
                summary_json, transcript_text, transcript_segments_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record["video_id"],
                record["video_url"],
                record.get("content_category", "youtube_video"),
                record.get("output_language", "en"),
                record.get("analysis_method", ""),
                record.get("detected_spoken_language", ""),
                record["title"],
                record.get("author_name", ""),
                record.get("publisher", ""),
                record.get("published_at", ""),
                record.get("thumbnail_url", ""),
                record.get("transcript_language", ""),
                record.get("transcript_type", ""),
                record.get("source_kind", "youtube_live"),
                record.get("summary_style", "executive"),
                record.get("mode_used", "demo_extractive"),
                record.get("model_name", ""),
                int(record.get("word_count", 0)),
                int(record.get("duration_seconds", 0)),
                json.dumps(record["summary"], ensure_ascii=False),
                record["transcript_text"],
                json.dumps(record.get("transcript_segments", []), ensure_ascii=False),
                created_at,
            ),
        )
        conn.commit()
        new_id = cursor.lastrowid
    saved = get_summary(int(new_id), db_path=db_path)
    assert saved is not None
    return saved


def _row_to_dict(row: sqlite3.Row, include_full: bool = True) -> dict[str, Any]:
    summary_data = json.loads(row["summary_json"])
    keys = row.keys()
    item: dict[str, Any] = {
        "id": row["id"],
        "video_id": row["video_id"],
        "video_url": row["video_url"],
        "content_category": row["content_category"] if "content_category" in keys else "youtube_video",
        "output_language": row["output_language"] if "output_language" in keys else "en",
        "analysis_method": row["analysis_method"] if "analysis_method" in keys else "",
        "detected_spoken_language": row["detected_spoken_language"] if "detected_spoken_language" in keys else "",
        "title": row["title"],
        "author_name": row["author_name"],
        "publisher": row["publisher"] if "publisher" in keys else "",
        "published_at": row["published_at"] if "published_at" in keys else "",
        "thumbnail_url": row["thumbnail_url"],
        "transcript_language": row["transcript_language"],
        "transcript_type": row["transcript_type"],
        "source_kind": row["source_kind"],
        "summary_style": row["summary_style"],
        "mode_used": row["mode_used"],
        "model_name": row["model_name"],
        "word_count": row["word_count"],
        "duration_seconds": row["duration_seconds"],
        "executive_preview": summary_data.get("executive_summary", "")[:180],
        "created_at": row["created_at"],
    }
    if include_full:
        item["summary"] = summary_data
        item["transcript_text"] = row["transcript_text"]
        item["transcript_segments"] = json.loads(row["transcript_segments_json"])
    return item


def list_summaries(
    search: str = "", limit: int = 50, db_path: Path | None = None
) -> list[dict[str, Any]]:
    """Return recent summary metadata items, optionally filtered by search text."""
    with _connect(db_path) as conn:
        if search.strip():
            like = f"%{search.strip()}%"
            rows = conn.execute(
                """
                SELECT * FROM summaries
                WHERE title LIKE ? OR author_name LIKE ? OR publisher LIKE ? OR video_id LIKE ? OR summary_json LIKE ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (like, like, like, like, like, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM summaries ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
    return [_row_to_dict(r, include_full=False) for r in rows]


def get_summary(summary_id: int, db_path: Path | None = None) -> dict[str, Any] | None:
    """Return a single full summary record by ID."""
    with _connect(db_path) as conn:
        row = conn.execute("SELECT * FROM summaries WHERE id = ?", (summary_id,)).fetchone()
    if row is None:
        return None
    return _row_to_dict(row, include_full=True)


def find_latest_gemini_summary(
    video_url: str,
    summary_style: str = "executive",
    db_path: Path | None = None,
) -> dict[str, Any] | None:
    """Find the most recent real Gemini summary stored for the same URL and summary style."""
    clean_url = (video_url or "").strip()
    if not clean_url:
        return None
    with _connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT * FROM summaries
            WHERE video_url = ? AND summary_style = ? AND mode_used = 'gemini'
            ORDER BY id DESC
            LIMIT 1
            """,
            (clean_url, summary_style),
        ).fetchone()
    if row is None:
        return None
    return _row_to_dict(row, include_full=True)


def delete_summary(summary_id: int, db_path: Path | None = None) -> bool:
    """Delete a single summary record. Returns True if a row was deleted."""
    with _connect(db_path) as conn:
        cursor = conn.execute("DELETE FROM summaries WHERE id = ?", (summary_id,))
        conn.commit()
        return cursor.rowcount > 0


def clear_summaries(db_path: Path | None = None) -> int:
    """Delete all saved summaries and return the count removed."""
    with _connect(db_path) as conn:
        cursor = conn.execute("DELETE FROM summaries")
        conn.commit()
        return cursor.rowcount


def get_stats(db_path: Path | None = None) -> dict[str, int]:
    """Return summary counts by mode and category for the dashboard."""
    with _connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN mode_used = 'gemini' THEN 1 ELSE 0 END) AS gemini_count,
                SUM(CASE WHEN mode_used != 'gemini' THEN 1 ELSE 0 END) AS demo_count,
                SUM(CASE WHEN content_category = 'yoga_video' THEN 1 ELSE 0 END) AS yoga_count,
                SUM(CASE WHEN content_category = 'news_article' THEN 1 ELSE 0 END) AS news_count
            FROM summaries
            """
        ).fetchone()
    return {
        "total": int(row["total"] or 0),
        "gemini_count": int(row["gemini_count"] or 0),
        "demo_count": int(row["demo_count"] or 0),
        "yoga_count": int(row["yoga_count"] or 0),
        "news_count": int(row["news_count"] or 0),
    }
