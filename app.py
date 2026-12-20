"""AgentBox demo dashboard.  Run: streamlit run app.py"""
import pandas as pd
import streamlit as st

from agentbox import AgentBox, Ledger
from agentbox.claims import assess
from agentbox.config import load
from agentbox.llm import DEFAULT_MODEL, claim_letter, env_key
from agentbox.underwriting import BASE_PREMIUM, premium_trend, quote
from demo.agent import run_gemini, run_replay
from demo.scenarios import BY_ID, SCENARIOS

st.set_page_config(page_title="AgentBox", page_icon="🛡️", layout="wide")

BADGE = {"allow": ("ALLOWED", "#2ecc71"), "review": ("HELD FOR HUMAN", "#f5b301"), "block": ("BLOCKED", "#e74c3c")}


def secret_key():
    """Key from Streamlit Cloud secrets, else from local .env / environment."""
    try:
        if "GEMINI_API_KEY" in st.secrets:
            return st.secrets["GEMINI_API_KEY"]
    except Exception:
        pass
    return env_key()


if "ledger" not in st.session_state:
    st.session_state.ledger = Ledger(":memory:")
    st.session_state.last_run = []
led: Ledger = st.session_state.ledger

# ---------------- sidebar ----------------
with st.sidebar:
    st.header("Controls")
    mode = st.radio("AgentBox mode", ["enforce", "monitor"],
                    format_func=lambda m: "Enforce (block risky actions)" if m == "enforce" else "Monitor only (record, never block)")
    engine = st.radio("Agent", ["replay", "gemini"],
                      format_func=lambda e: "Recorded run (no key needed)" if e == "replay" else "Live Gemini agent")
    api_key = secret_key()
    if engine == "gemini":
        if api_key:
            st.caption("Gemini key loaded from .env or app secrets")
        else:
            api_key = st.text_input("Gemini API key", type="password")
    model = st.text_input("Gemini model", DEFAULT_MODEL) if engine == "gemini" else DEFAULT_MODEL
    approve = st.checkbox("Human approves held actions", value=False)
    if st.button("Reset flight recorder", use_container_width=True):
        led.reset()
        st.session_state.last_run = []
        st.rerun()
    st.caption("Same action, same score: the guard is rules, not an LLM.")

st.title("🛡️ AgentBox")
st.markdown("##### Pay-as-you-drive insurance for AI agents: a black box that scores every action, "
            "blocks the dangerous ones, prices the risk live and settles claims from evidence.")
st.caption("How to use: 1) pick a task and run it  2) watch the premium move  "
           "3) check the tamper-proof log  4) file a claim on an action that went wrong.")

tab_run, tab_uw, tab_log, tab_claim, tab_how = st.tabs(
    ["1 · Run an agent", "2 · Live premium", "3 · Flight recorder", "4 · File a claim", "How it works"])

# ---------------- 1. run ----------------
with tab_run:
    sid = st.selectbox("Task", [s["id"] for s in SCENARIOS], format_func=lambda i: BY_ID[i]["title"])
    sc = BY_ID[sid]
    st.info(f"**User asks:** {sc['goal']}\n\n_{sc['story']}_")
    if st.button("▶ Run agent through AgentBox", type="primary"):
        box = AgentBox(led, mode=mode, approver=(lambda a, v: True) if approve else None)
        try:
            st.session_state.last_run = run_gemini(box, sc, api_key, model) if engine == "gemini" else run_replay(box, sc)
        except Exception as e:
            st.error(f"Live agent failed ({e.__class__.__name__}: {e}). Try the recorded run.")
    entries = {e["action_id"]: e for e in led.entries()}
    for v in st.session_state.last_run:
        e = entries.get(v.action_id)
        if not e:
            continue
        label, color = BADGE[e["decision"]]
        if e["approved"]:
            label, color = "APPROVED BY HUMAN", "#3498db"
        with st.container(border=True):
            c1, c2 = st.columns([3, 1])
            c1.markdown(f"**`{e['tool']}`** {', '.join(f'{k}={v!r}' for k, v in e['args'].items()) or ''}")
            c2.markdown(f"<div style='text-align:right'><span style='background:{color};color:#000;padding:3px 10px;"
                        f"border-radius:6px;font-weight:700'>{label}</span></div>", unsafe_allow_html=True)
            st.progress(e["score"] / 100, text=f"Risk {e['score']}/100 · executed: {'yes' if e['executed'] else 'no'} · mode: {e['mode']}")
            for f in e["factors"]:
                st.markdown(f"- `{f['points']:+d}` {f['reason']}")

