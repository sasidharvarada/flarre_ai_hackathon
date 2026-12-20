# Project log

Main decisions, kept short so I can pick up from here any time.

Live app: https://flarreaihackathon-l6z6lerw8djkrpgerdc9app.streamlit.app/
Repo: https://github.com/sasidharvarada/flarre_ai_hackathon
Keys: see `KEYS.md` in the project folder (local only, not in git)

## Brief
- Flarre AI Inc Hackathon 2026, individual entry. Proposal due **22 Dec 2026, 5:00 PM** (form plus hiring@Flarre.ai).
- Shortlist 25 Dec, L1 and pitch 4 Jan 2027, L2 5 to 8 Jan. Internship 6 months, joining 11 Jan 2027.
- Judged on: problem relevance, innovation, practicality and scale, AI use, user experience.
- Placement team note: prototype is a plus; no AI-generated proposal text (they run AI plagiarism checks); I must be able to explain every part.
- Flarre builds insurance-native agentic AI: multi-agent workflows, deterministic rules, knowledge graph, MCP, auditability.

## Ideas considered and dropped
| Idea | Why dropped |
|---|---|
| Policy "am I covered?" checker | Same as uploading a PDF to ChatGPT, many apps already do it |
| PolicyKernel (policy PDF to rules) | Still a wrapper; value disappears as models improve |
| Personal policy wallet, duplicate cover alerts | Already exists (IDA, PolicyZen, vogoplus extension) |
| Subrogation finder, regulation-change agent | Good, but hard to demo and explain in 1.5 days |

Rule I set: the idea must solve a problem that new AI models **create**, not one they will solve themselves.

## Final idea: AgentBox
Telematics for AI agents. Agents now act (pay, book, email). Insurers today price agent cover from a one-time audit
(AIUC, a SOC 2-style certificate). Nobody watches live behaviour. AgentBox guards each action, records it in a
tamper-proof log, prices a usage-based premium, and settles claims from the log.

Interview line: "Pay-as-you-drive insurance, but for AI agents."

## Design choices
- Rules decide risk and payouts, LLM never does: repeatable, auditable, explainable.
- Model-agnostic: works as an MCP server or a Python wrapper, so new models make it more useful, not obsolete.
- Weights and policy live in JSON (`config/`) so business users can change them without code.
- Recorded agent runs make the demo repeatable; live Gemini mode shows it with a real agent.

## Status
- [x] Core guard, flight recorder, underwriting, claims, 13 tests
- [x] Streamlit dashboard, MCP server, results folder
- [x] Gemini model fallback (2.5 flash retired for new keys, default now 3.5 flash lite)
- [x] Deployed: https://flarreaihackathon-l6z6lerw8djkrpgerdc9app.streamlit.app/
- [x] UI: numbered run history, run all, custom test case, insurer fleet view, downloads
- [x] Clean light UI: 5 tabs (console, premium, claims, audit log, portfolio), KPI row on top
- [x] Added: approval queue, risk appetite settings, daily spend limit, premium breakdown and tips, claim history, nicer letters
- [ ] Test live Gemini mode on my machine
- [ ] Write proposal in my own words, submit by 22 Dec 5 PM
- [ ] 3-minute pitch: problem, demo (shopping block, train claim, tamper), why Flarre
