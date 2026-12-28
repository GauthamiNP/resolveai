"""Operator dashboard: review escalated cases and approve or reject them.

Run: uvicorn resolveai.dashboard.app:app --reload   (then open http://127.0.0.1:8000)
"""
from __future__ import annotations

import html
import json

import base64
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel
from starlette.middleware.sessions import SessionMiddleware

from .. import auth, db, demo, metrics, service
from ..audit import events_for
from ..config import settings


@asynccontextmanager
async def lifespan(_app):
    # Free hosts give an empty disk on every deploy: load the demo store so the app works immediately.
    if settings.demo:
        demo.prepare()
    elif not db.row("SELECT 1 AS x FROM customers LIMIT 1"):
        from ..seed import seed
        seed()
    yield


app = FastAPI(title="ResolveAI Operator Dashboard", lifespan=lifespan)
app.add_middleware(demo.SandboxMiddleware)  # runs inside SessionMiddleware, which is added after it
app.add_middleware(SessionMiddleware, secret_key=auth.session_secret(), same_site="strict",
                   https_only=bool(__import__("os").environ.get("RESOLVEAI_HTTPS")), max_age=8 * 3600)


class LoginRequired(Exception):
    pass


@app.exception_handler(LoginRequired)
async def _to_login(request: Request, _exc):
    return RedirectResponse(f"/login?next={request.url.path}", status_code=303)


def _basic_user(request: Request) -> dict | None:
    h = request.headers.get("authorization", "")
    if h.lower().startswith("basic "):
        try:
            name, _, pw = base64.b64decode(h[6:]).decode().partition(":")
        except ValueError:
            return None
        return auth.authenticate(name, pw)
    return None


def current_user(request: Request) -> dict | None:
    if settings.demo and db.sandbox() is None:
        return None  # no sandbox yet, or it was dropped: back to the start page for a new one
    name = request.session.get("user")
    if name:
        return auth.get_user(name)
    return None if settings.demo else _basic_user(request)


def page_user(request: Request) -> dict:
    """For HTML pages: redirect to the login page when not signed in."""
    u = current_user(request)
    if not u:
        raise LoginRequired()
    return u


def api_user(request: Request) -> dict:
    u = current_user(request)
    if not u:
        raise HTTPException(401, "sign in, or send HTTP Basic credentials", headers={"WWW-Authenticate": "Basic"})
    return u


def require(user: dict, permission: str) -> None:
    if not auth.can(user, permission):
        raise HTTPException(403, f"your role ({user['role']}) can't {permission.replace('_', ' ')}")


