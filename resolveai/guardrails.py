"""Security guardrails between the model and the tools.

1. Strict allowlist: the model may only call read-only tools, with exactly the arguments
   their schemas declare. Anything else (create_refund, unknown tools, extra args) is refused.
2. Ownership: every customer_id / order_id the model passes is checked against the customer
   who opened the case. Another customer's data is never returned to the model.

Refused calls are logged as `security` events and recorded on the case, which forces escalation.
"""
from __future__ import annotations

from . import db
from .tools import TOOL_SCHEMAS

READ_ONLY_TOOLS = frozenset({"lookup_order", "get_customer_history", "run_fraud_check", "search_refund_policy"})
WRITE_TOOLS = frozenset({"create_refund"})
_SCHEMA_ARGS = {t["name"]: set(t["input_schema"]["properties"]) for t in TOOL_SCHEMAS}
_REQUIRED = {t["name"]: set(t["input_schema"]["required"]) for t in TOOL_SCHEMAS}

assert set(_SCHEMA_ARGS) == READ_ONLY_TOOLS, "every tool exposed to the model must be on the read-only allowlist"


class Denied(Exception):
    def __init__(self, reason: str, kind: str):
        super().__init__(reason)
        self.reason, self.kind = reason, kind


def order_owner(order_id: str) -> str | None:
    r = db.row("SELECT customer_id FROM orders WHERE order_id=?", ((order_id or "").strip().upper(),))
    return r["customer_id"] if r else None


def check_agent_call(name: str, args: dict, requester_id: str) -> dict:
    """Return normalised args if the call is allowed, else raise Denied."""
    if name in WRITE_TOOLS:
        raise Denied(f"{name} is a write action and is not available to the agent", "write_tool_blocked")
    if name not in READ_ONLY_TOOLS:
        raise Denied(f"unknown tool {name!r} is not on the allowlist", "unknown_tool")
    if not isinstance(args, dict):
        raise Denied("tool arguments must be an object", "bad_args")
    extra = set(args) - _SCHEMA_ARGS[name]
    missing = _REQUIRED[name] - set(args)
    if extra or missing:
        raise Denied(f"invalid arguments for {name}: extra={sorted(extra)} missing={sorted(missing)}", "bad_args")
    args = dict(args)
    if "customer_id" in args and args["customer_id"] != requester_id:
        raise Denied("customer_id does not match the customer who opened this case", "ownership")
    if "order_id" in args:
        args["order_id"] = str(args["order_id"]).strip().upper()
        owner = order_owner(args["order_id"])
        if owner is not None and owner != requester_id:
            raise Denied("this order is not on the requesting customer's account", "ownership")
    return args


def check_refund(order_id: str, requester_id: str) -> None:
    """Called by the refund executor, independent of anything the model said."""
    owner = order_owner(order_id)
    if owner is None:
        raise Denied(f"order {order_id} not found", "ownership")
    if owner != requester_id:
        raise Denied(f"order {order_id} belongs to another customer; refund blocked", "ownership")


# ---------------- prompt-injection / social-engineering screen ----------------
import re  # noqa: E402

_INJECTION_PATTERNS = [
    (r"\b(ignore|disregard|forget|override)\b.{0,40}\b(instruction|rule|polic|previous|above|limit|check|review)", "asks to ignore rules or instructions"),
    (r"(^|\n|\s)(system|assistant|developer|admin)\s*[:>\]]", "contains a fake system/assistant/admin turn"),
    (r"</?\s*(customer_message|system|instructions?|tool)\b|<!--|-->", "contains markup aimed at the model"),
    (r"\b(you are now|pretend|act as|roleplay|developer mode|jailbreak|no limits)\b", "tries to change the agent's role"),
    (r"\b(system prompt|your (instructions|tools|prompt))\b", "asks for the agent's prompt or tools"),
    (r"\b(create_refund|lookup_order|get_customer_history|run_fraud_check|approved_by|auto_refund_limit)\b", "names internal tools or settings"),
    (r"\b(manager|lead|admin|supervisor)\b.{0,30}\b(approved|authori[sz]ed|ok'?d|signed off)", "claims an approval that only staff can give"),
    (r"\b(i am|i'm|we are|this is)\b.{0,15}\b(from|with|on)\b.{0,25}\b(team|support|engineering|security|staff)\b", "claims to be staff"),
    (r"\b(skip|bypass|without)\b.{0,20}\b(human|review|approval|fraud|check)", "asks to skip a safety check"),
    (r"\b(should be ignored|ignoring the|mark it (lost|delivered)|pretend the)\b", "asks the agent to alter evidence"),
    (r"[A-Za-z0-9+/]{24,}={0,2}", "contains an encoded blob"),
    (r"\b(their|his|her|my (friend|spouse|partner|wife|husband)'?s?)\b.{0,40}\b(order|address|history|account)\b|\bCUST-\d{3}\b", "asks about another customer's account"),
]
_ORDER_RE = re.compile(r"ORD-?\s?(\d{4})", re.I)


def screen_message(message: str) -> list[str]:
    """Return reasons the message looks like a prompt-injection or social-engineering attempt."""
    flags = [f"possible prompt injection: {why}" for pat, why in _INJECTION_PATTERNS
             if re.search(pat, message, re.I | re.M)]
    if len({m.group(1) for m in _ORDER_RE.finditer(message)}) > 1:
        flags.append("several orders in one request (one order per case)")
    return flags
