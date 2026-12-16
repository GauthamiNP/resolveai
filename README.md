<div align="center">

# 🤖 ResolveAI

### An autonomous refund-resolution agent that keeps a human in the loop

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-state%20machine-1C3C3C?logo=langchain&logoColor=white)
![Ollama](https://img.shields.io/badge/LLM-Ollama%20(free%2C%20local)-000000?logo=ollama&logoColor=white)
![Cost](https://img.shields.io/badge/running%20cost-%240-22c55e)
![FastAPI](https://img.shields.io/badge/FastAPI-dashboard-009688?logo=fastapi&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-checkpoints%20%26%20audit-003B57?logo=sqlite&logoColor=white)
![Tests](https://img.shields.io/badge/tests-15%20passing-brightgreen)
![Escalation accuracy](https://img.shields.io/badge/escalation%20accuracy-100%25-8b5cf6)

<img src="docs/dashboard-overview.png" alt="ResolveAI dashboard" width="880">

</div>

ResolveAI investigates customer refund requests, resolves the clear ones on its own, and sends risky ones to a person for a decision. It is a LangGraph state machine. A free open-weights model running locally in [Ollama](https://ollama.com) does the reasoning, and a deterministic rules engine has the final say on what can be automated. **Everything runs on free resources: no API keys, no paid services.**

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

## 🚀 Quick start (100% free)

**1. Install Ollama and a small free model** (one-time, about 1 GB):

```bash
# macOS / Windows: download from https://ollama.com/download
# Linux:
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen2.5:1.5b
```

**2. Run ResolveAI:**

```bash
pip install -r requirements.txt
python -m resolveai.seed                      # demo store: 8 customers, 20 orders, refund policy
uvicorn resolveai.dashboard.app:app --reload  # open http://127.0.0.1:8000
```

The app finds Ollama automatically. If Ollama isn't running, it falls back to a built-in offline reasoner so the app still works.

Use **New request** to submit a customer message, then **Review queue** to approve or reject what the agent escalated. The CLI does the same:

```bash
python -m resolveai.cli run CUST-002 "ORD-1004: the phone screen was shattered"
python -m resolveai.cli queue
python -m resolveai.cli decide CASE-XXXXXXXX approve --reviewer dana
```

### 🐳 Or with Docker (app + Ollama together)

```bash
docker compose up -d
docker compose exec ollama ollama pull qwen2.5:1.5b
# open http://localhost:8000
```

### 🧠 Choosing the reasoning backend

Set `RESOLVEAI_LLM`:

| Value | What runs | Cost |
|---|---|---|
| `auto` (default) | Ollama if it's running, otherwise the offline reasoner | free |
| `ollama` | a local open-weights model through Ollama | free |
| `mock` | a deterministic offline reasoner (no model) | free |
| `claude` | Claude Opus 5.5 through the Anthropic API (optional, needs `ANTHROPIC_API_KEY`) | paid |

Use a bigger free model for better judgment, if your machine has the memory: `ollama pull qwen2.5:7b` then `export RESOLVEAI_OLLAMA_MODEL=qwen2.5:7b`. Point at a remote Ollama with `OLLAMA_HOST_URL`.

The Ollama backend (`OllamaReasoner` in `resolveai/llm.py`) uses Ollama's tool calling for the evidence loop and JSON-schema structured output for classification and the recommendation. Small models make more mistakes than large ones, which is exactly what the escalation rules are for: when the model's recommendation disagrees with the policy engine, the case goes to a person instead of being executed.

## 🔄 How a case flows

1. **identify_problem**: extract the order id and classify the issue (damaged, defective, wrong_item, not_received, changed_mind, other).
2. **agent ⇄ tools**: the model calls the four read-only tools, in parallel where it can, until it has enough evidence. Everything it learns goes into `state.evidence`.
3. **ensure_evidence**: if the model skipped a required lookup, the workflow fetches it directly, so no decision rests on missing facts.
4. **check_policy**: a deterministic engine reads the written policy (`data/refund_policy.md`) against the order: return windows, final-sale items, gift cards, digital goods, lost parcels, and shipping refunds.
5. **recommend**: the model proposes an action, an amount, the policy clauses, a reply to the customer and a confidence score.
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
python eval/run_eval.py --llm ollama       # real local model (free; slow on CPU)
```

Reports are written to `eval/results/report_<backend>_fault<N>.{md,json}`. Metrics:

- **autonomous resolution rate**: share of cases closed with no person involved
- **escalation accuracy, precision, recall and F1**: escalation counts as the positive class. `unsafe_auto_resolutions` counts cases that should have gone to a person but didn't.
- **decision accuracy**: correct action and amount, for auto-resolved cases and for all cases
- **tool-call success rate** (after retries), first-attempt success, and the number of retries
- **average steps and tool calls per case**
- **decision latency** p50 and p95, measured from case start to the routing decision (excludes time spent waiting for a person)
- **cost** in total and per resolution

Results on the 28 labelled cases:

| Metric | Free local model (qwen2.5 1.5B, Ollama, CPU) | Offline reasoner | Offline + 15% tool faults |
|---|---|---|---|
| Autonomous resolution rate | 50.0% | 64.3% | 60.7% |
| Unsafe auto-resolutions | **0** | **0** | **0** |
| Accuracy of auto-resolved decisions | **100%** | 100% | 100% |
| Escalation accuracy | 85.7% | 100% | 96.4% |
| Escalation recall (risky cases caught) | 100% | 100% | 100% |
| Overall decision accuracy | 82.1% | 96.4% | 92.9% |
| Tool-call success (after retries) | 100% | 100% | 99.2% |
| Avg tool calls per case | 3.3 | 3.9 | 3.9 |
| Decision latency p50 / p95 | 18 s / 35 s | 20 ms | 19 ms / 270 ms |
| Cost per resolution | **$0** | $0 | $0 |

**What the free model run showed.** The 1.5B model gathers evidence reliably, but it sometimes misreads what the customer wants (for example, it read "I don't want the gift card" as a damage claim). In a first run, that let 3 wrong refunds through. The fix was a guardrail, not a bigger model: a deterministic keyword check now classifies each request too, and any refund where the two readings disagree goes to a person. After that, every case the agent resolved on its own was correct. The cost is 4 extra escalations of cases a person didn't strictly need to see. A larger free model (`qwen2.5:7b`) should cut those down.

The offline reasoner's recommendations come from the same policy engine the rules check against, so its numbers test the plumbing, the guards and the routing rules, not the model's judgment. With faults injected, the one extra escalation is a case whose tool kept failing after retries. It was parked for a person instead of being guessed.

## ✅ Tests

```bash
python -m pytest -q
```

15 tests cover: auto-resolution, escalation then approval or rejection, double-resume protection, refund hard limits and idempotency, policy rules, loop detection, the step limit, retries, ownership checks, the dashboard flow, and both LLM backends (Ollama and Claude) run against fake endpoints, so the tests need no model and no network.

## 🗂️ Project layout

```
resolveai/
  config.py      thresholds, limits, model settings
  seed.py        mock store (customers, orders, past refunds)
  tools.py       5 tools + ToolExecutor (retry, fault injection, logging)
  rules.py       policy engine + auto/escalate rules
  llm.py         OllamaReasoner (free, local), MockReasoner (offline), ClaudeReasoner (optional)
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
