"""The agent's tools: order lookup, refund-policy search, customer history,
fraud check and refund creation. Each tool returns a JSON-serialisable dict.

`ToolExecutor` wraps them with retries, fault injection, duplicate-call
detection and audit logging.
"""
from __future__ import annotations

import json
import random
import re
import time
import uuid
from datetime import datetime, timedelta

from . import db
from .audit import log_event
from .config import settings


class TransientToolError(Exception):
    """A retryable failure (timeout, 5xx from a backend)."""


class ToolError(Exception):
    """A permanent failure (bad input, rule violation). Not retried."""


# ---------- tool implementations ----------

def lookup_order(order_id: str) -> dict:
    o = db.row("SELECT * FROM orders WHERE order_id=?", (order_id.strip().upper(),))
    if not o:
        return {"found": False, "order_id": order_id}
    o["items"] = json.loads(o["items"])
    refunded = db.row("SELECT COALESCE(SUM(amount),0) AS s FROM refunds WHERE order_id=?", (o["order_id"],))["s"]
    o["already_refunded"] = round(refunded, 2)
    o["days_since_delivery"] = (
        (settings.now - datetime.fromisoformat(o["delivered_at"])).days if o["delivered_at"] else None)
    o["days_since_order"] = (settings.now - datetime.fromisoformat(o["created_at"])).days
    return {"found": True, **o}


def get_customer_history(customer_id: str) -> dict:
    c = db.row("SELECT * FROM customers WHERE customer_id=?", (customer_id,))
    if not c:
        return {"found": False, "customer_id": customer_id}
    since = (settings.now - timedelta(days=90)).isoformat()
    refunds_90d = db.rows("SELECT order_id, amount, created_at FROM refunds WHERE customer_id=? AND created_at>=?",
                          (customer_id, since))
    orders = db.rows("SELECT order_id, total, created_at, status FROM orders WHERE customer_id=?", (customer_id,))
    all_refunds = db.row("SELECT COUNT(*) n, COALESCE(SUM(amount),0) s FROM refunds WHERE customer_id=?", (customer_id,))
    ltv = round(sum(o["total"] for o in orders), 2)
    return {
        "found": True, "customer_id": customer_id, "name": c["name"], "tier": c["tier"],
        "account_age_days": (settings.now - datetime.fromisoformat(c["created_at"])).days,
        "order_count": len(orders), "lifetime_value": ltv,
        "refunds_last_90_days": len(refunds_90d), "refund_amount_last_90_days": round(sum(r["amount"] for r in refunds_90d), 2),
        "lifetime_refunds": all_refunds["n"], "chargebacks": c["chargebacks"],
    }


def run_fraud_check(customer_id: str, order_id: str, requested_amount: float | None = None) -> dict:
    """Deterministic risk model over account and order signals. Score is 0..1."""
    c = db.row("SELECT * FROM customers WHERE customer_id=?", (customer_id,))
    o = db.row("SELECT * FROM orders WHERE order_id=?", (order_id.strip().upper(),))
    if not c or not o:
        return {"score": 1.0, "level": "high", "signals": ["unknown customer or order"]}
    signals, score = [], 0.05
    if o["customer_id"] != customer_id:
        signals.append("order does not belong to requesting customer"); score += 0.8
    age = (settings.now - datetime.fromisoformat(c["created_at"])).days
    if age < 30:
        signals.append(f"new account ({age} days)"); score += 0.3
    if c["address_mismatch"]:
        signals.append("billing/shipping address mismatch"); score += 0.25
    if c["chargebacks"]:
        signals.append(f"{c['chargebacks']} prior chargebacks"); score += 0.25 * c["chargebacks"]
    n90 = db.row("SELECT COUNT(*) n FROM refunds WHERE customer_id=? AND created_at>=?",
                 (customer_id, (settings.now - timedelta(days=90)).isoformat()))["n"]
    if n90 >= 2:
        signals.append(f"{n90} refunds in last 90 days"); score += 0.15 * n90
    amt = requested_amount if requested_amount is not None else o["total"]
    if amt and amt > 500:
        signals.append("high-value request"); score += 0.1
    score = round(min(score, 1.0), 2)
    level = "high" if score >= 0.85 else "medium" if score >= settings.fraud_escalate_score else "low"
    return {"score": score, "level": level, "signals": signals}


def search_refund_policy(query: str, top_k: int = 3) -> dict:
    """Semantic search over the policy (Qdrant + local embeddings), with keyword search as a fallback."""
    from .policy_index import get_index
    idx = get_index()
    if idx is not None:
        return {"query": query, "method": "vector", "results": idx.search(query, top_k)}
    return {"query": query, "method": "keyword", "results": _keyword_search(query, top_k)}


def _keyword_search(query: str, top_k: int) -> list[dict]:
    from .policy_index import policy_sections
    terms = {t for t in re.findall(r"[a-z]+", query.lower()) if len(t) > 2}
    synonyms = {"broken": "damaged", "cracked": "damaged", "faulty": "defective", "arrived": "received",
                "never": "received", "missing": "received", "lost": "lost", "gift": "gift", "software": "digital",
                "clearance": "final", "late": "received", "wrong": "wrong", "mind": "mind"}
    terms |= {synonyms[t] for t in terms if t in synonyms}
    scored = []
    for s in policy_sections():
        words = re.findall(r"[a-z]+", (s["title"] + " " + s["text"]).lower())
        scored.append((sum(words.count(t) for t in terms), s))
    scored.sort(key=lambda x: -x[0])
    return [s for score, s in scored[:top_k] if score > 0]


