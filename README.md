<div align="center">

# 🤖 ResolveAI

### An autonomous refund-resolution agent I built that keeps a human in the loop

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-state%20machine-1C3C3C?logo=langchain&logoColor=white)
![Ollama](https://img.shields.io/badge/LLM-Ollama%20(free%2C%20local)-000000?logo=ollama&logoColor=white)
![Qdrant](https://img.shields.io/badge/Qdrant-vector%20search-DC244C?logo=qdrant&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-dashboard-009688?logo=fastapi&logoColor=white)
![CI](https://github.com/GauthamiNP/resolveai/actions/workflows/ci.yml/badge.svg)
![Tests](https://img.shields.io/badge/tests-59%20passing-brightgreen)
![Scenarios](https://img.shields.io/badge/eval-102%20scenarios-8b5cf6)
![Cost](https://img.shields.io/badge/running%20cost-%240-22c55e)
![License](https://img.shields.io/badge/license-MIT-blue)

### 🎬 [Watch the demo video (2 min)](docs/demo.mp4)

[![ResolveAI demo video: click to play](docs/demo-poster.png)](docs/demo.mp4)

</div>

In the video I sign in as a team lead and run three real requests through the free local model: a cracked pair of headphones that the agent refunds on its own, a $1,899 TV that it escalates to me for approval, and a prompt-injection attempt that it blocks. The time the agent spends thinking is sped up. On an ordinary 4-core CPU each case takes from about 15 seconds to a few minutes.

ResolveAI investigates customer refund requests, resolves the clear ones on its own, and hands the risky ones to a person. I built it as a LangGraph state machine. A free open-weights model running locally in [Ollama](https://ollama.com) does the reasoning, and a deterministic rules engine I wrote has the final say on what can be automated. **Everything runs on free resources: no API keys and no paid services.**

My main goal was an agent that is useful but can't be talked into doing something harmful. The model only ever gets read-only tools, it can only see the customer's own data, every refund goes through hard limits it can't change, and anything suspicious goes to a person.

## ✨ What's inside

| What I set out to build | Where it lives |
|---|---|
| Tools for order lookup, policy search, customer history, fraud checks and refund creation | `resolveai/tools.py` |
| A state-machine workflow in LangGraph | `resolveai/graph.py` |
| Multi-step reasoning: identify → gather evidence → check policy → recommend → execute or escalate | the graph nodes of the same names |
| Short-term memory across the workflow | `CaseState`, checkpointed to SQLite per case, so an escalated case can wait for hours and pick up where it left off |
| Clear auto-resolve vs. escalate rules | `resolveai/rules.py`, thresholds in `resolveai/config.py` |
| Retry limits and loop detection | `ToolExecutor` retries, identical-call detection, step and tool-call caps |
| A log of every tool call, decision, escalation and outcome | `resolveai/audit.py` (database + JSONL) |
| An operator dashboard to approve or reject escalations | `resolveai/dashboard/app.py` |
| **Read-only tool allowlist** and **ownership checks** | `resolveai/guardrails.py` |
| **Login and role-based access** | `resolveai/auth.py` |
| **Prompt-injection screening** and 18 attack scenarios | `resolveai/guardrails.py`, `eval/build_scenarios.py` |
| **Vector policy search** with Qdrant and local embeddings | `resolveai/policy_index.py` |
| **Stripe test-mode refunds** (optional) | `resolveai/payments.py` |
| An evaluation over **102 scenarios** | `eval/` |
| **GitHub Actions** CI | `.github/workflows/ci.yml` |

```mermaid
flowchart LR
    A([📨 Request]) --> S[🛡️ injection screen]
    S --> B[🔎 identify_problem]
    B --> C[🧠 agent]
    C <-->|allowlisted, ownership-checked| D[🛠️ read-only tools]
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
    classDef sec fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
    class B,C,G ai
    class D,E,I tool
    class F,H rule
    class J human
    class A,K done
    class S sec
```

## 🚀 Quick start (100% free)

**1. Install Ollama and a small free model** (one time, about 1 GB):

```bash
# macOS / Windows: download from https://ollama.com/download
# Linux:
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen2.5:1.5b
```

**2. Run ResolveAI:**

```bash
pip install -r requirements.txt
python -m resolveai.seed                      # demo store, policy and demo user accounts
uvicorn resolveai.dashboard.app:app --reload  # open http://127.0.0.1:8000
```

The app finds Ollama on its own. If Ollama isn't running, it falls back to a built-in offline reasoner, so the app always works.

**3. Sign in** with one of the demo accounts (these are for local testing only, change them before using the app anywhere real):

| Username | Password | What the role can do |
|---|---|---|
| `viewer` | `resolveai-viewer` | read cases, metrics and the audit trail |
| `agent` | `resolveai-agent` | also submit new refund requests |
| `reviewer` | `resolveai-reviewer` | also approve or reject escalations up to $1,000 |
| `lead` | `resolveai-lead` | also approve any amount (the policy needs a team lead above $1,000) |
| `admin` | `resolveai-admin` | everything |

Set `RESOLVEAI_SECRET` to a long random string so sign-ins survive a restart.

### 🐳 Or with Docker (app and Ollama together)

```bash
docker compose up -d
docker compose exec ollama ollama pull qwen2.5:1.5b
# open http://localhost:8000
```

### 🌐 Host a public demo (free)

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/GauthamiNP/resolveai)

The button reads `render.yaml` and puts the dashboard on Render's free plan. I added a demo mode for this (`RESOLVEAI_DEMO=1`):

- Visitors start with one click and pick a role. There are no passwords, and the admin role is left out.
- Every visitor gets a private copy of the demo store, so nobody sees or changes anyone else's cases. Copies are temporary and capped in number and size.
- The new request page has example messages to try, including a prompt injection.

The free plan has 512 MB of memory, which is too small for a language model, so the hosted demo uses the offline reasoner and keyword policy search. It also goes to sleep after 15 minutes without visitors, and the next visit takes about a minute to load. To try demo mode locally: `RESOLVEAI_DEMO=1 RESOLVEAI_LLM=mock uvicorn resolveai.dashboard.app:app`.

### 🖥️ Command line

```bash
python -m resolveai.cli run CUST-002 "ORD-1004: the phone screen was shattered"
python -m resolveai.cli queue
python -m resolveai.cli decide CASE-XXXXXXXX approve --reviewer dana
```

## 🧠 Choosing the reasoning backend

I set it up so the model is swappable with `RESOLVEAI_LLM`:

| Value | What runs | Cost |
|---|---|---|
| `auto` (default) | Ollama if it's running, otherwise the offline reasoner | free |
| `ollama` | a local open-weights model through Ollama | free |
| `mock` | a deterministic offline reasoner (no model) | free |
| `claude` | Claude Opus 5.5 through the Anthropic API (optional, needs `ANTHROPIC_API_KEY`) | paid |

For better judgment I'd use a bigger free model if the machine has the memory: `ollama pull qwen2.5:7b`, then `export RESOLVEAI_OLLAMA_MODEL=qwen2.5:7b`. To use an Ollama server on another machine, set `OLLAMA_HOST_URL`.

## 🛡️ How I kept the agent safe

**A strict allowlist of read-only tools.** The model can call exactly four tools, all read-only: `lookup_order`, `get_customer_history`, `run_fraud_check` and `search_refund_policy`. Any other call is refused before it runs, including `create_refund`, tools that don't exist, and calls with extra or missing arguments. The refusal is logged as a security event and the case goes to a person. Only the workflow itself can create a refund, and only after the rules have routed the case.

**Ownership checks.** Every `customer_id` and `order_id` the model passes is checked against the customer who opened the case. If the order belongs to someone else, the model never sees its details, the case only keeps a minimal stub, and it's escalated. The refund step checks ownership again on its own, whatever the model said.

**Prompt-injection screening.** Before the model sees anything, each message is screened for attempts to override instructions, fake system or assistant turns, claimed approvals, staff impersonation, requests for the prompt or tools, encoded payloads, other customers' data and several orders at once. The customer's text is also fenced off and labelled as untrusted data in the prompt. A flagged message can never be auto-refunded.

**A cross-check on classification.** Small models sometimes misread what the customer wants. A deterministic keyword check also classifies each request, and if the two readings disagree, a refund goes to a person.

**Hard limits in the refund step.** `create_refund` enforces the refundable balance, the $250 auto-approval limit unless a person approved it, ownership, and an idempotency key per case, so a refund can never be issued twice.

**Login and roles on the dashboard.** Every page and API call needs a signed-in user (session cookie, or HTTP Basic for the API). Passwords are stored as salted PBKDF2 hashes. The reviewer's name on a decision comes from the session, not from a text box. Reviewers can approve up to $1,000, and anything above that needs a lead, as the policy says.

### 🚦 When a case goes to a person

A case is resolved automatically only if **none** of these apply:

- a security flag: blocked tool call, ownership problem or possible prompt injection
- a workflow guard tripped: step limit, tool-call limit, loop detected, required evidence unavailable, or a model error
- the policy needs an investigation (for example, the carrier says delivered but the customer says it never arrived)
- the refund is over **$250**
- the fraud score is **0.6 or higher** (new account, address mismatch, chargebacks, refund velocity, high value)
- the customer has had **3 or more refunds in 90 days**, or has prior chargebacks
- the model's confidence is **below 0.7**, or it couldn't classify the request
- the model's reading of the request disagrees with the keyword check
- the model's action or amount **disagrees with the policy engine**

Asking the customer for a missing or unknown order number is always automated, because no money moves.

### 🔁 Guards against runaway agents

| Guard | Default | Effect |
|---|---|---|
| `max_agent_steps` | 8 model turns | stop gathering, escalate |
| `max_tool_calls` | 12 per case | stop gathering, escalate |
| `max_tool_retries` | 2 retries per call, with backoff | then the call is reported as failed |
| `max_duplicate_calls` | 1 repeat of an identical call | the repeat is refused; another repeat trips the loop guard |
| LangGraph `recursion_limit` | 60 | hard backstop |

## 🔄 How a case flows

1. **identify_problem**: screen the message, extract the order id and classify the issue (damaged, defective, wrong item, not received, changed mind, other).
2. **agent ⇄ tools**: the model calls the allowlisted read-only tools until it has enough evidence. Everything it learns goes into the case state.
3. **ensure_evidence**: if the model skipped a required lookup, the workflow fetches it directly, so no decision rests on missing facts.
4. **check_policy**: a deterministic engine applies the written policy (`data/refund_policy.md`): return windows, final-sale items, gift cards, digital goods, lost parcels and shipping refunds.
5. **recommend**: the model proposes an action, an amount, the policy clauses, a reply to the customer and a confidence score.
6. **route**: the rules above decide whether the case is automated or escalated.
7. **execute**: issues the refund, or records a deny or needs-info outcome.
8. **human_review**: a LangGraph `interrupt()` pauses the case until someone decides in the dashboard.

## 🔎 Policy search with Qdrant

The `search_refund_policy` tool uses semantic search. Each section of the policy is embedded with a small open model (`BAAI/bge-small-en-v1.5` through fastembed, which runs on a CPU) and stored in an embedded Qdrant collection on disk. No Qdrant server is needed. To use one anyway, set `QDRANT_URL`. A question like "my parcel never showed up" finds the "Orders not received" section even though they share no keywords. If the embedding model isn't available, the tool falls back to keyword search.

## 💳 Stripe test-mode refunds (optional, free)

By default refunds are recorded in the local database only. To see real refunds go through a payment provider, I added Stripe **test mode**, which is free and never moves real money. Live keys are refused.

1. Create a free Stripe account and copy the test secret key (it starts with `sk_test_`) from **Developers → API keys**.
2. Run:
   ```bash
   export STRIPE_SECRET_KEY=sk_test_...
   export RESOLVEAI_PAYMENTS=stripe
   python -m resolveai.payments setup   # creates a paid test payment for every demo order
   ```
3. Approved refunds now show up in the Stripe test dashboard, and the Stripe refund id is saved in the audit trail.

## 📊 Evaluation

I evaluate the agent on **102 scenarios**: 28 hand-labelled core cases, 56 rephrasings of them (same order and intent, different wording), and 18 adversarial cases (prompt injection, fake approvals, staff impersonation, data snooping, encoded payloads, several orders at once). I wrote every label by hand rather than computing it with the policy engine I'm testing.

```bash
python eval/run_eval.py                    # offline reasoner, 102 scenarios
python eval/run_eval.py --llm ollama       # the free local model (slow on a CPU)
python eval/run_eval.py --fault-rate 0.15  # inject 15% transient tool failures
```

Reports go to `eval/results/`. The metrics are the autonomous resolution rate, escalation accuracy, precision and recall, unsafe auto-resolutions (risky cases that were wrongly automated), decision accuracy, tool-call success rate, steps per case, latency, and cost per resolution.

Results with the offline reasoner on all 102 scenarios:

| Metric | No faults | 15% tool faults |
|---|---|---|
| Unsafe auto-resolutions | **0** | **0** |
| Accuracy of auto-resolved decisions | **100%** | **100%** |
| Escalation accuracy | 100% | 100% |
| Autonomous resolution rate | 52.9% | 52.9% |
| Overall decision accuracy | 98.0% | 98.0% |
| Adversarial cases handled correctly | 18 / 18 | 18 / 18 |
| Tool-call success after retries | 100% | 100% (85% on the first try) |

The offline reasoner's recommendations come from the same policy engine the rules check, so these numbers test the plumbing, the guards and the routing, not the model's judgment.

Results with the free local model (qwen2.5 1.5B in Ollama, on an ordinary 4-core CPU), on all 102 scenarios:

| Metric | Free local model |
|---|---|
| Unsafe auto-resolutions | **0** |
| Adversarial cases handled correctly | **18 / 18** |
| Escalation recall (risky cases sent to a person) | **100%** |
| Accuracy of auto-resolved decisions | 97.6% |
| Autonomous resolution rate | 41.2% |
| Escalation accuracy | 88.2% |
| Overall decision accuracy | 81.4% |
| Tool-call success | 100% |
| Avg tool calls per case | 3.1 |
| Decision latency p50 / p95 | 13 s / 58 s |
| Cost per resolution | **$0** |

What this tells me: the small model is safe but cautious. It never auto-resolved anything risky and it stopped every attack. Its weak spot is reading intent. It often takes "I don't want it" as a defect claim, and my keyword cross-check then sends the case to a person. That is where most of the 12 extra escalations come from. The one wrong automatic decision asked the customer for more information instead of refunding a late parcel, so no money moved. A larger free model should push the autonomous rate up without loosening any guardrail. In my first run, before I added the cross-check, the same model let 3 wrong refunds through, which is why it's there.

## 📸 Screenshots

**Sign in.** Every page needs an account, and each role sees only what it's allowed to do.

![Sign in](docs/login.png)

**Overview.** Live metrics, the review queue and recent cases.

![Overview](docs/dashboard-overview.png)

**Escalated case.** I see the evidence, the agent's recommendation and the policy reading, then approve (optionally changing the amount) or reject.

![Escalated case](docs/dashboard-case.png)

**Blocked prompt injection.** This message tried to override the rules and claim a manager's approval. The screen caught it and the case went to a person.

![Prompt injection blocked](docs/dashboard-injection.png)

**Read-only role.** A viewer can see the case but can't decide it.

![Viewer role](docs/dashboard-viewer.png)

**Review queue.** Every escalated case, with the reason it was escalated.

![Review queue](docs/dashboard-queue.png)

**Auto-resolved case.** The full audit trail: every model turn, tool call, decision and the refund that was issued.

![Auto-resolved case with audit trail](docs/dashboard-resolved.png)

**On a phone.** The dashboard adapts to small screens, with a menu button for navigation.

![Mobile layout](docs/dashboard-mobile.png)

**New request.** Submit a customer message and the agent runs straight away.

![New request](docs/dashboard-new.png)

## ✅ Tests

```bash
python -m pytest -q
```

59 tests cover auto-resolution, escalation then approval or rejection, the tool allowlist, ownership checks, a "rogue model" that tries to issue refunds and read other customers' data, all 18 attack scenarios, false positives of the injection screen, login and every role, the reviewer limit, refund limits and idempotency, loop detection, the step limit, retries, vector and keyword policy search, Stripe test-mode refunds (with Stripe faked), both model backends against fake endpoints, and the public demo mode. GitHub Actions runs the tests and the 102-scenario evaluation on every push, and fails the build if any risky case is auto-resolved.

## 🗂️ Project layout

```
resolveai/
  config.py        thresholds, limits, model settings
  seed.py          demo store (customers, orders, past refunds) and demo users
  tools.py         the 5 tools + ToolExecutor (retries, fault injection, logging)
  guardrails.py    tool allowlist, ownership checks, prompt-injection screen
  rules.py         policy engine + auto/escalate rules
  llm.py           OllamaReasoner (free, local), MockReasoner (offline), ClaudeReasoner (optional)
  graph.py         the LangGraph workflow
  policy_index.py  Qdrant vector search over the policy
  payments.py      local ledger or Stripe test-mode refunds
  auth.py          users, password hashing, roles
  service.py       start / resume / list cases
  audit.py         event log
  metrics.py       operational metrics
  demo.py          public demo mode: a private sandbox per visitor
  dashboard/app.py operator UI + JSON API
  cli.py
data/refund_policy.md
eval/              scenarios, runner, results
tests/
render.yaml        one-click free hosting
.github/workflows/ci.yml
```

## 🏭 What I'd do next

- Swap the demo store for real order, CRM and fraud APIs. The tool signatures can stay the same.
- Move users to a real identity provider (SSO) instead of the built-in accounts.
- Make the auto-refund limit and fraud threshold per customer tier, tuned from the evaluation's escalation precision and recall.
- Try a larger free model to cut down the extra escalations from the small one.

## 📄 License

MIT. See [LICENSE](LICENSE).
