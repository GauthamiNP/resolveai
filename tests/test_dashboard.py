from fastapi.testclient import TestClient

from resolveai.dashboard.app import app


def login(name):
    c = TestClient(app)
    r = c.post("/login", data={"username": name, "password": f"resolveai-{name}"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    return c


def test_pages_require_login():
    c = TestClient(app)
    r = c.get("/queue", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/login")
    assert c.get("/api/cases").status_code == 401
    bad = c.post("/login", data={"username": "admin", "password": "nope"}, follow_redirects=False)
    assert "error=1" in bad.headers["location"]


def test_dashboard_flow_with_roles():
    agent = login("agent")
    case = agent.post("/api/cases", json={"customer_id": "CUST-003", "message": "Loveseat ORD-1015 arrived torn"}).json()
    assert case["status"] == "awaiting_human"
    assert case["case_id"] in agent.get("/queue").text

    viewer = login("viewer")
    assert "can view this case but not decide" in viewer.get(f"/cases/{case['case_id']}").text
    assert viewer.post("/api/cases", json={"customer_id": "CUST-001", "message": "x"}).status_code == 403
    assert viewer.post(f"/api/cases/{case['case_id']}/decision", json={"decision": "approve"}).status_code == 403
    assert agent.post(f"/api/cases/{case['case_id']}/decision", json={"decision": "approve"}).status_code == 403

    reviewer = login("reviewer")
    assert "Approve refund" in reviewer.get(f"/cases/{case['case_id']}").text
    r = reviewer.post(f"/cases/{case['case_id']}/decision", data={"decision": "approve", "amount": "500"},
                      follow_redirects=False)
    assert r.status_code == 303
    done = reviewer.get(f"/api/cases/{case['case_id']}").json()
    assert done["status"] == "resolved_by_human" and done["amount"] == 500
    assert any(ev["type"] == "human_decision" and ev["payload"]["reviewer"] == "reviewer" for ev in done["events"])


def test_reviewer_limit_and_lead_override():
    lead, reviewer = login("lead"), login("reviewer")
    case = lead.post("/api/cases", json={"customer_id": "CUST-007", "message": "The TV from ORD-1010 has a cracked panel."}).json()
    r = reviewer.post(f"/api/cases/{case['case_id']}/decision", json={"decision": "approve"})
    assert r.status_code == 403 and "lead" in r.json()["detail"]
    r = lead.post(f"/api/cases/{case['case_id']}/decision", json={"decision": "approve"})
    assert r.status_code == 200 and r.json()["amount"] == 1899.0


def test_basic_auth_for_api():
    c = TestClient(app)
    assert c.get("/api/metrics", auth=("viewer", "resolveai-viewer")).status_code == 200
