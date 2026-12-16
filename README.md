<div align="center">

# 🤖 ResolveAI

### An autonomous refund-resolution agent that keeps a human in the loop

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-state%20machine-1C3C3C?logo=langchain&logoColor=white)
![Claude](https://img.shields.io/badge/Claude-Opus%205.5-D97757?logo=anthropic&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-dashboard-009688?logo=fastapi&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-checkpoints%20%26%20audit-003B57?logo=sqlite&logoColor=white)
![Tests](https://img.shields.io/badge/tests-13%20passing-brightgreen)
![Escalation accuracy](https://img.shields.io/badge/escalation%20accuracy-100%25-8b5cf6)

<img src="docs/dashboard-overview.png" alt="ResolveAI dashboard" width="880">

</div>

ResolveAI investigates customer refund requests, resolves the clear ones on its own, and sends risky ones to a person for a decision. It is a LangGraph state machine. Claude Opus 5.5 does the reasoning, and a deterministic rules engine has the final say on what can be automated.

```mermaid
flowchart LR
    A([📨 Request]) --> B[🔎 identify_problem]
    B --> C[🧠 agent]
    C <-->|tool calls| D[🛠️ tools]
    C --> E[📋 ensure_evidence]
    D --> E
    E --> F[📜 check_policy]
    F --> G[💡 recommend]
    G --> H{⚖️ route}
    H -->|safe| I[💸 execute]
    H -->|risky| J[🧑‍💼 human_review]
    J -->|approve / reject| I
    I --> K([✅ finalize])
    classDef ai fill:#ede9fe,stroke:#7c3aed,color:#3b0764
    classDef tool fill:#e0f2fe,stroke:#0284c7,color:#0c4a6e
    classDef rule fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef human fill:#fce7f3,stroke:#db2777,color:#831843
    classDef done fill:#dcfce7,stroke:#16a34a,color:#14532d
    class B,C,G ai
    class D,E,I tool
    class F,H rule
    class J human
    class A,K done
```

## ✨ What's inside

| Brief requirement | Where it lives |
|---|---|
| Tools: order lookup, policy search, customer history, fraud check, refund creation | `resolveai/tools.py` |
| State-machine / graph workflow (LangGraph) | `resolveai/graph.py` |
| Multi-step reasoning: identify → gather evidence → check policy → recommend → execute/escalate | graph nodes of the same names |
| Short-term state | `CaseState` in `graph.py`, checkpointed to SQLite per case (`thread_id = case_id`), so an escalated case can wait for hours and resume with everything it collected |
| Auto-resolution vs. escalation rules | `resolveai/rules.py` (`decide_route`); thresholds in `resolveai/config.py` |
| Retry limits and loop detection | `ToolExecutor` (retries with backoff), the `tools` node (identical-call detection), the `agent` node (step and tool-call caps) |
| Logs of every tool call, decision, escalation and outcome | `resolveai/audit.py` → `events` table + `data/events.jsonl` |
| Operator dashboard to approve or reject escalations | `resolveai/dashboard/app.py` (FastAPI) |
| Evaluation | `eval/run_eval.py` + 28 labelled cases in `eval/cases.json` |

## 🚀 Quick start

```bash
pip install -r requirements.txt
python -m resolveai.seed                      # mock store: 8 customers, 20 orders, refund policy
uvicorn resolveai.dashboard.app:app --reload  # open http://127.0.0.1:8000
```

Use **New request** to submit a customer message, then **Review queue** to approve or reject what the agent escalated. The CLI does the same:

```bash
python -m resolveai.cli run CUST-002 "ORD-1004: the phone screen was shattered"
python -m resolveai.cli queue
python -m resolveai.cli decide CASE-XXXXXXXX approve --reviewer dana
```

### 🧠 Using Claude

Without credentials the app runs a deterministic offline reasoner (`MockReasoner`), so everything works out of the box. To use Claude Opus 5.5:

```bash
ant auth login   # or: export ANTHROPIC_API_KEY=...
export RESOLVEAI_LLM=claude
```

The Claude backend (`resolveai/llm.py`) uses:
- `claude-opus-5-5` with adaptive thinking. Effort is `low` for classification and `medium` for the evidence loop and the recommendation.
- strict tool schemas, and structured JSON outputs (`output_config.format`) for the problem classification and the recommendation.
- server-side refusal fallbacks (`fallbacks: "default"`). A refusal that still happens escalates the case to a person.
- token usage tracking, priced at $4 / $20 per million input / output tokens.

## 🔄 How a case flows

1. **identify_problem**: extract the order id and classify the issue (damaged, defective, wrong_item, not_received, changed_mind, other).
2. **agent ⇄ tools**: Claude calls the four read-only tools, in parallel where it can, until it has enough evidence. Everything it learns goes into `state.evidence`.
3. **ensure_evidence**: if the model skipped a required lookup, the workflow fetches it directly, so no decision rests on missing facts.
4. **check_policy**: a deterministic engine reads the written policy (`data/refund_policy.md`) against the order: return windows, final-sale items, gift cards, digital goods, lost parcels, and shipping refunds.
5. **recommend**: Claude proposes an action, an amount, the policy clauses, a reply to the customer and a confidence score.
6. **route**: the rules decide whether the case is automated or escalated (below).
7. **execute**: issues the refund through `create_refund`, or records a deny / needs-info outcome. `create_refund` is never exposed to the model, and it enforces its own hard limits: refundable balance, auto-limit unless a person approved, and idempotency per case.
8. **human_review**: a LangGraph `interrupt()` that pauses the case until an operator decides in the dashboard.

### 🚦 Escalation rules (`rules.py`)

A case is resolved automatically only if **none** of these apply:

- a workflow guard tripped: step limit, tool-call limit, loop detected, required evidence unavailable, or a model error or refusal
- the order doesn't belong to the customer asking
- the policy needs an investigation (for example, the carrier says delivered but the customer says not received)
- the refund is over **$250**
- the fraud score is **≥ 0.6** (new account, address mismatch, chargebacks, refund velocity, high value)
- the customer has had **3 or more refunds in 90 days**, or has prior chargebacks (refunds only)
- the model's confidence is **below 0.7**, or the issue couldn't be classified
- the model's action or amount **disagrees with the policy engine**

Asking the customer for a missing order number (`needs_info`) is always automated, because no money moves.

### 🛡️ Guards against runaway agents

| Guard | Default | Effect |
|---|---|---|
| `max_agent_steps` | 8 LLM turns | stop gathering, escalate |
| `max_tool_calls` | 12 per case | stop gathering, escalate |
| `max_tool_retries` | 2 retries per call, exponential backoff | then the call is reported as failed |
| `max_duplicate_calls` | 1 repeat of an identical call | the repeat is refused with an error result; a further repeat trips the loop guard |
| LangGraph `recursion_limit` | 60 | hard backstop |

## 📊 Evaluation

```bash
python eval/run_eval.py                    # offline mock reasoner
python eval/run_eval.py --fault-rate 0.15  # inject 15% transient tool failures
python eval/run_eval.py --llm claude       # real model (costs money; 28 cases)
```

Reports are written to `eval/results/report_<backend>_fault<N>.{md,json}`. Metrics:

- **autonomous resolution rate**: share of cases closed with no person involved
- **escalation accuracy, precision, recall and F1**: escalation counts as the positive class. `unsafe_auto_resolutions` counts cases that should have gone to a person but didn't.
- **decision accuracy**: correct action and amount, for auto-resolved cases and for all cases
- **tool-call success rate** (after retries), first-attempt success, and the number of retries
- **average steps and tool calls per case**
- **decision latency** p50 and p95, measured from case start to the routing decision (excludes time spent waiting for a person)
- **cost** in total and per resolution

Offline results (mock reasoner):

| Metric | No faults | 15% tool faults |
|---|---|---|
| Autonomous resolution rate | 64.3% | 60.7% |
| Escalation accuracy | 100% | 96.4% |
| Unsafe auto-resolutions | 0 | 0 |
| Overall decision accuracy | 96.4% | 92.9% |
| Tool-call success (after retries) | 100% | 99.2% |
| Avg tool calls per case | 3.9 | 3.9 |

The mock reasoner's recommendations come from the same policy engine the rules check against. So these numbers test the plumbing, the guards and the routing rules, **not the model's judgment**. Run `--llm claude` for real model quality, latency and cost. With faults injected, the one extra escalation is a case whose tool kept failing after retries. It was parked for a person instead of being guessed.

## ✅ Tests

```bash
python -m pytest -q
```

13 tests cover: auto-resolution, escalation then approval or rejection, double-resume protection, refund hard limits and idempotency, policy rules, loop detection, the step limit, retries, ownership checks, the dashboard flow, and the Claude backend run against a fake Messages endpoint. That last test checks the request settings, parallel tool results, thinking blocks passed back unchanged, and that a refusal escalates.

## 🗂️ Project layout

```
resolveai/
  config.py      thresholds, limits, model settings
  seed.py        mock store (customers, orders, past refunds)
  tools.py       5 tools + ToolExecutor (retry, fault injection, logging)
  rules.py       policy engine + auto/escalate rules
  llm.py         ClaudeReasoner (Anthropic SDK) and MockReasoner
  graph.py       LangGraph workflow
  service.py     start / resume / list cases (SQLite checkpointer)
  audit.py       event log
  metrics.py     operational metrics
  dashboard/app.py   operator UI + JSON API
  cli.py
data/refund_policy.md
eval/cases.json, eval/run_eval.py, eval/results/
tests/
```

## 🏭 Production notes

- Replace the mock store and the keyword policy search with real order, CRM and fraud APIs and a vector index. The tool signatures can stay the same.
- Add authentication to the dashboard and record the signed-in reviewer instead of a typed name.
- Make the auto-refund limit and the fraud threshold per-tier, and tune them from the escalation precision and recall in the eval.

## 📸 Screenshots

**Overview.** Live metrics, the review queue and recent cases.

![Overview](docs/dashboard-overview.png)

**Review queue.** Every escalated case, with the reason it was escalated.

![Review queue](docs/dashboard-queue.png)

**Escalated case.** The operator sees the evidence, the agent's recommendation and the policy reading, then approves (optionally changing the amount) or rejects.

![Escalated case](docs/dashboard-case.png)

**Auto-resolved case.** The full audit trail: every LLM turn, tool call, decision and the refund that was issued.

![Auto-resolved case with audit trail](docs/dashboard-resolved.png)

**New request.** Submit a customer message and the agent runs immediately.

![New request](docs/dashboard-new.png)
