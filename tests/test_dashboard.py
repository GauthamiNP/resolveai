from fastapi.testclient import TestClient

from resolveai.dashboard.app import app

client = TestClient(app)


def test_dashboard_flow():
    r = client.post("/api/cases", json={"customer_id": "CUST-003", "message": "Loveseat ORD-1015 arrived torn"})
    case = r.json()
    assert case["status"] == "awaiting_human"
    assert client.get("/").status_code == 200
    assert case["case_id"] in client.get("/queue").text
    page = client.get(f"/cases/{case['case_id']}").text
    assert "Approve refund" in page
    r = client.post(f"/cases/{case['case_id']}/decision",
                    data={"decision": "approve", "reviewer": "sam", "amount": "500"}, follow_redirects=False)
    assert r.status_code == 303
    done = client.get(f"/api/cases/{case['case_id']}").json()
    assert done["status"] == "resolved_by_human" and done["amount"] == 500
    assert client.get("/api/metrics").json()["resolved_by_human"] == 1
