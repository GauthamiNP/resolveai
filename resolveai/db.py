"""SQLite store for the mock commerce backend, cases, refunds and the audit log."""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from .config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (
    customer_id TEXT PRIMARY KEY, name TEXT, email TEXT, tier TEXT,
    created_at TEXT, chargebacks INTEGER DEFAULT 0, address_mismatch INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY, customer_id TEXT, created_at TEXT, delivered_at TEXT,
    status TEXT, carrier_status TEXT, total REAL, shipping_fee REAL, items TEXT
);
CREATE TABLE IF NOT EXISTS refunds (
    refund_id TEXT PRIMARY KEY, order_id TEXT, customer_id TEXT, amount REAL,
    reason TEXT, created_at TEXT, approved_by TEXT, case_id TEXT, idempotency_key TEXT UNIQUE
);
CREATE TABLE IF NOT EXISTS cases (
    case_id TEXT PRIMARY KEY, customer_id TEXT, message TEXT, status TEXT,
    route TEXT, action TEXT, amount REAL, escalation_reasons TEXT, summary TEXT,
    steps INTEGER DEFAULT 0, tool_calls INTEGER DEFAULT 0, tool_failures INTEGER DEFAULT 0,
    input_tokens INTEGER DEFAULT 0, output_tokens INTEGER DEFAULT 0, cost_usd REAL DEFAULT 0,
    latency_ms INTEGER DEFAULT 0, created_at TEXT, updated_at TEXT, state_json TEXT
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT, ts TEXT, type TEXT,
    node TEXT, payload TEXT
);
CREATE INDEX IF NOT EXISTS idx_events_case ON events(case_id);
"""

_lock = threading.RLock()


def connect(path: Path | None = None) -> sqlite3.Connection:
    path = Path(path or settings.db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


_conn: sqlite3.Connection | None = None

# In the public demo each visitor has their own store: a folder holding its own databases (see demo.py).
_sandbox: ContextVar[Path | None] = ContextVar("resolveai_sandbox", default=None)
_sandbox_conns: dict[Path, sqlite3.Connection] = {}


def sandbox() -> Path | None:
    return _sandbox.get()


@contextmanager
def use_sandbox(path: Path | None):
    token = _sandbox.set(path)
    try:
        yield
    finally:
        _sandbox.reset(token)


def close_sandbox(path: Path) -> None:
    with _lock:
        conn = _sandbox_conns.pop(path, None)
        if conn:
            conn.close()


def get_conn() -> sqlite3.Connection:
    global _conn
    box = sandbox()
    if box is not None:
        if box not in _sandbox_conns:
            _sandbox_conns[box] = connect(box / "resolveai.db")
        return _sandbox_conns[box]
    if _conn is None:
        _conn = connect()
    return _conn


def reset_conn() -> None:
    global _conn
    if _conn is not None:
        _conn.close()
    _conn = None


@contextmanager
def tx():
    with _lock:
        conn = get_conn()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise


def rows(sql: str, params: tuple = ()) -> list[dict]:
    with _lock:
        return [dict(r) for r in get_conn().execute(sql, params).fetchall()]


def row(sql: str, params: tuple = ()) -> dict | None:
    r = rows(sql, params)
    return r[0] if r else None


def dumps(obj) -> str:
    return json.dumps(obj, default=str)