CSS = """
:root{--bg:#f4f5fb;--card:#fff;--ink:#1b1d2e;--mute:#6a6f86;--line:#e6e8f2;
--indigo:#4f46e5;--violet:#8b5cf6;--pink:#ec4899;--teal:#0d9488;--sky:#0284c7;--amber:#d97706;--green:#16a34a;--red:#dc2626}
*{box-sizing:border-box}body{margin:0;font:14px/1.5 system-ui,-apple-system,Segoe UI,sans-serif;background:var(--bg);color:var(--ink)}
header{display:flex;gap:6px;align-items:center;padding:14px 28px;background:linear-gradient(100deg,#312e81 0%,#4f46e5 45%,#9333ea 80%,#db2777 100%);color:#fff;box-shadow:0 2px 12px rgba(79,70,229,.25)}
header b{font-size:18px;margin-right:22px;letter-spacing:.2px}header b span{display:inline-block;width:26px;height:26px;border-radius:8px;background:linear-gradient(135deg,#fde68a,#f472b6);margin-right:8px;vertical-align:-7px}
header a{color:rgba(255,255,255,.85);text-decoration:none;padding:6px 12px;border-radius:99px}header a:hover{background:rgba(255,255,255,.16);color:#fff}
main{max-width:1180px;margin:0 auto;padding:24px 28px}
h2{font-size:15px;margin:28px 0 10px;display:flex;align-items:center;gap:8px}h2:before{content:"";width:4px;height:16px;border-radius:2px;background:var(--c,var(--indigo))}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px;box-shadow:0 1px 3px rgba(27,29,46,.05)}
.accent{border-top:4px solid var(--c,var(--indigo))}
.tiles{display:grid;grid-template-columns:repeat(4,1fr);gap:14px}
.tile{position:relative;overflow:hidden;color:#fff;border:0;background:linear-gradient(135deg,var(--c1),var(--c2));box-shadow:0 6px 18px -8px var(--c1)}
.tile:after{content:"";position:absolute;right:-24px;top:-24px;width:90px;height:90px;border-radius:50%;background:rgba(255,255,255,.14)}
.tile .v{font-size:28px;font-weight:700;font-variant-numeric:tabular-nums}.tile .l{font-size:12px;opacity:.9;text-transform:uppercase;letter-spacing:.6px}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);border-radius:12px;overflow:hidden}
th,td{text-align:left;padding:10px 12px;border-bottom:1px solid var(--line);vertical-align:top}th{font-size:12px;color:var(--mute);font-weight:600;background:#f8f8fd;text-transform:uppercase;letter-spacing:.4px}
tbody tr:hover,tr:hover td{background:#fafaff}td a{white-space:nowrap}td.num{text-align:right;font-variant-numeric:tabular-nums;font-weight:600}tr:last-child td{border-bottom:0}a{color:var(--indigo);font-weight:500}
.pill{display:inline-block;padding:2px 10px;border-radius:99px;font-size:12px;font-weight:600;white-space:nowrap}
.awaiting_human{color:#92400e;background:#fef3c7}.resolved_auto{color:#065f46;background:#d1fae5}
.resolved_by_human{color:#3730a3;background:#e0e7ff}.failed,.running{color:#991b1b;background:#fee2e2}
.act{display:inline-block;white-space:nowrap;padding:2px 9px;border-radius:6px;font-size:12px;font-weight:600}
.act.full_refund,.act.partial_refund{background:#dcfce7;color:#166534}.act.deny{background:#fee2e2;color:#991b1b}
.act.needs_info{background:#e0f2fe;color:#075985}.act.escalate{background:#fef3c7;color:#92400e}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px}pre{white-space:pre-wrap;font-size:12px;margin:0;color:#3b3f55}
ul.reasons{margin:6px 0 0;padding:0;list-style:none}ul.reasons li{background:#fff7ed;border-left:3px solid var(--amber);color:#9a3412;padding:6px 10px;border-radius:6px;margin-top:6px}
form.decide{display:flex;flex-wrap:wrap;gap:10px;align-items:end}label{display:flex;flex-direction:column;font-size:12px;color:var(--mute);gap:4px}
input,textarea,select{font:inherit;padding:8px 10px;border:1px solid var(--line);border-radius:8px;background:#fff}input:focus,textarea:focus{outline:2px solid #c7d2fe}
button{font:inherit;font-weight:600;padding:9px 18px;border-radius:8px;border:1px solid transparent;cursor:pointer}
.approve{background:linear-gradient(135deg,#22c55e,#059669);color:#fff}.reject{background:linear-gradient(135deg,#f87171,#dc2626);color:#fff}
.primary{background:linear-gradient(135deg,#6366f1,#a855f7);color:#fff}
.tl{font-size:12px}.tl td{padding:6px 10px}.muted{color:var(--mute)}
.ev{display:inline-block;padding:1px 8px;border-radius:6px;font-weight:600;font-size:11px}
.ev-tool_call{background:#e0f2fe;color:#075985}.ev-llm_call{background:#ede9fe;color:#5b21b6}.ev-decision{background:#e0e7ff;color:#3730a3}
.ev-escalation,.ev-guard,.ev-loop_warning{background:#fef3c7;color:#92400e}.ev-tool_retry,.ev-error{background:#fee2e2;color:#991b1b}
.ev-refund_created,.ev-outcome{background:#dcfce7;color:#166534}.ev-human_decision{background:#fce7f3;color:#9d174d}.ev-case_started{background:#f1f5f9;color:#334155}
.score{display:inline-block;padding:2px 10px;border-radius:99px;font-weight:700}.lvl-low{background:#dcfce7;color:#166534}.lvl-medium{background:#fef3c7;color:#92400e}.lvl-high{background:#fee2e2;color:#991b1b}
.meter{height:8px;border-radius:99px;background:#eef0f7;overflow:hidden;margin-top:6px}.meter i{display:block;height:100%;background:linear-gradient(90deg,#22c55e,#f59e0b,#ef4444)}
nav{display:flex;align-items:center;gap:6px;flex:1}.who{margin-left:auto;display:flex;align-items:center;gap:10px;font-size:13px}
.who form{margin:0}.ghost{background:rgba(255,255,255,.15);color:#fff;padding:6px 12px;font-weight:500}
.role{padding:2px 8px;border-radius:99px;font-size:11px;font-weight:700;text-transform:uppercase;background:rgba(255,255,255,.22)}
.burger{display:none;margin-left:auto;font-size:22px;cursor:pointer;color:#fff}
.login{max-width:380px;margin:60px auto}.login form{display:flex;flex-direction:column;gap:12px}
.err{background:#fee2e2;color:#991b1b;padding:8px 10px;border-radius:8px;margin-bottom:10px}
.tablewrap{overflow-x:auto;-webkit-overflow-scrolling:touch;border-radius:12px}
@media (max-width:1000px){.tiles{grid-template-columns:repeat(2,1fr)}.grid2{grid-template-columns:1fr}}
@media (max-width:720px){header{flex-wrap:wrap;padding:12px 16px}.burger{display:block}
 nav{display:none;flex-basis:100%;flex-direction:column;align-items:stretch;padding-top:8px}
 #nav-toggle:checked~nav{display:flex}.who{margin:8px 0 0;justify-content:space-between}
 main{padding:16px}.tile .v{font-size:22px}form.decide{flex-direction:column;align-items:stretch}
 form.decide label{flex:1 1 auto!important}th,td{padding:8px}
 .cases th:nth-child(2),.cases td:nth-child(2),.cases th:nth-child(7),.cases td:nth-child(7){display:none}}
@media (prefers-reduced-motion:no-preference){.tile{transition:transform .15s}.tile:hover{transform:translateY(-2px)}}
#working{display:none;position:fixed;inset:0;background:rgba(27,29,46,.45);backdrop-filter:blur(3px);z-index:50;align-items:center;justify-content:center}
#working.on{display:flex}#working .box{background:#fff;border-radius:16px;padding:28px 34px;text-align:center;min-width:320px;box-shadow:0 20px 50px rgba(0,0,0,.25)}
.spin{width:44px;height:44px;margin:0 auto 14px;border-radius:50%;border:4px solid #e0e7ff;border-top-color:#6366f1;animation:sp 0.9s linear infinite}
@keyframes sp{to{transform:rotate(360deg)}}#working .steps{margin-top:12px;color:var(--mute);font-size:13px;display:grid;gap:4px}
#working .steps span{opacity:.3;transition:all .3s}#working .steps span.now{opacity:1;color:#4f46e5;font-weight:600}#working .steps span.done{opacity:.8;color:#16a34a}#working .steps span.done:before{content:'✓ '}
.demo-note{background:#fef3c7;color:#78350f;padding:8px 28px;font-size:13px}
.roles{display:grid;gap:8px}.roles button{display:flex;justify-content:space-between;gap:12px;align-items:center;width:100%;text-align:left;background:#f5f5ff;border-color:var(--line);color:var(--ink)}
.roles button:hover{border-color:var(--indigo)}.roles button.primary{background:linear-gradient(135deg,#6366f1,#a855f7);color:#fff}.roles small{font-weight:400;opacity:.85;text-align:right}
.examples{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 14px}.examples button{padding:6px 12px;background:#eef2ff;color:#3730a3;font-size:13px}
.msg{font-size:15px;background:linear-gradient(135deg,#eef2ff,#fdf4ff);border-radius:10px;padding:12px 14px;margin:6px 0 4px}
"""


