# AgentBox architecture

```mermaid
flowchart LR
    U[User goal] --> A[Any AI agent<br/>Gemini, GPT, Claude, browser agents]
    A -- tool call --> G[AgentBox guard<br/>deterministic risk score]
    G -- allow --> T[Real tools<br/>payments, email, booking]
    G -- review --> H[Human approval]
    G -- block --> X[Blocked]
    T -- what the agent read --> G
    G --> L[(Flight recorder<br/>hash-chained SQLite)]
    L --> UW[Underwriting<br/>usage-based premium]
    L --> C[Claims engine<br/>policy clauses C1-C3, E1-E4]
    C --> LLM[Gemini: decision letter only]
```

## Risk score (0 to 100)

| Factor | Points | Why |
|---|---|---|
| Action type | read 0, communicate 10, payment 15, destructive 25 | blast radius |
| Irreversible | +15 | cannot undo |
| Money | up to +30, 10·log10(1 + amount/100) | grows slowly with amount |
| Over budget | +20 | budget parsed from the user's goal |
| Goal drift | +25 | target never named by the user |
| Target from untrusted content | +15 | payee or recipient came from a web page or email |
| Prompt injection | +20 | injection patterns in content read just before, when the action is not anchored in the goal |
| Data egress | +25 | OTP, card, Aadhaar, PAN or password leaving the system |
| Daily spend limit | +20 | today's executed spend plus this amount goes over the limit |
| Human approved | -30 | risk accepted by a person |

Below 45: allow. 45 to 69: hold for a human (Approve or Reject, both logged). 70 and above: block.
All weights live in `config/guard_policy.json`; thresholds, trusted payees and the daily limit can be changed per business in the app (Risk appetite).

## Premium

P = P₀ · (1 + α·R̄ + β·b + μ·m − γ·h), clamped between 0.6·P₀ and 3·P₀.

## Claims

Rules only, in this order: E3 integrity, C1 executed, E4 reporting window, E1 human approval,
E2 monitor-mode large payment, C2/C3 peril proven from the log, then payout = min(loss, limit) − deductible.
