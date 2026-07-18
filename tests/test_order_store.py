import json
import sqlite3

import pytest

from tools import order_store


def test_approval_is_persisted_before_execution(tmp_path, monkeypatch):
    monkeypatch.setattr(order_store, "DB_PATH", str(tmp_path / "orders.db"))
    audit_id = order_store.log_order(
        "open BTC",
        {"symbol": "BTC", "_secret": "not-written-by-caller"},
        True,
        "passed",
        "approved",
        status="executing",
    )
    row = order_store.recent_orders(1)[0]
    assert row["id"] == audit_id
    assert row["status"] == "executing"
    assert row["human_decision"] == "approved"

    order_store.update_order(
        audit_id,
        status="executed",
        execution_result={"id": "binance-1"},
    )
    updated = order_store.recent_orders(1)[0]
    assert updated["status"] == "executed"
    assert json.loads(updated["execution_result"])["id"] == "binance-1"


def test_old_audit_schema_is_migrated(tmp_path, monkeypatch):
    db_path = tmp_path / "old-orders.db"
    conn = sqlite3.connect(db_path)
    conn.execute(
        """CREATE TABLE order_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT, user_query TEXT, order_intent TEXT, guardrail_pass INTEGER,
            guardrail_reason TEXT, human_decision TEXT, execution_result TEXT
        )"""
    )
    conn.execute(
        """INSERT INTO order_log
           (ts, user_query, order_intent, guardrail_pass, guardrail_reason)
           VALUES ('2026-01-01', 'q', '{}', 1, 'passed')"""
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(order_store, "DB_PATH", str(db_path))
    order_store.init_db()
    row = order_store.recent_orders(1)[0]
    assert row["status"] == "recorded"
    assert row["updated_at"] == "2026-01-01"
