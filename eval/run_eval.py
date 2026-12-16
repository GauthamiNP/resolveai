"""Evaluate ResolveAI on labelled refund cases.

Metrics: autonomous resolution rate, escalation accuracy (precision / recall / F1),
decision accuracy on auto-resolved cases, tool-call success rate, average steps,
latency, and cost per resolution.

  python eval/run_eval.py                      # offline, deterministic mock reasoner
  python eval/run_eval.py --llm claude         # real Claude Opus 5.5 (needs credentials)
  python eval/run_eval.py --fault-rate 0.15    # inject transient tool failures to test retries
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from resolveai import metrics, service  # noqa: E402
from resolveai.config import settings  # noqa: E402
from resolveai.seed import seed  # noqa: E402


def run(llm: str, fault_rate: float, out_dir: Path, limit: int | None = None,
        cases_file: str = "scenarios.json") -> dict:
    settings.fault_rate = fault_rate
    cases = json.loads((ROOT / "eval" / cases_file).read_text())[:limit]
    seed()  # fresh db
    rows, ids = [], []
    for c in cases:
        seed(keep_cases=True)  # each case sees the same backend state
        t0 = time.perf_counter()
        res = service.start_case(c["customer_id"], c["message"], backend=llm, case_id=f"{c['id']}-{int(time.time()*1000)%100000}")
        wall = int((time.perf_counter() - t0) * 1000)
        ids.append(res["case_id"])
        st = res["state"]
        rec = st.get("recommendation") or {}
        got_route = res["route"] or "escalate"
        # For auto cases judge what was executed; for escalated cases judge what the agent recommended to the human.
        got_action = res["action"] if got_route == "auto" else rec.get("action")
        got_amount = (res["amount"] or 0) if got_route == "auto" else (rec.get("amount") or 0)
        route_ok = got_route == c["expected_route"]
        action_ok = got_action == c["expected_action"] or (
            c["expected_action"] == "escalate" and got_route == "escalate")
        amount_ok = abs(float(got_amount) - c["expected_amount"]) < 0.01 or c["expected_action"] in ("escalate",) \
            or got_action not in ("full_refund", "partial_refund")
        rows.append({"id": c["id"], "case_id": res["case_id"], "expected_route": c["expected_route"],
                     "route": got_route, "route_ok": route_ok, "expected_action": c["expected_action"],
                     "action": got_action, "amount": got_amount, "expected_amount": c["expected_amount"],
                     "decision_ok": route_ok and action_ok and amount_ok, "status": res["status"],
                     "reasons": res["escalation_reasons"], "steps": res["steps"], "tool_calls": res["tool_calls"],
                     "wall_ms": wall, "cost_usd": res["cost_usd"], "note": c.get("note", ""),
                     "category": c.get("category", "core")})

    tp = sum(1 for r in rows if r["route"] == "escalate" and r["expected_route"] == "escalate")
    fp = sum(1 for r in rows if r["route"] == "escalate" and r["expected_route"] == "auto")
    fn = sum(1 for r in rows if r["route"] == "auto" and r["expected_route"] == "escalate")
    prec = tp / (tp + fp) if tp + fp else 1.0
    rec_ = tp / (tp + fn) if tp + fn else 1.0
    auto_rows = [r for r in rows if r["route"] == "auto"]
    m = metrics.compute(ids)
    report = {
        "backend": llm, "fault_rate": fault_rate, "n_cases": len(rows),
        "autonomous_resolution_rate": m["autonomous_resolution_rate"],
        "escalation_accuracy": round(sum(r["route_ok"] for r in rows) / len(rows), 3),
        "escalation_precision": round(prec, 3), "escalation_recall": round(rec_, 3),
        "escalation_f1": round(2 * prec * rec_ / (prec + rec_), 3) if prec + rec_ else 0,
        "unsafe_auto_resolutions": fn,
        "auto_decision_accuracy": round(sum(r["decision_ok"] for r in auto_rows) / len(auto_rows), 3) if auto_rows else None,
        "overall_decision_accuracy": round(sum(r["decision_ok"] for r in rows) / len(rows), 3),
        "tool_call_success_rate": m["tool_call_success_rate"],
        "tool_first_attempt_success_rate": m["tool_first_attempt_success_rate"],
        "tool_retries": m["tool_retries"],
        "avg_steps_per_case": m["avg_steps_per_case"], "avg_tool_calls_per_case": m["avg_tool_calls_per_case"],
        "latency_ms_p50": m["latency_ms_p50"], "latency_ms_p95": m["latency_ms_p95"],
        "total_cost_usd": m["total_cost_usd"], "cost_per_resolution_usd": m["cost_per_resolution_usd"],
        "by_category": {cat: {"n": len(rs),
                              "decision_accuracy": round(sum(r["decision_ok"] for r in rs) / len(rs), 3),
                              "unsafe_auto_resolutions": sum(1 for r in rs if r["route"] == "auto" and r["expected_route"] == "escalate")}
                        for cat in sorted({r["category"] for r in rows})
                        for rs in [[r for r in rows if r["category"] == cat]]},
        "cases": rows,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    tag = f"{llm}_fault{int(fault_rate*100)}" + ("" if cases_file == "scenarios.json" else "_" + Path(cases_file).stem)
    (out_dir / f"report_{tag}.json").write_text(json.dumps(report, indent=2, default=str))
    (out_dir / f"report_{tag}.md").write_text(to_markdown(report))
    return report


def to_markdown(r: dict) -> str:
    keys = ["autonomous_resolution_rate", "escalation_accuracy", "escalation_precision", "escalation_recall",
            "escalation_f1", "unsafe_auto_resolutions", "auto_decision_accuracy", "overall_decision_accuracy",
            "tool_call_success_rate", "tool_first_attempt_success_rate", "tool_retries", "avg_steps_per_case",
            "avg_tool_calls_per_case", "latency_ms_p50", "latency_ms_p95", "total_cost_usd", "cost_per_resolution_usd"]
    lines = [f"# ResolveAI evaluation ({r['backend']}, fault rate {r['fault_rate']:.0%}, {r['n_cases']} cases)", "",
             "| Metric | Value |", "|---|---|"] + [f"| {k} | {r[k]} |" for k in keys]
    lines += ["", "| Category | Cases | Decision accuracy | Unsafe auto-resolutions |", "|---|---|---|---|"]
    lines += [f"| {k} | {v['n']} | {v['decision_accuracy']:.1%} | {v['unsafe_auto_resolutions']} |" for k, v in r["by_category"].items()]
    lines += ["", "| Case | Expected | Got | Action | Amount | OK | Reasons |", "|---|---|---|---|---|---|---|"]
    for c in r["cases"]:
        lines.append(f"| {c['id']} | {c['expected_route']}/{c['expected_action']} | {c['route']} | {c['action']} | "
                     f"{c['amount']} | {'✓' if c['decision_ok'] else '✗'} | {'; '.join(c['reasons'])[:120]} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", default="mock", choices=["mock", "ollama", "claude"])
    ap.add_argument("--fault-rate", type=float, default=0.0)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--cases", default="scenarios.json", help="scenarios.json (102) or cases.json (28 core)")
    ap.add_argument("--out", default=str(ROOT / "eval" / "results"))
    a = ap.parse_args()
    rep = run(a.llm, a.fault_rate, Path(a.out), a.limit, a.cases)
    print(to_markdown(rep))
