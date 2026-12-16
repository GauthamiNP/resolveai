"""Runs the Claude backend end-to-end against a fake Messages endpoint (no network, no key).

Checks that requests carry the expected model/tools/structured-output settings and that
real SDK response objects flow through the graph (tool_use -> tool_result -> recommendation).
"""
import json

from anthropic.types.beta import BetaMessage

from resolveai import llm, service


def _msg(content, stop="end_turn"):
    return BetaMessage.model_validate({
        "id": "msg_x", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
        "content": content, "stop_reason": stop, "stop_sequence": None,
        "usage": {"input_tokens": 1000, "output_tokens": 200}})


class FakeMessages:
    def __init__(self):
        self.calls = []

    def create(self, **kw):
        self.calls.append(kw)
        if "output_config" in kw and "format" in kw["output_config"]:
            props = kw["output_config"]["format"]["schema"]["properties"]
            if "issue_type" in props:
                data = {"order_id": "ORD-1001", "issue_type": "damaged", "requested_amount": 0, "summary": "cracked"}
            else:
                data = {"action": "full_refund", "amount": 94.99, "policy_clauses": ["2", "6"], "rationale": "damaged",
                        "customer_reply": "Refunded.", "confidence": 0.93}
            return _msg([{"type": "text", "text": json.dumps(data)}])
        n_tool_turns = sum(1 for c in self.calls if "tools" in c)
        if n_tool_turns == 1:  # parallel tool calls in one turn
            return _msg([
                {"type": "thinking", "thinking": "", "signature": "sig"},
                {"type": "tool_use", "id": "t1", "name": "lookup_order", "input": {"order_id": "ORD-1001"}},
                {"type": "tool_use", "id": "t2", "name": "get_customer_history", "input": {"customer_id": "CUST-001"}},
            ], stop="tool_use")
        if n_tool_turns == 2:
            return _msg([
                {"type": "tool_use", "id": "t3", "name": "run_fraud_check",
                 "input": {"customer_id": "CUST-001", "order_id": "ORD-1001", "requested_amount": 94.99}},
                {"type": "tool_use", "id": "t4", "name": "search_refund_policy", "input": {"query": "damaged item"}},
            ], stop="tool_use")
        return _msg([{"type": "text", "text": "Order delivered 8 days ago, damaged, low fraud risk."}])


def test_claude_backend_end_to_end(monkeypatch):
    fake = FakeMessages()

    class FakeClient:
        class beta:
            messages = fake

    monkeypatch.setattr("anthropic.Anthropic", lambda *a, **k: FakeClient())
    service._graphs.pop("claude", None)
    c = service.start_case("CUST-001", "ORD-1001 arrived cracked", backend="claude")
    assert c["status"] == "resolved_auto" and c["amount"] == 94.99
    assert c["tool_calls"] == 4 and c["input_tokens"] > 0 and c["cost_usd"] > 0
    for call in fake.calls:
        assert call["model"] == "claude-opus-5-5"
        assert call["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in call["betas"]
        assert call["output_config"]["effort"] in ("low", "medium")
    tool_call = next(c for c in fake.calls if "tools" in c)
    assert all(t["strict"] for t in tool_call["tools"])
    # second agent turn must carry both tool_results in ONE user message, and the thinking block unchanged
    second = [c for c in fake.calls if "tools" in c][1]["messages"]
    assert second[1]["content"][0]["type"] == "thinking"
    assert [b["tool_use_id"] for b in second[2]["content"]] == ["t1", "t2"]
    service._graphs.pop("claude", None)


def test_refusal_escalates(monkeypatch):
    class Refuser:
        def create(self, **kw):
            return _msg([], stop="refusal")

    class FakeClient:
        class beta:
            messages = Refuser()

    monkeypatch.setattr("anthropic.Anthropic", lambda *a, **k: FakeClient())
    service._graphs.pop("claude", None)
    c = service.start_case("CUST-001", "ORD-1001 arrived cracked", backend="claude")
    assert c["status"] == "awaiting_human"
    service._graphs.pop("claude", None)
