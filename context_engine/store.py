"""SQLite persistence and FTS5 retrieval for context items."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import threading
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = ROOT / "data" / "context.db"


class ContextStore:
    def __init__(self, db_path: str | os.PathLike[str] | None = None):
        self.db_path = Path(db_path or os.getenv("CONTEXT_DB_PATH", str(DEFAULT_DB_PATH)))
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._init_schema()

    def close(self) -> None:
        """Close the SQLite connection and release WAL/SHM file handles."""
        with self._lock:
            self._conn.close()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS context_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    role TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    content TEXT NOT NULL,
                    raw_content TEXT NOT NULL,
                    language TEXT NOT NULL,
                    source TEXT NOT NULL,
                    source_url TEXT,
                    source_timestamp TEXT,
                    importance REAL NOT NULL,
                    quality REAL NOT NULL,
                    pinned INTEGER NOT NULL DEFAULT 0,
                    special_event TEXT,
                    quality_flags TEXT NOT NULL DEFAULT '[]',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    content_hash TEXT NOT NULL,
                    UNIQUE(session_id, content_hash)
                );
                CREATE INDEX IF NOT EXISTS idx_context_session_created
                    ON context_items(session_id, id DESC);
                CREATE INDEX IF NOT EXISTS idx_context_special
                    ON context_items(session_id, pinned, special_event);

                CREATE VIRTUAL TABLE IF NOT EXISTS context_fts USING fts5(
                    content, raw_content, content='context_items', content_rowid='id',
                    tokenize='unicode61'
                );
                CREATE TRIGGER IF NOT EXISTS context_ai AFTER INSERT ON context_items BEGIN
                    INSERT INTO context_fts(rowid, content, raw_content)
                    VALUES (new.id, new.content, new.raw_content);
                END;
                CREATE TRIGGER IF NOT EXISTS context_ad AFTER DELETE ON context_items BEGIN
                    INSERT INTO context_fts(context_fts, rowid, content, raw_content)
                    VALUES ('delete', old.id, old.content, old.raw_content);
                END;
                CREATE TRIGGER IF NOT EXISTS context_au AFTER UPDATE ON context_items BEGIN
                    INSERT INTO context_fts(context_fts, rowid, content, raw_content)
                    VALUES ('delete', old.id, old.content, old.raw_content);
                    INSERT INTO context_fts(rowid, content, raw_content)
                    VALUES (new.id, new.content, new.raw_content);
                END;

                CREATE TABLE IF NOT EXISTS context_summaries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    from_item_id INTEGER NOT NULL,
                    to_item_id INTEGER NOT NULL,
                    language TEXT NOT NULL,
                    content TEXT NOT NULL,
                    preserved_event_ids TEXT NOT NULL DEFAULT '[]',
                    token_estimate INTEGER NOT NULL,
                    UNIQUE(session_id, from_item_id, to_item_id)
                );
                CREATE INDEX IF NOT EXISTS idx_summary_session
                    ON context_summaries(session_id, id DESC);
                """
            )
            self._conn.commit()

    @staticmethod
    def _hash(session_id: str, role: str, kind: str, raw_content: str) -> str:
        value = "\x1f".join((session_id, role, kind, raw_content.strip()))
        return hashlib.sha256(value.encode("utf-8")).hexdigest()

    def add_item(self, item: dict[str, Any]) -> int:
        content_hash = self._hash(item["session_id"], item["role"], item["kind"], item["raw_content"])
        values = (
            item["session_id"], item["created_at"], item["role"], item["kind"], item["content"],
            item["raw_content"], item["language"], item["source"], item.get("source_url"),
            item.get("source_timestamp"), item["importance"], item["quality"],
            1 if item.get("pinned") else 0, item.get("special_event"),
            json.dumps(item.get("quality_flags", []), ensure_ascii=False),
            json.dumps(item.get("metadata", {}), ensure_ascii=False), content_hash,
        )
        with self._lock:
            cursor = self._conn.execute(
                """INSERT OR IGNORE INTO context_items (
                    session_id, created_at, role, kind, content, raw_content, language,
                    source, source_url, source_timestamp, importance, quality, pinned,
                    special_event, quality_flags, metadata_json, content_hash
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                values,
            )
            self._conn.commit()
            if cursor.lastrowid:
                return int(cursor.lastrowid)
            row = self._conn.execute(
                "SELECT id FROM context_items WHERE session_id=? AND content_hash=?",
                (item["session_id"], content_hash),
            ).fetchone()
            return int(row["id"])

    @staticmethod
    def _deserialize(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["pinned"] = bool(item["pinned"])
        item["quality_flags"] = json.loads(item.pop("quality_flags", "[]"))
        item["metadata"] = json.loads(item.pop("metadata_json", "{}"))
        return item

    def recent(self, session_id: str, limit: int = 16, min_quality: float = 0.0) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """SELECT * FROM context_items
                   WHERE session_id=? AND quality>=?
                   ORDER BY id DESC LIMIT ?""",
                (session_id, min_quality, limit),
            ).fetchall()
        return [self._deserialize(row) for row in reversed(rows)]

    def special(self, session_id: str, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """SELECT * FROM context_items
                   WHERE session_id=? AND (pinned=1 OR special_event IS NOT NULL)
                   ORDER BY importance DESC, id DESC LIMIT ?""",
                (session_id, limit),
            ).fetchall()
        return [self._deserialize(row) for row in rows]

    @staticmethod
    def _fts_query(query: str) -> str:
        tokens = re.findall(r"[\w\u3400-\u9fff]{2,}", query.lower(), flags=re.UNICODE)[:12]
        return " OR ".join(f'"{token.replace(chr(34), "")}"' for token in tokens)

    def search(self, session_id: str, query: str, limit: int = 10, min_quality: float = 0.35) -> list[dict[str, Any]]:
        fts_query = self._fts_query(query)
        if not fts_query:
            return []
        with self._lock:
            try:
                rows = self._conn.execute(
                    """SELECT c.*, bm25(context_fts) AS rank
                       FROM context_fts JOIN context_items c ON c.id=context_fts.rowid
                       WHERE context_fts MATCH ? AND c.session_id=? AND c.quality>=?
                       ORDER BY rank, c.importance DESC LIMIT ?""",
                    (fts_query, session_id, min_quality, limit),
                ).fetchall()
            except sqlite3.OperationalError:
                like = f"%{query[:80]}%"
                rows = self._conn.execute(
                    """SELECT *, 0 AS rank FROM context_items
                       WHERE session_id=? AND quality>=? AND (content LIKE ? OR raw_content LIKE ?)
                       ORDER BY importance DESC, id DESC LIMIT ?""",
                    (session_id, min_quality, like, like, limit),
                ).fetchall()
        return [self._deserialize(row) for row in rows]

    def unsummarized(self, session_id: str, keep_recent: int = 16) -> list[dict[str, Any]]:
        with self._lock:
            last = self._conn.execute(
                "SELECT COALESCE(MAX(to_item_id), 0) AS last_id FROM context_summaries WHERE session_id=?",
                (session_id,),
            ).fetchone()["last_id"]
            cutoff_row = self._conn.execute(
                "SELECT id FROM context_items WHERE session_id=? ORDER BY id DESC LIMIT 1 OFFSET ?",
                (session_id, keep_recent),
            ).fetchone()
            if not cutoff_row:
                return []
            rows = self._conn.execute(
                """SELECT * FROM context_items
                   WHERE session_id=? AND id>? AND id<=? ORDER BY id""",
                (session_id, last, cutoff_row["id"]),
            ).fetchall()
        return [self._deserialize(row) for row in rows]

    def add_summary(self, summary: dict[str, Any]) -> None:
        with self._lock:
            self._conn.execute(
                """INSERT OR IGNORE INTO context_summaries (
                    session_id, created_at, from_item_id, to_item_id, language, content,
                    preserved_event_ids, token_estimate
                ) VALUES (?,?,?,?,?,?,?,?)""",
                (
                    summary["session_id"], summary["created_at"], summary["from_item_id"],
                    summary["to_item_id"], summary["language"], summary["content"],
                    json.dumps(summary["preserved_event_ids"]), summary["token_estimate"],
                ),
            )
            self._conn.commit()

    def latest_summary(self, session_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM context_summaries WHERE session_id=? ORDER BY id DESC LIMIT 1",
                (session_id,),
            ).fetchone()
        if not row:
            return None
        result = dict(row)
        result["preserved_event_ids"] = json.loads(result["preserved_event_ids"])
        return result

    def stats(self, session_id: str) -> dict[str, Any]:
        with self._lock:
            row = self._conn.execute(
                """SELECT COUNT(*) AS items, SUM(pinned) AS pinned,
                          AVG(quality) AS avg_quality, SUM(LENGTH(raw_content)) AS raw_chars
                   FROM context_items WHERE session_id=?""",
                (session_id,),
            ).fetchone()
            summaries = self._conn.execute(
                "SELECT COUNT(*) AS count FROM context_summaries WHERE session_id=?",
                (session_id,),
            ).fetchone()["count"]
        return {
            "items": row["items"] or 0,
            "pinned": row["pinned"] or 0,
            "avg_quality": round(row["avg_quality"] or 0.0, 3),
            "raw_chars": row["raw_chars"] or 0,
            "summaries": summaries,
        }
