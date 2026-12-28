"""Audit log: every tool call, LLM call, decision, escalation and outcome.

Events go to the `events` table (queried by the dashboard and the evaluator)
and are mirrored to a JSONL file for shipping to an external log system.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from . import db
from .config import settings


def log_event(case_id: str, type_: str, node: str = "", **payload) -> None:
    ts = datetime.now(timezone.utc).isoformat()
    with db.tx() as c:
        c.execute("INSERT INTO events (case_id, ts, type, node, payload) VALUES (?,?,?,?,?)",
                  (case_id, ts, type_, node, db.dumps(payload)))
    if db.sandbox() is not None:
        return  # demo sandboxes are throwaway; keep them out of the shared log file
    try:
        with open(settings.log_path, "a") as f:
            f.write(json.dumps({"ts": ts, "case_id": case_id, "type": type_, "node": node, **payload},
                               default=str) + "\n")
    except OSError:
        pass


def events_for(case_id: str) -> list[dict]:
    out = db.rows("SELECT * FROM events WHERE case_id=? ORDER BY id", (case_id,))
    for e in out:
        e["payload"] = json.loads(e["payload"] or "{}")
    return out
