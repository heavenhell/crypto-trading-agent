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

from .quality import utc_now

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = ROOT / "data" / "context.db"
CONTEXT_POLICY_VERSION = "2"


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
                    trust_state TEXT NOT NULL DEFAULT 'trusted',
                    quarantined INTEGER NOT NULL DEFAULT 0,
                    expires_at TEXT,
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
                CREATE TABLE IF NOT EXISTS context_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )
            columns = {
                row["name"]
                for row in self._conn.execute("PRAGMA table_info(context_items)")
            }
            if "trust_state" not in columns:
                self._conn.execute(
                    "ALTER TABLE context_items ADD COLUMN trust_state TEXT NOT NULL DEFAULT 'trusted'"
                )
            if "quarantined" not in columns:
                self._conn.execute(
                    "ALTER TABLE context_items ADD COLUMN quarantined INTEGER NOT NULL DEFAULT 0"
                )
            if "expires_at" not in columns:
                self._conn.execute(
                    "ALTER TABLE context_items ADD COLUMN expires_at TEXT"
                )
            self._conn.execute(
                """CREATE INDEX IF NOT EXISTS idx_context_trust
                   ON context_items(session_id, trust_state, quarantined, expires_at)"""
            )

            policy_row = self._conn.execute(
                "SELECT value FROM context_meta WHERE key='context_policy_version'"
            ).fetchone()
            if not policy_row or policy_row["value"] != CONTEXT_POLICY_VERSION:
                # Old tool/assistant content may have been derived from untrusted web text.
                # Preserve raw rows for audit, but remove them from durable recall.
                # Rebuild first because legacy databases may contain rows created
                # before FTS triggers existed; otherwise the UPDATE trigger's
                # delete command can report a malformed FTS index.
                self._conn.execute(
                    "INSERT INTO context_fts(context_fts) VALUES('rebuild')"
                )
                self._conn.execute(
                    """UPDATE context_items
                       SET trust_state='untrusted_external', pinned=0,
                           expires_at=COALESCE(expires_at, created_at)
                       WHERE role IN ('tool', 'assistant')"""
                )
                self._conn.execute(
                    """UPDATE context_items
                       SET trust_state='quarantined', quarantined=1, pinned=0
                       WHERE quality_flags LIKE '%possible_prompt_injection%'"""
                )
                self._conn.execute("DELETE FROM context_summaries")
                self._conn.execute(
                    """INSERT INTO context_meta(key, value)
                       VALUES('context_policy_version', ?)
                       ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
                    (CONTEXT_POLICY_VERSION,),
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
            item.get("trust_state", "trusted"),
            1 if item.get("quarantined") else 0,
            item.get("expires_at"),
            json.dumps(item.get("quality_flags", []), ensure_ascii=False),
            json.dumps(item.get("metadata", {}), ensure_ascii=False), content_hash,
        )
        with self._lock:
            cursor = self._conn.execute(
                """INSERT OR IGNORE INTO context_items (
                    session_id, created_at, role, kind, content, raw_content, language,
                    source, source_url, source_timestamp, importance, quality, pinned,
                    special_event, trust_state, quarantined, expires_at, quality_flags,
                    metadata_json, content_hash
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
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
        item["quarantined"] = bool(item["quarantined"])
        item["quality_flags"] = json.loads(item.pop("quality_flags", "[]"))
        item["metadata"] = json.loads(item.pop("metadata_json", "{}"))
        return item

    def recent(self, session_id: str, limit: int = 16, min_quality: float = 0.0) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """SELECT * FROM context_items
                   WHERE session_id=? AND quality>=?
                     AND trust_state IN ('trusted', 'promoted')
                     AND quarantined=0
                     AND (expires_at IS NULL OR expires_at>?)
                   ORDER BY id DESC LIMIT ?""",
                (session_id, min_quality, utc_now(), limit),
            ).fetchall()
        return [self._deserialize(row) for row in reversed(rows)]

    def special(self, session_id: str, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """SELECT * FROM context_items
                   WHERE session_id=? AND (pinned=1 OR special_event IS NOT NULL)
                     AND trust_state IN ('trusted', 'promoted')
                     AND quarantined=0
                     AND (expires_at IS NULL OR expires_at>?)
                   ORDER BY importance DESC, id DESC LIMIT ?""",
                (session_id, utc_now(), limit),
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
                         AND c.trust_state IN ('trusted', 'promoted')
                         AND c.quarantined=0
                         AND (c.expires_at IS NULL OR c.expires_at>?)
                       ORDER BY rank, c.importance DESC LIMIT ?""",
                    (fts_query, session_id, min_quality, utc_now(), limit),
                ).fetchall()
            except sqlite3.OperationalError:
                like = f"%{query[:80]}%"
                rows = self._conn.execute(
                    """SELECT *, 0 AS rank FROM context_items
                       WHERE session_id=? AND quality>=?
                         AND trust_state IN ('trusted', 'promoted')
                         AND quarantined=0
                         AND (expires_at IS NULL OR expires_at>?)
                         AND (content LIKE ? OR raw_content LIKE ?)
                       ORDER BY importance DESC, id DESC LIMIT ?""",
                    (session_id, min_quality, utc_now(), like, like, limit),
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
                   WHERE session_id=? AND id>? AND id<=?
                     AND trust_state IN ('trusted', 'promoted')
                     AND quarantined=0
                     AND (expires_at IS NULL OR expires_at>?)
                   ORDER BY id""",
                (session_id, last, cutoff_row["id"], utc_now()),
            ).fetchall()
        return [self._deserialize(row) for row in rows]

    def get_item(self, session_id: str, item_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM context_items WHERE session_id=? AND id=?",
                (session_id, int(item_id)),
            ).fetchone()
        return self._deserialize(row) if row else None

    def promote(self, session_id: str, item_id: int) -> bool:
        """Promote a non-quarantined item after explicit user confirmation."""
        with self._lock:
            cursor = self._conn.execute(
                """UPDATE context_items
                   SET trust_state='promoted', expires_at=NULL
                   WHERE session_id=? AND id=? AND quarantined=0""",
                (session_id, int(item_id)),
            )
            self._conn.commit()
        return cursor.rowcount == 1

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
            trust_rows = self._conn.execute(
                """SELECT trust_state, COUNT(*) AS count
                   FROM context_items WHERE session_id=? GROUP BY trust_state""",
                (session_id,),
            ).fetchall()
        return {
            "items": row["items"] or 0,
            "pinned": row["pinned"] or 0,
            "avg_quality": round(row["avg_quality"] or 0.0, 3),
            "raw_chars": row["raw_chars"] or 0,
            "summaries": summaries,
            "trust_states": {row["trust_state"]: row["count"] for row in trust_rows},
        }
