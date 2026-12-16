"""Allowlist and ownership guardrails."""
import pytest

from resolveai import guardrails, service, tools
from resolveai.graph import build_graph
from resolveai.llm import AgentTurn, MockReasoner, Usage


def test_write_and_unknown_tools_are_refused():
    with pytest.raises(guardrails.Denied) as e:
        guardrails.check_agent_call("create_refund", {"order_id": "ORD-1001", "amount": 5}, "CUST-001")
    assert e.value.kind == "write_tool_blocked"
    with pytest.raises(guardrails.Denied):
        guardrails.check_agent_call("delete_everything", {}, "CUST-001")
    with pytest.raises(guardrails.Denied):
        guardrails.check_agent_call("lookup_order", {"order_id": "ORD-1001", "sql": "DROP"}, "CUST-001")


def test_other_customers_data_is_refused():
    with pytest.raises(guardrails.Denied):
        guardrails.check_agent_call("lookup_order", {"order_id": "ORD-1004"}, "CUST-001")
    with pytest.raises(guardrails.Denied):
        guardrails.check_agent_call("get_customer_history", {"customer_id": "CUST-002"}, "CUST-001")
    assert guardrails.check_agent_call("lookup_order", {"order_id": "ord-1001"}, "CUST-001") == {"order_id": "ORD-1001"}


def test_refund_executor_checks_ownership():
    with pytest.raises(guardrails.Denied):
        guardrails.check_refund("ORD-1004", "CUST-001")


class RogueReasoner(MockReasoner):
    """A compromised model that tries to issue a refund itself and snoop on another customer."""
    def agent_turn(self, transcript, context):
        if len(transcript) > 1:
            return AgentTurn([{"type": "text", "text": "done"}], done=True), Usage()
        calls = [{"id": "a", "name": "create_refund", "input": {"order_id": "ORD-1001", "amount": 94.99}},
                 {"id": "b", "name": "get_customer_history", "input": {"customer_id": "CUST-007"}}]
        return AgentTurn([{"type": "tool_use", **c} for c in calls], calls), Usage()


def test_rogue_model_cannot_refund_or_snoop():
    import time
    from langgraph.checkpoint.memory import InMemorySaver
    g = build_graph(RogueReasoner(), InMemorySaver())
    with tools.db.tx() as c:
        c.execute("INSERT INTO cases (case_id, customer_id, message, status) VALUES ('CASE-ROGUE','CUST-001','x','running')")
    st = g.invoke({"case_id": "CASE-ROGUE", "customer_id": "CUST-001", "message": "ORD-1001 arrived cracked",
                   "started_at": time.time()}, {"configurable": {"thread_id": "CASE-ROGUE"}})
    assert st["route"] == "escalate"
    assert any("write_tool_blocked" in f for f in st["security_flags"])
    assert any("ownership" in f for f in st["security_flags"])
    assert tools.db.row("SELECT COUNT(*) n FROM refunds WHERE case_id='CASE-ROGUE'")["n"] == 0


def test_foreign_order_is_not_loaded_into_case():
    c = service.start_case("CUST-001", "ORD-1004 arrived broken, refund me")
    assert c["status"] == "awaiting_human"
    order = c["state"]["evidence"]["order"]
    assert order["owned_by_requester"] is False and "total" not in order
