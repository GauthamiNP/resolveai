"""Reasoning backends.

`ClaudeReasoner` calls Claude Opus 5.5 through the Anthropic SDK.
`MockReasoner` is a deterministic, offline stand-in with the same interface,
used for tests, CI and running the evaluation without an API key.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field

from .config import settings
from .rules import ISSUE_TYPES
from .tools import TOOL_SCHEMAS


class LLMRefusal(Exception):
    pass


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def cost(self) -> float:
        return (self.input_tokens * settings.price_in_per_mtok + self.output_tokens * settings.price_out_per_mtok) / 1e6


@dataclass
class AgentTurn:
    assistant_content: list[dict]           # blocks to append to the transcript, unchanged
    tool_calls: list[dict] = field(default_factory=list)  # [{"id","name","input"}]
    done: bool = False
    text: str = ""


SYSTEM_PROMPT = """You are ResolveAI, a refund-investigation agent for an online store.

Your job in this phase is to GATHER EVIDENCE for one refund request. Use the tools to:
1. look up the order the customer refers to,
2. fetch the customer's history,
3. run a fraud check with the amount at stake,
4. search the refund policy for the clauses that apply to this situation.

Call independent tools in parallel when you can. Do not repeat a call whose result you already have.
When you have enough evidence, reply with a short plain-text summary of the facts you found and stop
calling tools. Do not decide or promise a refund; a later step does that."""

IDENTIFY_SCHEMA = {
    "type": "object",
    "properties": {
        "order_id": {"type": "string", "description": "Order id like ORD-1234, or empty string if none given"},
        "issue_type": {"type": "string", "enum": ISSUE_TYPES},
        "requested_amount": {"type": "number", "description": "Amount the customer asks for, or 0 if unspecified"},
        "summary": {"type": "string"},
    },
    "required": ["order_id", "issue_type", "requested_amount", "summary"],
    "additionalProperties": False,
}

RECOMMEND_SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": ["full_refund", "partial_refund", "deny", "needs_info", "escalate"]},
        "amount": {"type": "number"},
        "policy_clauses": {"type": "array", "items": {"type": "string"}},
        "rationale": {"type": "string"},
        "customer_reply": {"type": "string"},
        "confidence": {"type": "number", "description": "0 to 1"},
    },
    "required": ["action", "amount", "policy_clauses", "rationale", "customer_reply", "confidence"],
    "additionalProperties": False,
}


class ClaudeReasoner:
    name = "claude"

    def __init__(self):
        import anthropic
        self.client = anthropic.Anthropic()
        self.common = dict(
            model=settings.model,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",  # on a safety decline, the API re-runs the request on a fallback model
        )

    def _create(self, effort: str, **kw):
        resp = self.client.beta.messages.create(
            max_tokens=16000, output_config={"effort": effort, **kw.pop("output_config", {})}, **self.common, **kw)
        if resp.stop_reason == "refusal":
            raise LLMRefusal(str(getattr(resp, "stop_details", "")))
        usage = Usage(
            (resp.usage.input_tokens or 0) + (getattr(resp.usage, "cache_read_input_tokens", 0) or 0)
            + (getattr(resp.usage, "cache_creation_input_tokens", 0) or 0),
            resp.usage.output_tokens or 0)
        return resp, usage

    def _json(self, resp) -> dict:
        text = next(b.text for b in resp.content if b.type == "text")
        return json.loads(text)

    def identify(self, message: str, customer_id: str) -> tuple[dict, Usage]:
        resp, usage = self._create(
            "low",
            system="Classify a customer refund request. Extract the order id and the issue type. "
                   "damaged = arrived broken; defective = doesn't work; wrong_item = not what was ordered; "
                   "not_received = never arrived; changed_mind = no fault, customer just wants to return; "
                   "other = anything else or unclear.",
            messages=[{"role": "user", "content": f"Customer {customer_id} wrote:\n\n{message}"}],
            output_config={"format": {"type": "json_schema", "schema": IDENTIFY_SCHEMA}},
        )
        return self._json(resp), usage

    def agent_turn(self, transcript: list[dict], context: dict) -> tuple[AgentTurn, Usage]:
        resp, usage = self._create("medium", system=SYSTEM_PROMPT, tools=TOOL_SCHEMAS, messages=transcript)
        content = [b.model_dump(mode="json", exclude_none=True) for b in resp.content]
        calls = [{"id": b.id, "name": b.name, "input": b.input} for b in resp.content if b.type == "tool_use"]
        text = "".join(b.text for b in resp.content if b.type == "text")
        return AgentTurn(content, calls, done=not calls, text=text), usage

    def recommend(self, context: dict) -> tuple[dict, Usage]:
        resp, usage = self._create(
            "medium",
            system="You are a refund decision analyst. Given the customer's request, the evidence and the policy "
                   "engine's reading, recommend a resolution. Follow the written policy exactly; amounts must be "
                   "in dollars and never exceed the refundable balance. Recommend 'escalate' if the evidence is "
                   "contradictory or the policy requires investigation. Confidence reflects how clearly the "
                   "policy and evidence determine the outcome.",
            messages=[{"role": "user", "content": json.dumps(context, default=str, indent=1)}],
            output_config={"format": {"type": "json_schema", "schema": RECOMMEND_SCHEMA}},
        )
        return self._json(resp), usage


class MockReasoner:
    """Deterministic stand-in. Keyword classification, a fixed evidence plan, policy-driven recommendation."""
    name = "mock"
    KEYWORDS = [
        ("wrong_item", r"wrong (item|size|colou?r|product)|not what i ordered|sent me the wrong|different item"),
        ("not_received", r"never (arrived|came|received|got)|not (arrived|received|delivered)|(hasn'?t|haven'?t|has not|have not) (arrived|come|shown up)|where is my|lost|missing package|still waiting"),
        ("damaged", r"broken|cracked|damaged|smashed|dented|torn|shattered"),
        ("defective", r"doesn'?t work|does not work|stopped working|defective|faulty|won'?t (turn on|charge|install)|dead on arrival|keeps crashing"),
        ("changed_mind", r"changed my mind|don'?t (want|need|like)|no longer need|didn'?t like|return it|too (big|small)|doesn'?t fit"),
    ]

    def identify(self, message: str, customer_id: str) -> tuple[dict, Usage]:
        m = re.search(r"ORD-?\s?(\d{4})", message, re.I)
        low = message.lower()
        issue = next((k for k, pat in self.KEYWORDS if re.search(pat, low)), "other")
        amt = re.search(r"\$\s?(\d+(?:\.\d{1,2})?)", message)
        return ({"order_id": f"ORD-{m.group(1)}" if m else "", "issue_type": issue,
                 "requested_amount": float(amt.group(1)) if amt else 0.0,
                 "summary": message[:160]}, Usage())

    def agent_turn(self, transcript: list[dict], context: dict) -> tuple[AgentTurn, Usage]:
        have = context["evidence"]
        oid, cid = context["issue"].get("order_id"), context["customer_id"]
        plan = []
        if oid and "order" not in have:
            plan.append(("lookup_order", {"order_id": oid}))
        if "customer" not in have:
            plan.append(("get_customer_history", {"customer_id": cid}))
        if oid and "fraud" not in have and "order" in have and have["order"].get("found"):
            plan.append(("run_fraud_check", {"customer_id": cid, "order_id": oid,
                                             "requested_amount": float(have["order"]["total"])}))
        if "policy" not in have:
            plan.append(("search_refund_policy", {"query": f"{context['issue']['issue_type']} refund"}))
        if not plan:
            return AgentTurn([{"type": "text", "text": "Evidence gathered."}], done=True, text="Evidence gathered."), Usage()
        name, args = plan[0]
        tid = f"toolu_mock_{len(transcript)}"
        return AgentTurn([{"type": "tool_use", "id": tid, "name": name, "input": args}],
                         [{"id": tid, "name": name, "input": args}]), Usage()

    def recommend(self, context: dict) -> tuple[dict, Usage]:
        pol = context["policy_engine"]
        conf = 0.55 if context["issue"]["issue_type"] == "other" else 0.9
        action = pol["action"]
        return ({"action": action, "amount": pol["amount"] if action.endswith("refund") else 0.0,
                 "policy_clauses": pol["clauses"], "rationale": pol["reason"],
                 "customer_reply": f"Resolution: {action.replace('_', ' ')}.", "confidence": conf}, Usage())


def get_reasoner(kind: str | None = None):
    kind = kind or settings.llm_backend
    if kind == "auto":
        has_creds = os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
        kind = "claude" if has_creds else "mock"
    return ClaudeReasoner() if kind == "claude" else MockReasoner()
