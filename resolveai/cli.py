"""Command line entry point.

  python -m resolveai.cli seed
  python -m resolveai.cli run CUST-001 "My headphones ORD-1001 arrived cracked"
  python -m resolveai.cli queue
  python -m resolveai.cli decide CASE-XXXX approve --reviewer dana [--amount 50]
  python -m resolveai.cli graph        # print the workflow as a Mermaid diagram
"""
from __future__ import annotations

import argparse
import json

from . import service
from .seed import seed


def main() -> None:
    ap = argparse.ArgumentParser(prog="resolveai")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("seed")
    r = sub.add_parser("run"); r.add_argument("customer_id"); r.add_argument("message")
    r.add_argument("--llm", choices=["auto", "mock", "ollama", "claude"], default=None)
    sub.add_parser("queue")
    d = sub.add_parser("decide"); d.add_argument("case_id"); d.add_argument("decision", choices=["approve", "reject"])
    d.add_argument("--reviewer", required=True); d.add_argument("--note", default=""); d.add_argument("--amount", type=float)
    sub.add_parser("graph")
    a = ap.parse_args()

    if a.cmd == "seed":
        seed(); print("seeded")
    elif a.cmd == "run":
        c = service.start_case(a.customer_id, a.message, backend=a.llm)
        print(json.dumps({k: c[k] for k in ("case_id", "status", "route", "action", "amount", "escalation_reasons",
                                            "steps", "tool_calls", "cost_usd")}, indent=2))
    elif a.cmd == "queue":
        for c in service.list_cases("awaiting_human"):
            print(c["case_id"], c["customer_id"], "|", c["message"][:60], "|", "; ".join(c["escalation_reasons"]))
    elif a.cmd == "decide":
        c = service.resume_case(a.case_id, a.decision, a.reviewer, a.note, a.amount)
        print(json.dumps({k: c[k] for k in ("case_id", "status", "action", "amount")}, indent=2))
    elif a.cmd == "graph":
        g, _ = service.graph_for("mock")
        print(g.get_graph().draw_mermaid())


if __name__ == "__main__":
    main()
