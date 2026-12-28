"""Entry points: start a case, resume an escalated case, list cases."""
from __future__ import annotations

import json
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from . import db
from .audit import log_event
from .config import settings
from .graph import build_graph
from .llm import get_reasoner

# Keyed by checkpoint file, because each demo sandbox has its own.
_graphs: dict[tuple[Path, str], object] = {}
_savers: dict[Path, SqliteSaver] = {}


def _checkpoint_path() -> Path:
    box = db.sandbox()
    return box / "checkpoints.db" if box is not None else settings.checkpoint_path


def _checkpointer() -> SqliteSaver:
    path = _checkpoint_path()
    if path not in _savers:
        path.parent.mkdir(parents=True, exist_ok=True)
        _savers[path] = SqliteSaver(sqlite3.connect(path, check_same_thread=False))
    return _savers[path]


def close_store(box: Path) -> None:
    """Close everything held open for a demo sandbox."""
    db.close_sandbox(box)
    path = box / "checkpoints.db"
    for key in [k for k in _graphs if k[0] == path]:
        _graphs.pop(key, None)
    saver = _savers.pop(path, None)
    if saver:
        saver.conn.close()


def graph_for(backend: str | None = None):
    reasoner = get_reasoner(backend)
    key = (_checkpoint_path(), reasoner.name)
    if key not in _graphs:
        _graphs[key] = build_graph(reasoner, _checkpointer())
    return _graphs[key], reasoner.name


def _cfg(case_id: str) -> dict:
    return {"configurable": {"thread_id": case_id}, "recursion_limit": 60}


def start_case(customer_id: str, message: str, backend: str | None = None, case_id: str | None = None) -> dict:
    graph, name = graph_for(backend)
    case_id = case_id or "CASE-" + uuid.uuid4().hex[:8].upper()
    now = datetime.now(timezone.utc).isoformat()
    with db.tx() as c:
        c.execute("INSERT INTO cases (case_id, customer_id, message, status, created_at, updated_at, route) "
                  "VALUES (?,?,?,?,?,?,?)", (case_id, customer_id, message, "running", now, now, None))
    log_event(case_id, "case_started", "", customer_id=customer_id, message=message, backend=name)
    try:
        graph.invoke({"case_id": case_id, "customer_id": customer_id, "message": message,
                      "started_at": time.time()}, _cfg(case_id))
    except Exception as e:  # noqa: BLE001 - never lose a case; park it for a human
        log_event(case_id, "error", "service", error=repr(e))
        with db.tx() as c:
            c.execute("UPDATE cases SET status='failed', escalation_reasons=? WHERE case_id=?",
                      (json.dumps([f"workflow crashed: {e}"]), case_id))
    return get_case(case_id)


def resume_case(case_id: str, decision: str, reviewer: str, note: str = "", amount: float | None = None,
                backend: str | None = None) -> dict:
    case = get_case(case_id)
    if not case or case["status"] != "awaiting_human":
        raise ValueError(f"case {case_id} is not awaiting a human decision")
    graph, _ = graph_for(backend or _backend_of(case_id))
    payload = {"decision": decision, "reviewer": reviewer, "note": note}
    if amount is not None:
        payload["amount"] = float(amount)
    graph.invoke(Command(resume=payload), _cfg(case_id))
    return get_case(case_id)


def _backend_of(case_id: str) -> str:
    e = db.row("SELECT payload FROM events WHERE case_id=? AND type='case_started'", (case_id,))
    return json.loads(e["payload"]).get("backend", "mock") if e else "mock"


def get_case(case_id: str) -> dict | None:
    c = db.row("SELECT * FROM cases WHERE case_id=?", (case_id,))
    if c:
        c["escalation_reasons"] = json.loads(c["escalation_reasons"] or "[]")
        c["state"] = json.loads(c.pop("state_json") or "{}")
    return c


def list_cases(status: str | None = None) -> list[dict]:
    sql = "SELECT case_id, customer_id, message, status, route, action, amount, escalation_reasons, " \
          "cost_usd, steps, latency_ms, created_at FROM cases"
    out = db.rows(sql + (" WHERE status=?" if status else "") + " ORDER BY created_at DESC",
                  (status,) if status else ())
    for c in out:
        c["escalation_reasons"] = json.loads(c["escalation_reasons"] or "[]")
    return out