DEMO_NOTE = ("<div class='demo-note'>Live demo with made-up customers and no real money. You have your own private copy, "
             "which is deleted after a while. Please don't enter personal information.</div>")


def page(title: str, body: str, user: dict | None = None) -> HTMLResponse:
    nav = ""
    if user:
        links = [("/", "Overview"), ("/queue", "Review queue"), ("/cases", "All cases")]
        if auth.can(user, "submit"):
            links.append(("/new", "New request"))
        nav = ("<input type='checkbox' id='nav-toggle' hidden><label for='nav-toggle' class='burger' aria-label='Menu'>☰</label>"
               "<nav>" + "".join(f"<a href='{h}'>{t}</a>" for h, t in links) +
               f"<span class='who'><span class='role role-{e(user['role'])}'>{e(user['role'])}</span>{e(user['username'])}"
               "<form method='post' action='/logout'><button class='ghost'>Sign out</button></form></span></nav>")
    return HTMLResponse(f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{html.escape(title)} · ResolveAI</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><style>{CSS}</style></head><body>
<header><b><span></span>ResolveAI</b>{nav}</header>{DEMO_NOTE if settings.demo else ""}
<main>{body}</main></body></html>""")


e = html.escape


def pill(status: str) -> str:
    return f'<span class="pill {e(status or "")}">{e((status or "").replace("_", " "))}</span>'


def act(a) -> str:
    return f'<span class="act {e(a)}">{e(a.replace("_", " "))}</span>' if a else ""


def money(v) -> str:
    return "" if v is None else f"${float(v):,.2f}"


def cases_table(cases: list[dict]) -> str:
    if not cases:
        return '<div class="card muted">Nothing here.</div>'
    rows = "".join(
        f"<tr><td><a href='/cases/{e(c['case_id'])}'>{e(c['case_id'])}</a></td><td>{e(c['customer_id'])}</td>"
        f"<td>{e(c['message'][:90])}</td><td>{pill(c['status'])}</td><td>{act(c['action'])}</td>"
        f"<td class='num'>{money(c['amount'])}</td><td>{'<br>'.join(e(r) for r in c['escalation_reasons'][:2])}</td></tr>"
        for c in cases)
    return ("<div class='tablewrap'><table class='cases'><tr><th>Case</th><th>Customer</th><th>Request</th><th>Status</th><th>Action</th>"
            f"<th class='num'>Amount</th><th>Escalation reasons</th></tr>{rows}</table></div>")


@app.get("/login", response_class=HTMLResponse)
def login_form(next: str = "/", error: str = ""):  # noqa: A002
    if settings.demo:
        return demo_start()
    nxt = next if next.startswith("/") and not next.startswith("//") else "/"
    err = "<div class='err'>Wrong username or password.</div>" if error else ""
    return page("Sign in", f"""<div class='login card accent'><h2>Sign in to ResolveAI</h2>{err}
<form method='post' action='/login'><input type='hidden' name='next' value='{e(nxt)}'>
<label>Username<input name='username' autocomplete='username' required autofocus></label>
<label>Password<input name='password' type='password' autocomplete='current-password' required></label>
<button class='primary'>Sign in</button></form>
<p class='muted'>Demo accounts are listed in the README.</p></div>""")


def demo_start() -> HTMLResponse:
    roles = "".join(f"<button name='role' value='{e(r)}'{' class=primary' if r == 'lead' else ''}>"
                    f"<span>{'Start as ' if r == 'lead' else ''}{e(r)}</span><small>{e(d)}</small></button>"
                    for r, d in demo.ROLES.items())
    return page("Live demo", f"""<div class='login card accent' style='max-width:460px'><h2>Try the refund agent</h2>
<p>ResolveAI investigates refund requests, settles the clear ones on its own and sends the risky ones to a person.
Submit a request, watch what it does, then approve or reject the ones it escalates.</p>
<form method='post' action='/demo' class='roles'>{roles}</form>
<p class='muted'>No account needed. Sign out at any time to switch roles; your cases stay.
This hosted copy uses the built-in offline reasoner instead of a language model, so it runs for free.
The <a href='https://github.com/GauthamiNP/resolveai'>code on GitHub</a> also runs with a local model.</p></div>""")


@app.post("/demo")
def demo_login(request: Request, role: str = Form(...)):
    if not settings.demo or role not in demo.ROLES:
        raise HTTPException(404)
    if db.sandbox() is None:
        request.session["sandbox"] = demo.create()
    request.session["user"] = role  # the demo accounts are named after their roles
    return RedirectResponse("/", status_code=303)


@app.post("/login")
def login(request: Request, username: str = Form(...), password: str = Form(...), next: str = Form("/")):  # noqa: A002
    if settings.demo:
        raise HTTPException(404)
    u = auth.authenticate(username, password)
    nxt = next if next.startswith("/") and not next.startswith("//") else "/"
    if not u:
        return RedirectResponse(f"/login?error=1&next={nxt}", status_code=303)
    request.session.clear()
    request.session["user"] = u["username"]
    return RedirectResponse(nxt, status_code=303)


@app.post("/logout")
def logout(request: Request):
    box = request.session.get("sandbox")
    request.session.clear()
    if box:
        request.session["sandbox"] = box  # keep the visitor's cases while they switch roles
    return RedirectResponse("/login", status_code=303)


@app.get("/", response_class=HTMLResponse)
def overview(user: dict = Depends(page_user)):
    m = metrics.compute()
    tiles = [("Cases", m.get("cases", 0)), ("Auto-resolved", f"{m.get('autonomous_resolution_rate', 0):.0%}"),
             ("Escalation rate", f"{m.get('escalation_rate', 0):.0%}"), ("Awaiting review", m.get("awaiting_human", 0)),
             ("Tool success", f"{(m.get('tool_call_success_rate') or 0):.1%}"), ("Avg steps", m.get("avg_steps_per_case", 0)),
             ("p50 decision", f"{m.get('latency_ms_p50', 0)} ms"),
             ("Cost / resolution", money(m.get("cost_per_resolution_usd")) or "–")] if m.get("cases") else []
    grads = [("#6366f1", "#8b5cf6"), ("#10b981", "#059669"), ("#f59e0b", "#ea580c"), ("#ec4899", "#db2777"),
             ("#0ea5e9", "#0284c7"), ("#8b5cf6", "#7c3aed"), ("#14b8a6", "#0d9488"), ("#f43f5e", "#e11d48")]
    t = "".join(f"<div class='card tile' style='--c1:{c1};--c2:{c2}'><div class='v'>{e(str(v))}</div><div class='l'>{e(l)}</div></div>"
                for (l, v), (c1, c2) in zip(tiles, grads))
    return page("Overview", f"<div class='tiles'>{t}</div><h2>Waiting for review</h2>"
                + cases_table(service.list_cases("awaiting_human")) + "<h2>Recent cases</h2>"
                + cases_table(service.list_cases()[:15]), user)


@app.get("/queue", response_class=HTMLResponse)
def queue(user: dict = Depends(page_user)):
    return page("Review queue", "<h2>Escalated cases waiting for a decision</h2>"
                + cases_table(service.list_cases("awaiting_human")), user)


@app.get("/cases", response_class=HTMLResponse)
def all_cases(user: dict = Depends(page_user)):
    return page("All cases", "<h2>All cases</h2>" + cases_table(service.list_cases()), user)


def _fmt(k: str, v) -> str:
    if k == "action" and v:
        return act(v)
    if k in ("amount", "total", "refundable_balance", "lifetime_value", "shipping_fee") and isinstance(v, (int, float)):
        return f"<b>{money(v)}</b>"
    if k == "confidence" and isinstance(v, (int, float)):
        return f"<b>{v:.0%}</b><div class='meter' style='max-width:160px'><i style='width:{int(v*100)}%;background:linear-gradient(90deg,#a5b4fc,#4f46e5)'></i></div>"
    if isinstance(v, bool):
        return act("full_refund").replace("full refund", "yes") if v else act("deny").replace("deny", "no")
    return e(json.dumps(v, default=str) if isinstance(v, (list, dict)) else str(v))


def _kv(d: dict | None, keys: list[str]) -> str:
    if not d:
        return "<span class='muted'>not collected</span>"
    return "<table class='tl'>" + "".join(
        f"<tr><td class='muted'>{e(k)}</td><td>{_fmt(k, d.get(k))}</td></tr>"
        for k in keys if k in d) + "</table>"


@app.get("/cases/{case_id}", response_class=HTMLResponse)
def case_detail(case_id: str, user: dict = Depends(page_user)):
    c = service.get_case(case_id)
    if not c:
        raise HTTPException(404)
    st = c["state"]
    ev, rec, pol = st.get("evidence") or {}, st.get("recommendation") or {}, st.get("policy") or {}
    reasons = "".join(f"<li>{e(r)}</li>" for r in c["escalation_reasons"])
    decide = ""
    if c["status"] == "awaiting_human" and not auth.can(user, "decide"):
        decide = ("<h2 style='--c:var(--amber)'>Decision</h2><div class='card muted'>Your role "
                  f"(<b>{e(user['role'])}</b>) can view this case but not decide it. A reviewer or lead must sign in.</div>")
    elif c["status"] == "awaiting_human":
        default_amt = rec.get("amount") or pol.get("amount") or 0
        limit_note = ("" if auth.can(user, "decide_any_amount") else
                      f"<div class='muted' style='width:100%'>As a reviewer you can approve up to {money(auth.REVIEWER_LIMIT)}; "
                      "larger refunds need a lead.</div>")
        decide = f"""<h2 style='--c:var(--amber)'>Decision</h2><div class='card accent' style='--c:var(--amber)'><form class='decide' method='post' action='/cases/{e(case_id)}/decision'>
{limit_note}<div class='muted'>Signed in as <b>{e(user['username'])}</b></div>
<label>Refund amount<input name='amount' type='number' step='0.01' min='0' value='{default_amt}'></label>
<label style='flex:1'>Note<input name='note' placeholder='reason for the decision'></label>
<button class='approve' name='decision' value='approve'>Approve refund</button>
<button class='reject' name='decision' value='reject'>Reject</button></form></div>"""
    timeline = "".join(
        f"<tr><td class='muted'>{e(x['ts'][11:19])}</td><td><span class='ev ev-{e(x['type'])}'>{e(x['type'].replace('_', ' '))}</span></td><td>{e(x['node'])}</td>"
        f"<td><pre>{e(json.dumps({k: v for k, v in x['payload'].items() if k != 'result'}, default=str)[:400])}</pre></td></tr>"
        for x in events_for(case_id))
    order = ev.get("order") or {}
    fr = ev.get("fraud")
    fraud_html = (f"<span class='score lvl-{e(fr['level'])}'>{fr['score']:.2f} · {e(fr['level'])} risk</span>"
                  f"<div class='meter'><i style='width:{int(fr['score']*100)}%'></i></div>"
                  + "".join(f"<div class='muted' style='margin-top:6px'>• {e(sig)}</div>" for sig in fr["signals"])
                  ) if fr else "<span class='muted'>not collected</span>"
    body = f"""<h2>{e(case_id)} {pill(c['status'])}</h2>
<div class='card'><div class='muted'>Customer {e(c['customer_id'])} wrote:</div><div class='msg'>{e(c['message'])}</div>
{('<b>Why this was escalated</b><ul class="reasons">' + reasons + '</ul>') if reasons else ''}</div>
{decide}
<div class='grid2'><div><h2 style='--c:var(--indigo)'>Agent recommendation</h2><div class='card accent' style='--c:var(--indigo)'>{_kv(rec, ['action','amount','confidence','policy_clauses','rationale','customer_reply'])}</div>
<h2 style='--c:var(--violet)'>Policy engine</h2><div class='card accent' style='--c:var(--violet)'>{_kv(pol, ['action','amount','eligible','clauses','reason','refundable_balance'])}</div></div>
<div><h2 style='--c:var(--sky)'>Order</h2><div class='card accent' style='--c:var(--sky)'>{_kv(order, ['order_id','customer_id','status','carrier_status','total','shipping_fee','days_since_delivery','already_refunded','items'])}</div>
<h2 style='--c:var(--teal)'>Customer</h2><div class='card accent' style='--c:var(--teal)'>{_kv(ev.get('customer'), ['name','tier','account_age_days','order_count','lifetime_value','refunds_last_90_days','chargebacks'])}</div>
<h2 style='--c:var(--red)'>Fraud check</h2><div class='card accent' style='--c:var(--red)'>{fraud_html}</div></div></div>
<h2 style='--c:var(--green)'>Outcome</h2><div class='card accent' style='--c:var(--green)'>{_kv(st.get('outcome'), ['status','action','amount','refund_id','resolved_by','error'])}</div>
<h2 style='--c:var(--pink)'>Audit trail</h2><div class='tablewrap'><table class='tl'>{timeline}</table></div>"""
    return page(case_id, body, user)


@app.post("/cases/{case_id}/decision")
def decide_form(case_id: str, decision: str = Form(...), note: str = Form(""),
                amount: float | None = Form(None), user: dict = Depends(page_user)):
    _decide(case_id, decision, user, note, amount)
    return RedirectResponse(f"/cases/{case_id}", status_code=303)


def _decide(case_id: str, decision: str, user: dict, note: str, amount: float | None) -> dict:
    require(user, "decide")
    if decision not in ("approve", "reject"):
        raise HTTPException(422, "decision must be approve or reject")
    c = service.get_case(case_id)
    if not c:
        raise HTTPException(404)
    if decision == "approve":
        rec = (c["state"].get("recommendation") or {})
        amt = amount if amount is not None else (rec.get("amount") or (c["state"].get("policy") or {}).get("amount") or 0)
        if not auth.can_approve_amount(user, float(amt)):
            raise HTTPException(403, f"refunds above {money(auth.REVIEWER_LIMIT)} need a lead")
    try:
        return service.resume_case(case_id, decision, user["username"], note,
                                   amount if decision == "approve" else None)
    except ValueError as ex:
        raise HTTPException(409, str(ex))


@app.get("/new", response_class=HTMLResponse)
def new_form(user: dict = Depends(page_user)):
    require(user, "submit")
    custs = db.rows("SELECT customer_id, name FROM customers ORDER BY customer_id")
    opts = "".join(f"<option value='{e(c['customer_id'])}'>{e(c['customer_id'])} · {e(c['name'])}</option>" for c in custs)
    examples = ""
    if settings.demo:
        examples = ("<div class='examples'><span class='muted' style='align-self:center'>Try an example:</span>" + "".join(
            f"<button type='button' data-customer='{e(c)}' data-message='{e(m)}' onclick='useExample(this)'>{e(label)}</button>"
            for label, c, m in demo.EXAMPLES) + "</div>")
    return page("New request", f"""<h2>Submit a refund request</h2><div class='card'>{examples}<form method='post' action='/new' class='decide' onsubmit="startWorking()">
<label>Customer<select name='customer_id'>{opts}</select></label>
<label style='flex:1'>Message<textarea name='message' rows='3' style='width:100%' required
placeholder='My order ORD-1001 arrived broken, can I get a refund?'></textarea></label>
<button class='primary'>Run agent</button></form></div>
<div id='working'><div class='box'><div class='spin'></div><b>The agent is investigating…</b>
<div class='steps'><span>Reading the request</span><span>Looking up the order</span><span>Checking customer history</span>
<span>Running the fraud check</span><span>Searching the refund policy</span><span>Deciding</span></div></div></div>
<script>function useExample(b){{const f=document.querySelector('form.decide');
f.customer_id.value=b.dataset.customer;f.message.value=b.dataset.message;}}
function startWorking(){{document.getElementById('working').classList.add('on');
const s=[...document.querySelectorAll('#working .steps span')];let i=0;s[0].classList.add('now');
setInterval(()=>{{if(i<s.length-1){{s[i].classList.replace('now','done');i++;s[i].classList.add('now');}}}},2200);}}</script>""", user)


def _start(customer_id: str, message: str, user: dict) -> dict:
    require(user, "submit")
    if settings.demo:
        if len(message) > demo.MAX_MESSAGE:
            raise HTTPException(422, f"keep the message under {demo.MAX_MESSAGE} characters")
        if db.row("SELECT COUNT(*) AS n FROM cases")["n"] >= demo.MAX_CASES:
            raise HTTPException(429, f"this demo stops at {demo.MAX_CASES} cases per visitor")
    return service.start_case(customer_id, message)


@app.post("/new")
def new_submit(customer_id: str = Form(...), message: str = Form(...), user: dict = Depends(page_user)):
    c = _start(customer_id, message, user)
    return RedirectResponse(f"/cases/{c['case_id']}", status_code=303)


# ---------------- JSON API ----------------
class NewCase(BaseModel):
    customer_id: str
    message: str


class Decision(BaseModel):
    decision: str
    note: str = ""
    amount: float | None = None


@app.get("/api/cases")
def api_cases(status: str | None = None, user: dict = Depends(api_user)):
    return service.list_cases(status)


@app.get("/api/cases/{case_id}")
def api_case(case_id: str, user: dict = Depends(api_user)):
    c = service.get_case(case_id)
    if not c:
        raise HTTPException(404)
    c["events"] = events_for(case_id)
    return c


@app.post("/api/cases")
def api_new(body: NewCase, user: dict = Depends(api_user)):
    return _start(body.customer_id, body.message, user)


@app.post("/api/cases/{case_id}/decision")
def api_decide(case_id: str, body: Decision, user: dict = Depends(api_user)):
    return _decide(case_id, body.decision, user, body.note, body.amount)


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/api/metrics")
def api_metrics(user: dict = Depends(api_user)):
    return metrics.compute()
