"""Operator dashboard: review escalated cases and approve or reject them.

Run: uvicorn resolveai.dashboard.app:app --reload   (then open http://127.0.0.1:8000)
"""
from __future__ import annotations

import html
import json

from fastapi import FastAPI, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel

from .. import db, metrics, service
from ..audit import events_for

app = FastAPI(title="ResolveAI Operator Dashboard")

CSS = """
:root{--bg:#f7f7f5;--card:#fff;--ink:#1d1d1b;--mute:#6b6b66;--line:#e4e3de;--accent:#2f5fd0;--ok:#1f7a4d;--warn:#b25e09;--bad:#b3261e}
*{box-sizing:border-box}body{margin:0;font:14px/1.5 system-ui,-apple-system,Segoe UI,sans-serif;background:var(--bg);color:var(--ink)}
header{display:flex;gap:24px;align-items:center;padding:14px 28px;background:var(--card);border-bottom:1px solid var(--line)}
header b{font-size:16px}header a{color:var(--mute);text-decoration:none}header a:hover{color:var(--ink)}
main{max-width:1180px;margin:0 auto;padding:24px 28px}
h2{font-size:15px;margin:28px 0 10px}.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}
.tile .v{font-size:24px;font-weight:600;font-variant-numeric:tabular-nums}.tile .l{color:var(--mute);font-size:12px}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden}
th,td{text-align:left;padding:9px 12px;border-bottom:1px solid var(--line);vertical-align:top}th{font-size:12px;color:var(--mute);font-weight:500}
td a{white-space:nowrap}td.num{text-align:right;font-variant-numeric:tabular-nums}tr:last-child td{border-bottom:0}a{color:var(--accent)}
.pill{display:inline-block;padding:1px 8px;border-radius:99px;font-size:12px;border:1px solid var(--line)}
.awaiting_human{color:var(--warn);border-color:#f0d3b0;background:#fdf6ec}.resolved_auto{color:var(--ok);border-color:#bfe0cd;background:#eff8f2}
.resolved_by_human{color:var(--accent);border-color:#c9d6f5;background:#f0f4fd}.failed{color:var(--bad);border-color:#efc4c1;background:#fcf0ef}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px}pre{white-space:pre-wrap;font-size:12px;margin:0;color:#333}
ul.reasons{margin:6px 0 0;padding-left:18px;color:var(--warn)}
form.decide{display:flex;flex-wrap:wrap;gap:10px;align-items:end}label{display:flex;flex-direction:column;font-size:12px;color:var(--mute);gap:4px}
input,textarea,select{font:inherit;padding:7px 9px;border:1px solid var(--line);border-radius:7px;background:#fff}
button{font:inherit;padding:8px 16px;border-radius:7px;border:1px solid transparent;cursor:pointer}
.approve{background:var(--ok);color:#fff}.reject{background:#fff;color:var(--bad);border-color:#efc4c1}.primary{background:var(--accent);color:#fff}
.tl{font-size:12px}.tl td{padding:6px 10px}.muted{color:var(--mute)}
"""


def page(title: str, body: str) -> HTMLResponse:
    return HTMLResponse(f"""<!doctype html><html><head><meta charset="utf-8"><title>{html.escape(title)} · ResolveAI</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><style>{CSS}</style></head><body>
<header><b>ResolveAI</b><a href="/">Overview</a><a href="/queue">Review queue</a><a href="/cases">All cases</a><a href="/new">New request</a></header>
<main>{body}</main></body></html>""")


e = html.escape


def pill(status: str) -> str:
    return f'<span class="pill {e(status or "")}">{e((status or "").replace("_", " "))}</span>'


def money(v) -> str:
    return "" if v is None else f"${float(v):,.2f}"


