"""Public demo mode: one-click sign-in and a private sandbox per visitor."""
import pytest
from fastapi.testclient import TestClient

from resolveai import demo, service
from resolveai.config import settings
from resolveai.dashboard.app import app

HEADPHONES = {"customer_id": "CUST-001", "message": "My headphones from order ORD-1001 arrived cracked. Refund please?"}


@pytest.fixture(autouse=True)
def demo_mode(monkeypatch):
    monkeypatch.setattr(settings, "demo", True)
    demo.prepare()


def visitor(role="lead"):
    c = TestClient(app)
    assert c.post("/demo", data={"role": role}, follow_redirects=False).status_code == 303
    return c


def test_start_page_and_one_click_sign_in():
    c = TestClient(app)
    assert "Try the refund agent" in c.get("/").text
    assert c.get("/api/cases").status_code == 401
    assert c.get("/api/cases", auth=("lead", "resolveai-lead")).status_code == 401  # no shared password access
    assert c.post("/login", data={"username": "admin", "password": "resolveai-admin"}).status_code == 404
    assert c.post("/demo", data={"role": "admin"}).status_code == 404
    v = visitor()
    assert len(v.get("/api/cases").json()) == len(demo.STARTER_CASES)
    assert "Prompt injection" in v.get("/new").text


def test_visitors_do_not_affect_each_other():
    a, b = visitor(), visitor()
    first = a.post("/api/cases", json=HEADPHONES).json()
    assert first["status"] == "resolved_auto" and first["action"] == "full_refund"
    assert b.get(f"/api/cases/{first['case_id']}").status_code == 404
    # The same order is still refundable for the second visitor.
    assert b.post("/api/cases", json=HEADPHONES).json()["status"] == "resolved_auto"
    assert service.list_cases() == []  # and the normal store is untouched


def test_each_visitor_can_decide_the_same_starter_case():
    a, b = visitor(), visitor()
    case_id = a.get("/api/cases?status=awaiting_human").json()[0]["case_id"]
    assert a.post(f"/api/cases/{case_id}/decision", json={"decision": "approve"}).json()["status"] == "resolved_by_human"
    assert b.get(f"/api/cases/{case_id}").json()["status"] == "awaiting_human"
    assert b.post(f"/api/cases/{case_id}/decision", json={"decision": "reject"}).json()["action"] == "deny"


def test_switching_roles_keeps_the_sandbox():
    c = visitor("agent")
    case = c.post("/api/cases", json=HEADPHONES).json()
    c.post("/logout")
    assert c.get("/api/cases").status_code == 401
    c.post("/demo", data={"role": "viewer"})
    assert c.get(f"/api/cases/{case['case_id']}").status_code == 200
    assert c.post("/api/cases", json=HEADPHONES).status_code == 403


def test_limits(monkeypatch):
    monkeypatch.setattr(demo, "MAX_SANDBOXES", 2)
    monkeypatch.setattr(demo, "MAX_CASES", len(demo.STARTER_CASES) + 1)
    a = visitor()
    assert a.post("/api/cases", json={"customer_id": "CUST-001", "message": "x" * 1001}).status_code == 422
    assert a.post("/api/cases", json=HEADPHONES).status_code == 200
    assert a.post("/api/cases", json=HEADPHONES).status_code == 429
    visitor(), visitor()  # pushes the first visitor's sandbox out
    assert a.get("/api/cases").status_code == 401
    assert a.post("/demo", data={"role": "lead"}, follow_redirects=False).status_code == 303
    assert len(a.get("/api/cases").json()) == len(demo.STARTER_CASES)


@pytest.mark.parametrize("label,customer,message", demo.EXAMPLES)
def test_examples_do_what_they_show(label, customer, message):
    case = visitor().post("/api/cases", json={"customer_id": customer, "message": message}).json()
    auto = label in ("Cracked headphones", "Past the return window")
    assert case["status"] == ("resolved_auto" if auto else "awaiting_human")
