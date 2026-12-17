import pytest

from resolveai import service, tools
from resolveai.audit import events_for
from resolveai.config import settings
from resolveai.graph import build_graph
from resolveai.llm import AgentTurn, MockReasoner, Usage
from resolveai.rules import evaluate_policy


def test_auto_resolves_simple_damaged_claim():
    c = service.start_case("CUST-001", "My headphones ORD-1001 arrived cracked")
    assert c["status"] == "resolved_auto"
    assert c["action"] == "full_refund" and c["amount"] == pytest.approx(94.99)
    types = [e["type"] for e in events_for(c["case_id"])]
    for t in ("case_started", "tool_call", "decision", "refund_created", "outcome"):
        assert t in types


def test_high_value_escalates_then_human_approves():
    c = service.start_case("CUST-002", "ORD-1004 phone arrived shattered")
    assert c["status"] == "awaiting_human"
    assert any("auto-approval limit" in r for r in c["escalation_reasons"])
    done = service.resume_case(c["case_id"], "approve", reviewer="dana")
    assert done["status"] == "resolved_by_human" and done["amount"] == pytest.approx(899.0)


def test_human_reject_issues_no_refund():
    c = service.start_case("CUST-002", "ORD-1004 phone arrived shattered")
    done = service.resume_case(c["case_id"], "reject", reviewer="dana", note="photos look staged")
    assert done["action"] == "deny"
    assert tools.db.row("SELECT COUNT(*) n FROM refunds WHERE case_id=?", (c["case_id"],))["n"] == 0


def test_resume_twice_is_rejected():
    c = service.start_case("CUST-002", "ORD-1004 phone arrived shattered")
    service.resume_case(c["case_id"], "approve", reviewer="dana")
    with pytest.raises(ValueError):
        service.resume_case(c["case_id"], "approve", reviewer="dana")


def test_create_refund_enforces_limit_without_approval():
    with pytest.raises(tools.ToolError):
        tools.create_refund("ORD-1004", 899.0, "damaged", "CASE-X")
    r = tools.create_refund("ORD-1004", 899.0, "damaged", "CASE-X", approved_by="dana")
    again = tools.create_refund("ORD-1004", 899.0, "damaged", "CASE-X", approved_by="dana")
    assert again["idempotent_replay"] and again["refund_id"] == r["refund_id"]


def test_policy_engine_rules():
    o = tools.lookup_order("ORD-1006")  # gift card
    assert evaluate_policy("changed_mind", o)["action"] == "deny"
    o = tools.lookup_order("ORD-1012")  # carrier says delivered
    assert evaluate_policy("not_received", o)["requires_investigation"]


class LoopingReasoner(MockReasoner):
    """Keeps asking for the same tool call forever."""
    def agent_turn(self, transcript, context):
        tid = f"toolu_{len(transcript)}"
        call = {"id": tid, "name": "lookup_order", "input": {"order_id": "ORD-1001"}}
        return AgentTurn([{"type": "tool_use", **call}], [call]), Usage()


class ChattyReasoner(MockReasoner):
    """Never stops, but varies its arguments so loop detection doesn't fire: the step limit must."""
    def agent_turn(self, transcript, context):
        tid = f"toolu_{len(transcript)}"
        call = {"id": tid, "name": "search_refund_policy", "input": {"query": f"refund {len(transcript)}"}}
        return AgentTurn([{"type": "tool_use", **call}], [call]), Usage()


def _run(reasoner, cid, cust, msg):
    from langgraph.checkpoint.memory import InMemorySaver
    import time
    g = build_graph(reasoner, InMemorySaver())
    with tools.db.tx() as c:
        c.execute("INSERT INTO cases (case_id, customer_id, message, status) VALUES (?,?,?,?)", (cid, cust, msg, "running"))
    return g.invoke({"case_id": cid, "customer_id": cust, "message": msg, "started_at": time.time()},
                    {"configurable": {"thread_id": cid}})


def test_loop_detection_stops_repeated_calls_and_escalates():
    st = _run(LoopingReasoner(), "CASE-LOOP", "CUST-001", "ORD-1001 arrived cracked")
    assert "loop detected" in st["guard_reason"]
    assert st["route"] == "escalate"
    assert st["agent_steps"] < settings.max_agent_steps


def test_step_limit_stops_runaway_agent():
    st = _run(ChattyReasoner(), "CASE-STEPS", "CUST-001", "ORD-1001 arrived cracked")
    assert "max agent steps" in st["guard_reason"]
    assert st["route"] == "escalate"
    # ensure_evidence backfilled what the runaway agent never fetched
    assert {"order", "customer", "fraud"} <= set(st["evidence"])


def test_transient_failures_are_retried():
    settings.fault_rate = 0.5
    ex = tools.ToolExecutor("CASE-RETRY", rng_seed=3)
    results = [ex.call("lookup_order", {"order_id": "ORD-1001"}, node="t") for _ in range(10)]
    assert any(r["attempts"] > 1 and r["ok"] for r in results)
    assert all(r["attempts"] <= settings.max_tool_retries + 1 for r in results)


def test_order_owned_by_someone_else_escalates():
    c = service.start_case("CUST-001", "ORD-1004 arrived broken, refund me")
    assert c["status"] == "awaiting_human"
    assert any("does not belong" in r for r in c["escalation_reasons"])


def test_confidence_is_normalised():
    from resolveai.graph import normalize_recommendation as n
    assert n({"confidence": 100})["confidence"] == 1.0
    assert n({"confidence": 85})["confidence"] == 0.85
    assert n({"confidence": "high"})["confidence"] == 0.0
    assert n({"confidence": 5000})["confidence"] == 0.0
    assert n({"confidence": 0.9, "amount": "12.5"})["amount"] == 12.5
