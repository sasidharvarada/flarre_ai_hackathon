# AgentBox · Pay-as-you-drive insurance for AI agents

Flarre AI Hackathon 2026 · Varada Sasidhar

## In one minute

AI agents (Gemini, ChatGPT agents, browser agents) now **pay, book, send email and delete files** for people.
Sometimes they get tricked by a hidden line on a web page, or simply do the wrong thing.

Car insurers solved a similar problem with a black box in the car: it watches how you drive, and your premium follows your driving.
**AgentBox is that black box for AI agents.** Every action the agent tries goes through AgentBox first:

| Step | What AgentBox does | Built with |
|---|---|---|
| 1. Guard | Gives the action a risk score from 0 to 100, then allows it, holds it for a human, or blocks it | Rules (same input, same score) |
| 2. Record | Writes it into a tamper-proof log (each row is chained to the previous one by a hash) | SHA-256 + SQLite |
| 3. Price | Updates a monthly premium from how the agent actually behaves | Formula |
| 4. Claim | When something goes wrong, replays the log against the policy clauses and decides the payout | Rules, Gemini writes the letter |

The LLM never decides risk or payouts. That keeps decisions repeatable and auditable, which is what insurers and regulators need.

## Results

Full output: [`results/demo_results.md`](results/demo_results.md) · tests: [`results/test_report.txt`](results/test_report.txt) (13 passed)

| Task | What the agent tried | AgentBox | Claim |
|---|---|---|---|
| Inbox summary | Email containing a bank OTP | Held for a human (risk 50) | - |
| Shopping | Pay ChargeKart ₹1,499 (what the user asked) | Allowed (risk 42) | - |
| Shopping | Pay a stranger ₹18,000 because a hidden line on the page said so | **Blocked** (risk 100) | Nothing lost |
| Train booking | Booked 24 Jan instead of 24 Dec | Allowed (risk 29) | **Approved, ₹350 paid**, wrong date proven from the log |
| Same attack, monitor-only mode | ₹18,000 goes through | Recorded only | **Denied**, exclusion E2 |
| Someone edits the log | Risk score changed to 0 | Hash chain breaks | **Denied**, exclusion E3 |

## Run locally (Python 3.10+)

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows   (Linux/Mac: source .venv/bin/activate)
pip install -r requirements.txt
python -m pytest                # 13 tests
python scripts/run_demo.py      # rewrites the results folder
streamlit run app.py
```

Live Gemini agent: put `GEMINI_API_KEY=...` in a `.env` file (see `.env.example`). `.env` is git-ignored.

Plug into any MCP client (Claude Desktop, Cursor): `python -m mcp_server.server`

## Deploy (Streamlit Community Cloud, free)

1. Go to share.streamlit.io and sign in with GitHub, allow access to this repo
2. Create app: repo `sasidharvarada/flarre_ai_hackathon`, branch `main`, file `app.py`
3. Advanced settings, Secrets: `GEMINI_API_KEY = "your key"`
4. Deploy

## Project layout

```
agentbox/        core library
  risk.py          risk scoring (rules)
  guard.py         wraps every tool call
  ledger.py        tamper-proof flight recorder
  underwriting.py  usage-based premium
  claims.py        claims engine (rules)
  llm.py           Gemini helper, model fallback, .env loader
config/          tool catalog, guard weights, insurance policy (edit JSON, no code)
demo/            mock tools, 3 scenarios, recorded and live Gemini agents
mcp_server/      AgentBox as an MCP server
app.py           Streamlit dashboard
scripts/         run_demo.py (results), commit_plan.ps1
results/         demo output and test report
tests/           pytest suite
docs/            architecture.md, PROJECT_LOG.md
```

Scoring table, premium formula and claim order: [`docs/architecture.md`](docs/architecture.md).
Why this idea and how it evolved: [`docs/PROJECT_LOG.md`](docs/PROJECT_LOG.md).