def create_refund(order_id: str, amount: float, reason: str, case_id: str,
                  approved_by: str | None = None) -> dict:
    """Issue a refund. Enforces hard limits independently of the agent's reasoning."""
    o = db.row("SELECT * FROM orders WHERE order_id=?", (order_id,))
    if not o:
        raise ToolError(f"order {order_id} not found")
    if amount <= 0:
        raise ToolError("amount must be positive")
    key = f"{case_id}:{order_id}"
    existing = db.row("SELECT * FROM refunds WHERE idempotency_key=?", (key,))
    if existing:
        return {"refund_id": existing["refund_id"], "amount": existing["amount"], "idempotent_replay": True}
    refunded = db.row("SELECT COALESCE(SUM(amount),0) s FROM refunds WHERE order_id=?", (order_id,))["s"]
    if amount > round(o["total"] - refunded, 2) + 0.001:
        raise ToolError(f"amount {amount} exceeds refundable balance {round(o['total'] - refunded, 2)}")
    if amount > settings.auto_refund_limit and not approved_by:
        raise ToolError(f"amount {amount} exceeds auto limit {settings.auto_refund_limit}; human approval required")
    from .payments import PaymentError, refund as move_money
    try:
        provider = move_money(order_id, round(amount, 2), idempotency_key=key)
    except PaymentError as e:
        raise ToolError(str(e)) from e
    rid = "RF-" + uuid.uuid4().hex[:8].upper()
    with db.tx() as c:
        c.execute("INSERT INTO refunds VALUES (?,?,?,?,?,?,?,?,?)",
                  (rid, order_id, o["customer_id"], round(amount, 2), reason, settings.now.isoformat(),
                   approved_by or "agent", case_id, key))
    return {"refund_id": rid, "amount": round(amount, 2), "status": "issued", **provider}


# ---------- schemas exposed to the model ----------
# create_refund is deliberately NOT exposed to the model: the graph executes refunds
# only after the rules engine routes the case, so the model can't bypass guardrails.

TOOL_SCHEMAS = [
    {
        "name": "lookup_order",
        "description": "Fetch an order by id: items, categories, final-sale flags, totals, shipping fee, delivery date, "
                       "carrier tracking status, days since delivery and amount already refunded.",
        "strict": True,
        "input_schema": {"type": "object", "properties": {"order_id": {"type": "string"}},
                         "required": ["order_id"], "additionalProperties": False},
    },
    {
        "name": "get_customer_history",
        "description": "Fetch a customer's profile: tier, account age, order count, lifetime value, refunds in the last "
                       "90 days and chargebacks.",
        "strict": True,
        "input_schema": {"type": "object", "properties": {"customer_id": {"type": "string"}},
                         "required": ["customer_id"], "additionalProperties": False},
    },
    {
        "name": "run_fraud_check",
        "description": "Score refund fraud risk (0-1) for a customer and order, with the signals that drove the score.",
        "strict": True,
        "input_schema": {"type": "object", "properties": {
            "customer_id": {"type": "string"}, "order_id": {"type": "string"},
            "requested_amount": {"type": "number"}},
            "required": ["customer_id", "order_id", "requested_amount"], "additionalProperties": False},
    },
    {
        "name": "search_refund_policy",
        "description": "Search the refund policy. Returns the most relevant policy sections for a query such as "
                       "'damaged item 45 days after delivery' or 'gift card refund'.",
        "strict": True,
        "input_schema": {"type": "object", "properties": {"query": {"type": "string"}},
                         "required": ["query"], "additionalProperties": False},
    },
]

REGISTRY = {
    "lookup_order": lookup_order,
    "get_customer_history": get_customer_history,
    "run_fraud_check": run_fraud_check,
    "search_refund_policy": search_refund_policy,
    "create_refund": create_refund,
}


class ToolExecutor:
    """Runs tools with retries, fault injection, duplicate-call detection and logging."""

    def __init__(self, case_id: str, rng_seed: int | None = None):
        self.case_id = case_id
        seed = settings.fault_seed if rng_seed is None else rng_seed
        self.rng = random.Random(f"{seed}:{case_id}")

    def call(self, name: str, args: dict, node: str) -> dict:
        """Returns {"ok": bool, "result"|"error": ..., "attempts": n, "latency_ms": t}."""
        fn = REGISTRY.get(name)
        if fn is None:
            log_event(self.case_id, "tool_call", node, tool=name, args=args, ok=False, error="unknown tool", attempts=0)
            return {"ok": False, "error": f"unknown tool {name}", "attempts": 0, "latency_ms": 0}
        attempts, t0, last_err = 0, time.perf_counter(), None
        while attempts <= settings.max_tool_retries:
            attempts += 1
            try:
                if name != "create_refund" and self.rng.random() < settings.fault_rate:
                    raise TransientToolError(f"{name}: upstream timeout (injected)")
                result = fn(**args)
                ms = int((time.perf_counter() - t0) * 1000)
                log_event(self.case_id, "tool_call", node, tool=name, args=args, ok=True,
                          attempts=attempts, latency_ms=ms, result=result)
                return {"ok": True, "result": result, "attempts": attempts, "latency_ms": ms}
            except TransientToolError as e:
                last_err = str(e)
                log_event(self.case_id, "tool_retry", node, tool=name, attempt=attempts, error=last_err)
                time.sleep(0.01 * (2 ** attempts))  # exponential backoff (kept tiny for demos)
            except (ToolError, TypeError, ValueError) as e:
                last_err = str(e)
                break
        ms = int((time.perf_counter() - t0) * 1000)
        log_event(self.case_id, "tool_call", node, tool=name, args=args, ok=False,
                  attempts=attempts, latency_ms=ms, error=last_err)
        return {"ok": False, "error": last_err, "attempts": attempts, "latency_ms": ms}
