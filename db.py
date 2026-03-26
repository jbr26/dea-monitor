"""
Database — SQLite persistence for deduplication and audit trail.

Tables:
  seen_documents  — hash of every alerted document (dedup)
  poll_log        — timestamped record of every poll attempt
  cached_pages    — last-seen HTML for diff-based scraping
"""

import sqlite3
import hashlib
import json
from datetime import datetime
from contextlib import contextmanager

import config


def _get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


@contextmanager
def get_db():
    conn = _get_connection()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    """Create tables if they don't exist."""
    with get_db() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS seen_documents (
                doc_hash    TEXT PRIMARY KEY,
                source      TEXT NOT NULL,
                title       TEXT,
                url         TEXT,
                raw_json    TEXT,
                first_seen  TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS poll_log (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                source      TEXT NOT NULL,
                timestamp   TEXT NOT NULL,
                status      TEXT NOT NULL,
                matches     INTEGER DEFAULT 0,
                details     TEXT
            );

            CREATE TABLE IF NOT EXISTS cached_pages (
                url         TEXT PRIMARY KEY,
                content     TEXT,
                last_hash   TEXT,
                updated_at  TEXT
            );
        """)


def doc_hash(source: str, identifier: str) -> str:
    """Deterministic hash for a document to prevent duplicate alerts."""
    raw = f"{source}::{identifier}"
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def is_seen(hash_val: str) -> bool:
    with get_db() as conn:
        row = conn.execute(
            "SELECT 1 FROM seen_documents WHERE doc_hash = ?", (hash_val,)
        ).fetchone()
        return row is not None


def mark_seen(hash_val: str, source: str, title: str, url: str, raw: dict = None):
    with get_db() as conn:
        conn.execute(
            """INSERT OR IGNORE INTO seen_documents
               (doc_hash, source, title, url, raw_json, first_seen)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (hash_val, source, title, url,
             json.dumps(raw) if raw else None,
             datetime.utcnow().isoformat()),
        )


def log_poll(source: str, status: str, matches: int = 0, details: str = None):
    with get_db() as conn:
        conn.execute(
            """INSERT INTO poll_log (source, timestamp, status, matches, details)
               VALUES (?, ?, ?, ?, ?)""",
            (source, datetime.utcnow().isoformat(), status, matches, details),
        )


def get_cached_page(url: str) -> tuple:
    """Return (content, last_hash) or (None, None)."""
    with get_db() as conn:
        row = conn.execute(
            "SELECT content, last_hash FROM cached_pages WHERE url = ?", (url,)
        ).fetchone()
        if row:
            return row["content"], row["last_hash"]
        return None, None


def set_cached_page(url: str, content: str, content_hash: str):
    with get_db() as conn:
        conn.execute(
            """INSERT INTO cached_pages (url, content, last_hash, updated_at)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(url) DO UPDATE SET
                   content = excluded.content,
                   last_hash = excluded.last_hash,
                   updated_at = excluded.updated_at""",
            (url, content, content_hash, datetime.utcnow().isoformat()),
        )


def get_recent_polls(limit: int = 50) -> list:
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM poll_log ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]


def get_all_alerts() -> list:
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM seen_documents ORDER BY first_seen DESC"
        ).fetchall()
        return [dict(r) for r in rows]