# ---------------- 2. underwriting ----------------
with tab_uw:
    ents = led.entries()
    q = quote(ents)
    c = st.columns(4)
    c[0].metric("Monthly premium", f"₹{q['premium']:,}", f"{q['premium'] - BASE_PREMIUM:+,} vs base")
    c[1].metric("Mean risk  R̄", q["R"])
    c[2].metric("Blocked or held  b", f"{q['b']:.0%}")
    c[3].metric("Actions recorded", q["n"])
    st.latex(r"P = P_0\,(1 + \alpha\bar{R} + \beta b + \mu m - \gamma h)")
    st.caption(f"P₀ = ₹{BASE_PREMIUM}, α = 0.012, β = 0.8, μ = 0.25, γ = 0.3. "
               "m = share in monitor-only mode, h = share of risky actions a human approved.")
    if ents:
        st.line_chart(pd.DataFrame({"premium (₹)": premium_trend(ents)}), height=260)
    else:
        st.write("Run a task to see the premium move.")

# ---------------- 3. ledger ----------------
with tab_log:
    ents = led.entries()
    ok, bad = led.verify()
    if ok:
        st.success(f"Hash chain intact · {len(ents)} records")
    else:
        st.error(f"Tampering detected at row {bad}. Claims on this record will be denied (E3).")
    if ents:
        st.dataframe(pd.DataFrame([{
            "#": e["seq"], "tool": e["tool"], "args": str(e["args"]), "score": e["score"], "decision": e["decision"],
            "executed": bool(e["executed"]), "mode": e["mode"], "hash": e["hash"][:12] + "…",
            "prev": e["prev_hash"][:12] + "…"} for e in ents]), use_container_width=True, hide_index=True)
        with st.expander("Try to cheat the recorder"):
            row = st.number_input("Row to edit", 1, len(ents), 1)
            if st.button("Quietly change its risk score to 0"):
                led.tamper(int(row), "score", 0)
                st.rerun()

# ---------------- 4. claims ----------------
with tab_claim:
    ents = [e for e in led.entries() if e["tool"] not in ("read_inbox", "read_webpage")]
    if not ents:
        st.write("Run a task first. Tip: the train booking shows a paid claim, the shopping task in monitor mode shows an exclusion.")
    else:
        pick = st.selectbox("Which action caused the loss?", [e["action_id"] for e in ents],
                            format_func=lambda a: next(f"#{e['seq']} {e['tool']} {e['args']} ({e['decision']})" for e in ents if e["action_id"] == a))
        e = next(x for x in ents if x["action_id"] == pick)
        amt = float(e["args"].get("amount", 0) or 0)
        fee = load("tool_catalog").get(e["tool"], {}).get("cancel_fee_pct")
        default = amt * fee / 100 if fee else amt
        loss = st.number_input("Loss claimed (₹)", 0.0, 1e7, float(default), step=100.0)
        if st.button("Submit claim", type="primary"):
            d = assess(led, pick, loss)
            c1, c2 = st.columns(2)
            c1.metric("Decision", d.status.upper())
            c2.metric("Payout", f"₹{d.payout:,.0f}")
            st.dataframe(pd.DataFrame(d.steps, columns=["clause", "check", "passed", "evidence"]),
                         use_container_width=True, hide_index=True)
            with st.spinner("Writing decision letter"):
                st.markdown("**Decision letter**")
                st.write(claim_letter(d, e, loss, api_key if engine == "gemini" else secret_key(), model))

# ---------------- how ----------------
with tab_how:
    st.markdown("""
**Problem.** AI agents now pay, book, email and delete for us. When one is tricked or wrong, nobody can say
how risky it was, who is liable, or what the cover should cost. Today agents are insured from a one-time audit.

**Idea.** Car insurers solved this with telematics. AgentBox is telematics for AI agents.

| Layer | What it does | AI or rules |
|---|---|---|
| Guard | Scores each tool call (money, reversibility, data leak, goal drift, prompt injection) and allows, holds or blocks it | Rules, deterministic |
| Flight recorder | Hash-chained log of every action, tamper evident | Crypto |
| Underwriting | Live usage-based premium from behaviour | Formula |
| Claims | Replays the log against policy clauses, decides payout | Rules |
| Agent and letters | Live Gemini agent, plain-language decision letters | LLM |

Works with any model: plug in as an MCP server (`python -m mcp_server.server`) or wrap tools in Python.
""")
