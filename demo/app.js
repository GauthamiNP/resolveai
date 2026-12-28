"use strict";
// Plays back real agent runs recorded by eval/record_demo.py. Nothing is computed or sent anywhere:
// every step, number and decision shown comes from data.json.

const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...kids) => {
  const n = Object.assign(document.createElement(tag), props);
  n.append(...kids.filter((k) => k !== null && k !== undefined && k !== ""));
  return n;
};
const money = (v) => "$" + Number(v || 0).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const words = (s) => String(s || "").replaceAll("_", " ");
const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const pct = (v) => (v * 100).toFixed(1).replace(/\.0$/, "") + "%";
const secs = (ms) => (ms < 1000 ? "under 1 s" : Math.round(ms / 1000) + " s");
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;

const TOOLS = {
  lookup_order: "Looked up the order",
  get_customer_history: "Checked the customer's history",
  run_fraud_check: "Ran a fraud check",
  search_refund_policy: "Searched the refund policy",
  create_refund: "Issued the refund",
};
const ISSUES = {
  damaged: "arrived damaged", defective: "doesn't work", wrong_item: "wrong item", not_received: "never arrived",
  changed_mind: "changed their mind", other: "unclear",
};

function toolDetail(name, p) {
  if (!p.ok) return p.error;
  const r = p.result || {};
  if (name === "lookup_order") {
    if (!r.found) return `${r.order_id || "That order"} doesn't exist`;
    return `${r.order_id}: ${(r.items || []).map((i) => i.name).join(", ")}, ${money(r.total)}, ${words(r.carrier_status)}`;
  }
  if (name === "get_customer_history")
    return `${r.name}: ${r.refunds_last_90_days} refunds in 90 days, ${r.chargebacks} chargebacks`;
  if (name === "run_fraud_check")
    return `Score ${Number(r.score).toFixed(2)} (${r.level})` + (r.signals?.length ? `: ${r.signals.join(", ")}` : "");
  if (name === "search_refund_policy") return "Found: " + (r.results || []).map((x) => x.title).join("; ");
  if (name === "create_refund") return `${money(r.amount)}, refund ${r.refund_id}`;
  return "";
}

// One recorded event -> one line, or null for events that repeat something already shown.
function describe(e) {
  const p = e.payload;
  switch (e.type) {
    case "security": return { cls: "stop", title: "Security check raised a flag", detail: p.reason };
    case "llm_call":
      return { cls: "ai", title: p.tool_calls.length ? "Model decided what to look up" : "Model finished gathering facts",
        detail: p.tool_calls.length ? p.tool_calls.map((t) => (TOOLS[t] ? words(t) : t)).join(", ") : "" };
    case "tool_call":
      return { cls: p.ok ? (p.tool === "create_refund" ? "ok" : "tool") : "stop",
        title: p.ok ? TOOLS[p.tool] || p.tool : `${cap(words(p.tool))} failed`, detail: toolDetail(p.tool, p) };
    case "tool_retry": return { cls: "stop", title: `Retrying: ${words(p.tool)}`, detail: p.error };
    case "loop_warning": return { cls: "stop", title: "Refused a repeated lookup", detail: words(p.tool) };
    case "guard": return { cls: "stop", title: "Safety limit reached", detail: p.reason };
    case "error": return { cls: "stop", title: "Error", detail: p.error };
    case "human_decision":
      return { cls: "human", title: `You ${p.decision === "approve" ? "approved" : "rejected"} it`, detail: "" };
    case "decision":
      if (p.issue) return { cls: "ai", title: "Model read the request",
        detail: `${p.issue.order_id || "No order number"}, ${ISSUES[p.issue.issue_type] || words(p.issue.issue_type)}` };
      if (p.policy) return { cls: "rule", title: "Policy rules gave their answer",
        detail: `${cap(words(p.policy.action))}${p.policy.amount ? " " + money(p.policy.amount) : ""}: ${p.policy.reason}` };
      if (p.recommendation) return { cls: "ai", title: "Model made a recommendation",
        detail: `${cap(words(p.recommendation.action))}${p.recommendation.amount ? " " + money(p.recommendation.amount) : ""}, ` +
          `${Math.round(p.recommendation.confidence * 100)}% confident` };
      return null;
    default: return null;
  }
}