def cases_table(cases: list[dict]) -> str:
    if not cases:
        return '<div class="card muted">Nothing here.</div>'
    rows = "".join(
        f"<tr><td><a href='/cases/{e(c['case_id'])}'>{e(c['case_id'])}</a></td><td>{e(c['customer_id'])}</td>"
        f"<td>{e(c['message'][:90])}</td><td>{pill(c['status'])}</td><td>{e(c['action'] or '')}</td>"
        f"<td class='num'>{money(c['amount'])}</td><td>{'<br>'.join(e(r) for r in c['escalation_reasons'][:2])}</td></tr>"
        for c in cases)
    return ("<table><tr><th>Case</th><th>Customer</th><th>Request</th><th>Status</th><th>Action</th>"
            f"<th class='num'>Amount</th><th>Escalation reasons</th></tr>{rows}</table>")


@app.get("/", response_class=HTMLResponse)
def overview():
    m = metrics.compute()
    tiles = [("Cases", m.get("cases", 0)), ("Auto-resolved", f"{m.get('autonomous_resolution_rate', 0):.0%}"),
             ("Escalation rate", f"{m.get('escalation_rate', 0):.0%}"), ("Awaiting review", m.get("awaiting_human", 0)),
             ("Tool success", f"{(m.get('tool_call_success_rate') or 0):.1%}"), ("Avg steps", m.get("avg_steps_per_case", 0)),
             ("p50 decision", f"{m.get('latency_ms_p50', 0)} ms"),
             ("Cost / resolution", money(m.get("cost_per_resolution_usd")) or "–")] if m.get("cases") else []
    t = "".join(f"<div class='card tile'><div class='v'>{e(str(v))}</div><div class='l'>{e(l)}</div></div>" for l, v in tiles)
    return page("Overview", f"<div class='tiles'>{t}</div><h2>Waiting for review</h2>"
                + cases_table(service.list_cases("awaiting_human")) + "<h2>Recent cases</h2>"
                + cases_table(service.list_cases()[:15]))


@app.get("/queue", response_class=HTMLResponse)
def queue():
    return page("Review queue", "<h2>Escalated cases waiting for a decision</h2>" + cases_table(service.list_cases("awaiting_human")))


@app.get("/cases", response_class=HTMLResponse)
def all_cases():
    return page("All cases", "<h2>All cases</h2>" + cases_table(service.list_cases()))


def _kv(d: dict | None, keys: list[str]) -> str:
    if not d:
        return "<span class='muted'>not collected</span>"
    return "<table class='tl'>" + "".join(
        f"<tr><td class='muted'>{e(k)}</td><td>{e(json.dumps(d.get(k), default=str) if isinstance(d.get(k), (list, dict)) else str(d.get(k)))}</td></tr>"
        for k in keys if k in d) + "</table>"


