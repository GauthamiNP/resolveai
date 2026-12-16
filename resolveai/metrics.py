"""Operational metrics computed from the cases table and the audit log."""
from __future__ import annotations

import json
import statistics

from . import db


def _pct(vals: list[float], q: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    return s[min(len(s) - 1, int(round(q * (len(s) - 1))))]


def compute(case_ids: list[str] | None = None) -> dict:
    where, params = "", ()
    if case_ids is not None:
        if not case_ids:
            return {}
        where = f" WHERE case_id IN ({','.join('?' * len(case_ids))})"
        params = tuple(case_ids)
    cases = db.rows("SELECT * FROM cases" + where, params)
    events = db.rows("SELECT type, payload FROM events" + where.replace("case_id", "case_id"), params)
    n = len(cases)
    if n == 0:
        return {"cases": 0}
    by = lambda s: sum(1 for c in cases if c["status"] == s)  # noqa: E731
    auto, human, waiting, failed = by("resolved_auto"), by("resolved_by_human"), by("awaiting_human"), by("failed")
    tool_events = [json.loads(e["payload"]) for e in events if e["type"] == "tool_call"]
    tool_ok = sum(1 for t in tool_events if t.get("ok"))
    first_try = sum(1 for t in tool_events if t.get("ok") and t.get("attempts") == 1)
    retries = sum(1 for e in events if e["type"] == "tool_retry")
    human_dec = [json.loads(e["payload"]) for e in events if e["type"] == "human_decision"]
    approved = sum(1 for d in human_dec if d.get("decision") == "approve")
    lat = [c["latency_ms"] for c in cases if c["latency_ms"]]
    resolved = auto + human
    total_cost = sum(c["cost_usd"] or 0 for c in cases)
    return {
        "cases": n,
        "resolved_auto": auto, "resolved_by_human": human, "awaiting_human": waiting, "failed": failed,
        "autonomous_resolution_rate": round(auto / n, 3),
        "escalation_rate": round(sum(1 for c in cases if c["route"] == "escalate") / n, 3),
        "human_approval_rate": round(approved / len(human_dec), 3) if human_dec else None,
        "tool_calls": len(tool_events),
        "tool_call_success_rate": round(tool_ok / len(tool_events), 3) if tool_events else None,
        "tool_first_attempt_success_rate": round(first_try / len(tool_events), 3) if tool_events else None,
        "tool_retries": retries,
        "avg_steps_per_case": round(statistics.mean(c["steps"] for c in cases), 2),
        "avg_tool_calls_per_case": round(statistics.mean(c["tool_calls"] for c in cases), 2),
        "latency_ms_p50": _pct(lat, 0.5), "latency_ms_p95": _pct(lat, 0.95),
        "total_cost_usd": round(total_cost, 4),
        "cost_per_case_usd": round(total_cost / n, 5),
        "cost_per_resolution_usd": round(total_cost / resolved, 5) if resolved else None,
        "input_tokens": sum(c["input_tokens"] or 0 for c in cases),
        "output_tokens": sum(c["output_tokens"] or 0 for c in cases),
    }
