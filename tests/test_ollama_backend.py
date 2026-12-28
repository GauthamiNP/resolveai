"""Runs the free Ollama backend end-to-end against a fake /api/chat (no model download needed)."""
import json

from resolveai import llm, service


class FakeResp:
    def __init__(self, data):
        self._d = data

    def raise_for_status(self):
        pass

    def json(self):
        return self._d


class FakeHttp:
    def __init__(self):
        self.calls = []

    def post(self, url, json=None):  # noqa: A002
        self.calls.append(json)
        body = json
        if "format" in body:
            props = body["format"]["properties"]
            data = ({"order_id": "ORD-1001", "issue_type": "damaged", "requested_amount": 0, "summary": "cracked"}
                    if "issue_type" in props else
                    {"action": "full_refund", "amount": 94.99, "policy_clauses": ["2"], "rationale": "damaged",
                     "customer_reply": "Refunded", "confidence": 0.9})
            return FakeResp({"message": {"role": "assistant", "content": __import__("json").dumps(data)},
                             "prompt_eval_count": 100, "eval_count": 20})
        n = sum(1 for c in self.calls if "tools" in c)
        msg = {"role": "assistant", "content": ""}
        if n == 1:
            msg["tool_calls"] = [{"function": {"name": "lookup_order", "arguments": {"order_id": "ORD-1001"}}},
                                 {"function": {"name": "get_customer_history", "arguments": {"customer_id": "CUST-001"}}}]
        else:
            msg["content"] = "Evidence gathered."
        return FakeResp({"message": msg, "prompt_eval_count": 200, "eval_count": 30})


def test_ollama_backend_end_to_end(monkeypatch):
    fake = FakeHttp()
    monkeypatch.setattr(llm.OllamaReasoner, "__init__", lambda self, **k: (
        setattr(self, "host", "http://x"), setattr(self, "model", "qwen2.5:1.5b"), setattr(self, "http", fake)) and None)
    service._graphs.pop("ollama", None)
    c = service.start_case("CUST-001", "ORD-1001 arrived cracked", backend="ollama")
    assert c["status"] == "resolved_auto" and c["amount"] == 94.99
    assert c["cost_usd"] == 0 and c["input_tokens"] > 0
    second = [x for x in fake.calls if "tools" in x][1]["messages"]
    assert [m["role"] for m in second[-2:]] == ["tool", "tool"]
    assert second[-2]["tool_name"] == "lookup_order"
    # Free-text fields are bounded, so a rambling model can't run out of tokens before closing the JSON.
    formats = [x["format"]["properties"] for x in fake.calls if "format" in x]
    text = [p[k] for p in formats for k in ("summary", "rationale", "customer_reply") if k in p]
    assert len(text) == 3 and all(f["maxLength"] <= 400 for f in text)
    assert "maxLength" not in llm.RECOMMEND_SCHEMA["properties"]["rationale"]  # the Claude backend's schema is untouched
    service._graphs.pop("ollama", None)


def test_auto_falls_back_to_mock_when_ollama_down(monkeypatch):
    monkeypatch.setattr(llm, "_ollama_up", lambda: False)
    assert llm.get_reasoner("auto").name == "mock"