@app.get("/cases/{case_id}", response_class=HTMLResponse)
def case_detail(case_id: str):
    c = service.get_case(case_id)
    if not c:
        raise HTTPException(404)
    st = c["state"]
    ev, rec, pol = st.get("evidence") or {}, st.get("recommendation") or {}, st.get("policy") or {}
    reasons = "".join(f"<li>{e(r)}</li>" for r in c["escalation_reasons"])
    decide = ""
    if c["status"] == "awaiting_human":
        default_amt = rec.get("amount") or pol.get("amount") or 0
        decide = f"""<h2>Decision</h2><div class='card'><form class='decide' method='post' action='/cases/{e(case_id)}/decision'>
<label>Reviewer<input name='reviewer' required placeholder='your name'></label>
<label>Refund amount<input name='amount' type='number' step='0.01' min='0' value='{default_amt}'></label>
<label style='flex:1'>Note<input name='note' placeholder='reason for the decision'></label>
<button class='approve' name='decision' value='approve'>Approve refund</button>
<button class='reject' name='decision' value='reject'>Reject</button></form></div>"""
    timeline = "".join(
        f"<tr><td class='muted'>{e(x['ts'][11:19])}</td><td>{e(x['type'])}</td><td>{e(x['node'])}</td>"
        f"<td><pre>{e(json.dumps({k: v for k, v in x['payload'].items() if k != 'result'}, default=str)[:400])}</pre></td></tr>"
        for x in events_for(case_id))
    order = ev.get("order") or {}
    body = f"""<h2>{e(case_id)} {pill(c['status'])}</h2>
<div class='card'><div class='muted'>Customer {e(c['customer_id'])} wrote:</div><p>{e(c['message'])}</p>
{('<b>Why this was escalated</b><ul class="reasons">' + reasons + '</ul>') if reasons else ''}</div>
{decide}
<div class='grid2'><div><h2>Agent recommendation</h2><div class='card'>{_kv(rec, ['action','amount','confidence','policy_clauses','rationale','customer_reply'])}</div>
<h2>Policy engine</h2><div class='card'>{_kv(pol, ['action','amount','eligible','clauses','reason','refundable_balance'])}</div></div>
<div><h2>Order</h2><div class='card'>{_kv(order, ['order_id','customer_id','status','carrier_status','total','shipping_fee','days_since_delivery','already_refunded','items'])}</div>
<h2>Customer</h2><div class='card'>{_kv(ev.get('customer'), ['name','tier','account_age_days','order_count','lifetime_value','refunds_last_90_days','chargebacks'])}</div>
<h2>Fraud check</h2><div class='card'>{_kv(ev.get('fraud'), ['score','level','signals'])}</div></div></div>
<h2>Outcome</h2><div class='card'>{_kv(st.get('outcome'), ['status','action','amount','refund_id','resolved_by','error'])}</div>
<h2>Audit trail</h2><table class='tl'>{timeline}</table>"""
    return page(case_id, body)


@app.post("/cases/{case_id}/decision")
def decide_form(case_id: str, decision: str = Form(...), reviewer: str = Form(...),
                note: str = Form(""), amount: float | None = Form(None)):
    try:
        service.resume_case(case_id, decision, reviewer, note, amount if decision == "approve" else None)
    except ValueError as ex:
        raise HTTPException(409, str(ex))
    return RedirectResponse(f"/cases/{case_id}", status_code=303)


@app.get("/new", response_class=HTMLResponse)
def new_form():
    custs = db.rows("SELECT customer_id, name FROM customers ORDER BY customer_id")
    opts = "".join(f"<option value='{e(c['customer_id'])}'>{e(c['customer_id'])} · {e(c['name'])}</option>" for c in custs)
    return page("New request", f"""<h2>Submit a refund request</h2><div class='card'><form method='post' action='/new' class='decide'>
<label>Customer<select name='customer_id'>{opts}</select></label>
<label style='flex:1'>Message<textarea name='message' rows='3' style='width:100%' required
placeholder='My order ORD-1001 arrived broken, can I get a refund?'></textarea></label>
<button class='primary'>Run agent</button></form></div>""")


@app.post("/new")
def new_submit(customer_id: str = Form(...), message: str = Form(...)):
    c = service.start_case(customer_id, message)
    return RedirectResponse(f"/cases/{c['case_id']}", status_code=303)


# ---------------- JSON API ----------------
class NewCase(BaseModel):
    customer_id: str
    message: str


class Decision(BaseModel):
    decision: str
    reviewer: str
    note: str = ""
    amount: float | None = None


@app.get("/api/cases")
def api_cases(status: str | None = None):
    return service.list_cases(status)


@app.get("/api/cases/{case_id}")
def api_case(case_id: str):
    c = service.get_case(case_id)
    if not c:
        raise HTTPException(404)
    c["events"] = events_for(case_id)
    return c


@app.post("/api/cases")
def api_new(body: NewCase):
    return service.start_case(body.customer_id, body.message)


@app.post("/api/cases/{case_id}/decision")
def api_decide(case_id: str, body: Decision):
    if body.decision not in ("approve", "reject"):
        raise HTTPException(422, "decision must be approve or reject")
    try:
        return service.resume_case(case_id, body.decision, body.reviewer, body.note, body.amount)
    except ValueError as ex:
        raise HTTPException(409, str(ex))


@app.get("/api/metrics")
def api_metrics():
    return metrics.compute()