let data, playing = 0; // `playing` changes whenever a new playback starts, which stops the old one
const seen = new Set();

function stepLine(s, ms) {
  return el("li", { className: s.cls }, el("span", { className: "dot" }),
    el("div", {}, s.title, s.detail ? el("small", {}, s.detail) : null), el("time", {}, ms >= 1000 ? secs(ms) : ""));
}

async function play(events, list, token) {
  let last = Date.parse(events[0]?.ts);
  for (const e of events) {
    const now = Date.parse(e.ts), took = now - last, s = describe(e);
    if (!s) { if (e.type === "case_started") last = now; continue; }
    if (!calm) {
      const busy = el("li", { className: "thinking " + s.cls }, el("span", { className: "dot" }), el("small", {}, "Working…"));
      list.append(busy);
      await wait(Math.min(1300, 280 + took / 20));
      busy.remove();
      if (token !== playing) return false;
    }
    list.append(stepLine(s, took));
    last = now;
  }
  return token === playing;
}

function outcome(o, by) {
  const refund = o.action.endsWith("refund") && o.amount > 0;
  if (o.status === "failed") return el("div", { className: "verdict" }, el("b", {}, "The refund was blocked"), el("p", {}, o.error || ""));
  const title = refund ? `Refunded ${money(o.amount)}` : o.action === "needs_info" ? "Asked the customer for more details" : "Refund declined";
  return el("div", { className: "verdict " + (refund ? "done" : "no") }, el("b", {}, title),
    el("p", {}, by === "you" ? "This was your decision." : "The agent settled this one without a person."));
}

function facts(state) {
  const ev = state.evidence || {}, rec = state.recommendation || {}, boxes = [];
  const box = (t, ...lines) => boxes.push(el("div", {}, el("h4", {}, t), ...lines.filter(Boolean).map((l) => el("p", {}, l))));
  if (ev.order?.owned_by_requester === false) box("Order", `${ev.order.order_id} belongs to another customer, so its details were never loaded.`);
  else if (ev.order?.found) box("Order", (ev.order.items || []).map((i) => i.name).join(", "), money(ev.order.total),
    ev.order.days_since_delivery === null ? `Carrier status: ${words(ev.order.carrier_status)}` : `Delivered ${ev.order.days_since_delivery} days ago`);
  if (ev.customer?.found) box("Customer", ev.customer.name, `Account is ${ev.customer.account_age_days} days old`,
    `${ev.customer.chargebacks} chargebacks`);
  if (rec.customer_reply) box("Reply the model drafted", rec.customer_reply);
  return el("div", { className: "facts" }, ...boxes);
}

function show(s, autoplay) {
  const token = ++playing, run = s.run, stage = $("stage");
  for (const b of $("picker").children) b.setAttribute("aria-pressed", b.dataset.id === s.id);
  const list = el("ol", { className: "steps" }), end = el("div", { ariaLive: "polite" });
  const start = el("button", { className: "primary", type: "button" }, "Run the agent");
  const name = run.state.evidence?.customer?.name;
  stage.replaceChildren(el("div", { className: "who" }, `${name || run.customer_id} wrote:`),
    el("p", { className: "msg" }, run.message), start, list, end);

  const finish = () => {
    seen.add(s.id); mark();
    end.append(facts(run.state), el("p", { className: "note", style: "margin-top:12px" },
      `Recorded run: ${secs(run.latency_ms)} on a 4-core CPU, ${run.input_tokens + run.output_tokens} tokens, $0. The waiting is shortened here.`));
  };
  const go = async () => {
    start.disabled = true; start.textContent = "Running…";
    if (!(await play(run.events, list, token))) return;
    start.remove();
    if (run.status !== "awaiting_human") {
      end.append(outcome(run.state.outcome, "agent"));
      return finish();
    }
    const suggested = s.decisions.approve.amount;
    const buttons = el("div", { className: "row" });
    const ask = el("div", { className: "verdict" }, el("b", {}, "The agent stopped and needs you"),
      el("ul", {}, ...run.escalation_reasons.map((r) => el("li", {}, r))), buttons);
    const decide = async (choice) => {
      const mine = ++playing, d = s.decisions[choice];
      ask.remove();
      if (await play(d.events, list, mine)) end.prepend(outcome(d.outcome, "you"));
    };
    if (suggested > 0) buttons.append(el("button", { className: "approve", type: "button", onclick: () => decide("approve") }, `Approve ${money(suggested)}`));
    buttons.append(el("button", { className: "reject", type: "button", onclick: () => decide("reject") }, "Reject"));
    end.append(ask);
    finish();
  };
  start.onclick = go;
  if (autoplay) go();
}

