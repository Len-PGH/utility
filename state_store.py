"""SQLite state store for Volt Electric Voice AI Agent.

Stores transient per-call state (balance lookups, bill selections) in SQLite
so global_data stays lightweight. Also stores call logs for dashboard.
"""

import json
import logging
import sqlite3
import time
from pathlib import Path

import config

logger = logging.getLogger(__name__)

DB_PATH = Path(config.STATE_DB_PATH)

_CREATE_TABLES = """
CREATE TABLE IF NOT EXISTS call_state (
    call_id    TEXT PRIMARY KEY,
    state_json TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS call_log (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    call_id       TEXT NOT NULL,
    customer_id   INTEGER,
    customer_name TEXT,
    phone         TEXT,
    call_type     TEXT,
    intent        TEXT,
    outcome       TEXT,
    summary       TEXT,
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

DEFAULT_STATE = {
    "intent": None,
    "customer_id": None,
    "verified": False,
    "pin_attempts": 0,
    "balance": None,
    "unpaid_bills": None,
    "payment_amount": None,
    "payment_bill_id": None,
}


def _connect():
    conn = sqlite3.connect(str(DB_PATH), timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(_CREATE_TABLES)
    return conn


def load_call_state(call_id):
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT state_json FROM call_state WHERE call_id = ?", (call_id,)
        ).fetchone()
        if row:
            state = json.loads(row[0])
            return {**DEFAULT_STATE, **state}
        return dict(DEFAULT_STATE)
    finally:
        conn.close()


def save_call_state(call_id, state):
    now = time.time()
    blob = json.dumps(state, default=str)
    conn = _connect()
    try:
        conn.execute(
            """INSERT OR REPLACE INTO call_state (call_id, state_json, created_at, updated_at)
               VALUES (?, ?, ?, ?)""",
            (call_id, blob, now, now),
        )
        conn.commit()
    finally:
        conn.close()


def delete_call_state(call_id):
    conn = _connect()
    try:
        conn.execute("DELETE FROM call_state WHERE call_id = ?", (call_id,))
        conn.commit()
    finally:
        conn.close()


def cleanup_stale_states(max_age_hours=24):
    cutoff = time.time() - (max_age_hours * 3600)
    conn = _connect()
    try:
        cursor = conn.execute(
            "DELETE FROM call_state WHERE updated_at < ?", (cutoff,)
        )
        conn.commit()
        if cursor.rowcount:
            logger.info(f"Cleaned up {cursor.rowcount} stale call states")
    finally:
        conn.close()


def build_ai_summary(state):
    """Extract lightweight dict for global_data — only what the AI needs."""
    summary = {}
    if state.get("intent"):
        summary["intent"] = state["intent"]
    if state.get("customer_id"):
        summary["customer_id"] = state["customer_id"]
    if state.get("balance") is not None:
        summary["balance"] = state["balance"]
    summary["verified"] = state.get("verified", False)
    return summary


def save_call_log(call_id, customer_id=None, customer_name=None, phone=None,
                  call_type="inbound", intent=None, outcome=None, summary=None):
    conn = _connect()
    try:
        conn.execute(
            """INSERT INTO call_log
               (call_id, customer_id, customer_name, phone, call_type,
                intent, outcome, summary)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (call_id, customer_id, customer_name, phone, call_type,
             intent, outcome, summary),
        )
        conn.commit()
    finally:
        conn.close()


def get_all_call_logs():
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT * FROM call_log ORDER BY created_at DESC LIMIT 100"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()
