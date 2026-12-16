"""Stripe test-mode refunds, with the Stripe SDK replaced by a fake (no account or network needed)."""
import sys
import types

import pytest

from resolveai import payments, service, tools


def test_live_keys_are_refused(monkeypatch):
    monkeypatch.setenv("RESOLVEAI_PAYMENTS", "stripe")
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_live_123")
    with pytest.raises(payments.PaymentError):
        payments._stripe()


def test_stripe_refund_flow(monkeypatch):
    calls = []
    fake = types.SimpleNamespace(api_key=None)
    fake.PaymentIntent = types.SimpleNamespace(create=lambda **kw: {"id": f"pi_{kw['metadata']['order_id']}", "status": "succeeded"})
    fake.Refund = types.SimpleNamespace(create=lambda **kw: calls.append(kw) or {"id": "re_123", "status": "succeeded"})
    monkeypatch.setitem(sys.modules, "stripe", fake)
    monkeypatch.setenv("RESOLVEAI_PAYMENTS", "stripe")
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_123")
    payments.setup_stripe_test_payments()
    c = service.start_case("CUST-001", "My headphones ORD-1001 arrived cracked")
    assert c["status"] == "resolved_auto"
    assert calls and calls[0]["payment_intent"] == "pi_ORD-1001" and calls[0]["amount"] == 9499
    assert c["state"]["outcome"]["refund_id"].startswith("RF-")
    events = [e for e in __import__("resolveai.audit", fromlist=["x"]).events_for(c["case_id"]) if e["type"] == "refund_created"]
    assert events[0]["payload"]["stripe_refund_id"] == "re_123"


def test_stripe_failure_does_not_record_refund(monkeypatch):
    fake = types.SimpleNamespace()
    fake.Refund = types.SimpleNamespace(create=lambda **kw: (_ for _ in ()).throw(RuntimeError("card_declined")))
    monkeypatch.setitem(sys.modules, "stripe", fake)
    monkeypatch.setenv("RESOLVEAI_PAYMENTS", "stripe")
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_123")
    payments._ensure_column()
    with tools.db.tx() as c:
        c.execute("UPDATE orders SET payment_ref='pi_x' WHERE order_id='ORD-1001'")
    with pytest.raises(tools.ToolError):
        tools.create_refund("ORD-1001", 10.0, "damaged", "CASE-S")
    assert tools.db.row("SELECT COUNT(*) n FROM refunds WHERE case_id='CASE-S'")["n"] == 0