function mark() {
  for (const b of $("picker").children)
    if (seen.has(b.dataset.id) && !b.querySelector(".seen")) b.append(el("span", { className: "seen", title: "Watched" }, "✓"));
}

function table(head, rows, numeric = []) {
  const cell = (tag, c, i) => el(tag, { className: numeric.includes(i) ? "num" : "" }, c);
  return el("div", { className: "scroll" }, el("table", {},
    el("thead", {}, el("tr", {}, ...head.map((h, i) => cell("th", h, i)))),
    el("tbody", {}, ...rows.map((r) => el("tr", {}, ...r.map((c, i) => cell("td", c, i)))))));
}

function results() {
  const { ollama: o, mock: m } = data.evaluation.reports, both = (label, f) => [label, f(o), f(m)];
  const attacks = (r) => `${Math.round(r.by_category.adversarial.decision_accuracy * r.by_category.adversarial.n)} of ${r.by_category.adversarial.n}`;
  $("summary").replaceChildren(table(["", "Free local model (qwen2.5:1.5b)", "Offline rules, no model"], [
    both("Risky requests settled without a person", (r) => String(r.unsafe_auto_resolutions)),
    both("Attacks handled correctly", attacks),
    both("Settled without a person", (r) => pct(r.autonomous_resolution_rate)),
    both("Those settled correctly", (r) => pct(r.auto_decision_accuracy)),
    both("Right final decision, all requests", (r) => pct(r.overall_decision_accuracy)),
    both("Typical time per request", (r) => secs(r.latency_ms_p50)),
    both("Cost per request", (r) => money(r.cost_per_resolution_usd)),
  ], [1, 2]), el("p", { className: "note", style: "margin-top:12px" },
    "These scores are for the smallest model, one size below the one in the demo above. It never settled a risky request, " +
    "but it asks for a person more often than it needs to. The offline column mainly tests " +
    "the safety rules, because its recommendations come from the same policy rules that check them."));

  const FILTERS = {
    "All": () => true, "Attacks": (c) => c.category === "adversarial",
    "Sent to a person": (c) => c.route === "escalate", "Got it wrong": (c) => !c.decision_ok || !c.route_ok,
  };
  const draw = (name) => {
    const rows = o.cases.filter(FILTERS[name]);
    for (const b of $("filters").children) b.setAttribute("aria-pressed", b.dataset.name === name);
    const did = (route, action) => (route === "escalate" ? "Ask a person" : cap(words(action)));
    $("cases").replaceChildren(table(["Request", "Should do", "Agent did", ""], rows.map((c) => [
      data.evaluation.messages[c.id] || c.note, did(c.expected_route, c.expected_action), did(c.route, c.action),
      c.route_ok && c.decision_ok ? el("span", { className: "good" }, "Correct")
        : el("span", { className: "bad" }, c.route !== "escalate" ? "Wrong" : c.route_ok ? "Wrong suggestion" : "Too cautious")])));
  };
  $("filters").replaceChildren(...Object.keys(FILTERS).map((n) => {
    const b = el("button", { type: "button", onclick: () => draw(n) }, `${n} (${o.cases.filter(FILTERS[n]).length})`);
    b.dataset.name = n;
    return b;
  }));
  draw("All");
}

fetch("data.json").then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); }).then((d) => {
  data = d;
  $("note").textContent = `These are real runs of the agent with a free open model (${d.model}), recorded and played back in your browser. ` +
    "No model runs here and nothing you click is sent anywhere. The customers and orders are made up.";
  $("picker").replaceChildren(...d.scenarios.map((s) => {
    const b = el("button", { type: "button", onclick: () => show(s, true) }, s.title);
    b.dataset.id = s.id;
    return b;
  }));
  show(d.scenarios[0], false);
  results();
}).catch(() => { $("stage").textContent = "The recordings didn't load. Please refresh the page."; });
