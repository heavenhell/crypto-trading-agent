"""SQLite audit trail for every order state transition."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone

DB_PATH = os.path.join(os.path.dirname(__file__), "orders.db")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    conn = _connect()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS order_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT,
            updated_at TEXT,
            status TEXT,
            user_query TEXT,
            order_intent TEXT,
            guardrail_pass INTEGER,
            guardrail_reason TEXT,
            human_decision TEXT,
            execution_result TEXT
        )
    """)
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(order_log)")}
    if "updated_at" not in columns:
        conn.execute("ALTER TABLE order_log ADD COLUMN updated_at TEXT")
    if "status" not in columns:
        conn.execute("ALTER TABLE order_log ADD COLUMN status TEXT")
    conn.execute(
        """UPDATE order_log
           SET updated_at=COALESCE(updated_at, ts),
               status=COALESCE(
                   status,
                   CASE
                       WHEN human_decision='rejected' OR guardrail_pass=0 THEN 'rejected'
                       WHEN execution_result IS NOT NULL THEN 'executed'
                       ELSE 'recorded'
                   END
               )"""
    )
    conn.commit()
    conn.close()


def log_order(
    user_query,
    order_intent,
    guardrail_pass,
    guardrail_reason,
    human_decision=None,
    execution_result=None,
    *,
    status: str | None = None,
) -> int:
    """Insert an immutable starting audit row and return its id."""
    init_db()
    now = _now()
    resolved_status = status or (
        "rejected" if human_decision == "rejected" or not guardrail_pass
        else "executed" if execution_result is not None
        else "recorded"
    )
    conn = _connect()
    cursor = conn.execute(
        """INSERT INTO order_log (
            ts, updated_at, status, user_query, order_intent, guardrail_pass,
            guardrail_reason, human_decision, execution_result
        ) VALUES (?,?,?,?,?,?,?,?,?)""",
        (
            now,
            now,
            resolved_status,
            user_query,
            json.dumps(order_intent, ensure_ascii=False),
            1 if guardrail_pass else 0,
            guardrail_reason,
            human_decision,
            json.dumps(execution_result, ensure_ascii=False)
            if execution_result is not None
            else None,
        ),
    )
    conn.commit()
    row_id = int(cursor.lastrowid)
    conn.close()
    return row_id


def update_order(
    audit_id: int,
    *,
    status: str,
    human_decision: str | None = None,
    execution_result=None,
) -> None:
    """Update the same row after approval/execution; missing ids fail loudly."""
    init_db()
    conn = _connect()
    cursor = conn.execute(
        """UPDATE order_log
           SET updated_at=?, status=?,
               human_decision=COALESCE(?, human_decision),
               execution_result=COALESCE(?, execution_result)
           WHERE id=?""",
        (
            _now(),
            status,
            human_decision,
            json.dumps(execution_result, ensure_ascii=False)
            if execution_result is not None
            else None,
            int(audit_id),
        ),
    )
    if cursor.rowcount != 1:
        conn.rollback()
        conn.close()
        raise LookupError(f"找不到审计记录 {audit_id}")
    conn.commit()
    conn.close()


def recent_orders(limit=10):
    init_db()
    conn = _connect()
    rows = conn.execute(
        "SELECT * FROM order_log ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]
