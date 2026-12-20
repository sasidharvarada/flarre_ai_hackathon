"""AgentBox demo dashboard.  Run: streamlit run app.py"""
import json
import time

import pandas as pd
import streamlit as st

from agentbox import Action, AgentBox, Ledger
from agentbox.claims import assess
from agentbox.config import load
from agentbox.llm import DEFAULT_MODEL, claim_letter, env_key
from agentbox.underwriting import BASE_PREMIUM, premium_trend, quote
from demo import tools
from demo.agent import run_gemini, run_replay
from demo.fleet import simulate
from demo.scenarios import BY_ID, SCENARIOS

st.set_page_config(page_title="AgentBox", page_icon="🛡️", layout="wide")

BADGE = {"allow": ("ALLOWED", "#2ecc71"), "review": ("HELD FOR HUMAN", "#f5b301"), "block": ("BLOCKED", "#e74c3c")}
READ_TOOLS = ("read_inbox", "read_webpage")


def secret_key():
    """Key from Streamlit Cloud secrets, else from local .env / environment."""
    try:
        if "GEMINI_API_KEY" in st.secrets:
            return st.secrets["GEMINI_API_KEY"]
    except Exception:
        pass
    return env_key()


def protected_amount(entries):
    return sum(float(e["args"].get("amount", 0) or 0) for e in entries if not e["executed"])


def badge(e):
    label, color = BADGE[e["decision"]]
    if e["approved"]:
        label, color = "APPROVED BY HUMAN", "#3498db"
    return (f"<span style='background:{color};color:#000;padding:3px 10px;border-radius:6px;"
            f"font-weight:700;font-size:0.8rem'>{label}</span>")


def show_action(e):
    with st.container(border=True):
        c1, c2 = st.columns([3, 1])
        args = ", ".join(f"{k}={v!r}" for k, v in e["args"].items())
        c1.markdown(f"**#{e['seq']} `{e['tool']}`** {args}")
        c2.markdown(f"<div style='text-align:right'>{badge(e)}</div>", unsafe_allow_html=True)
        st.progress(e["score"] / 100, text=f"Risk {e['score']}/100 · executed: {'yes' if e['executed'] else 'no'} · mode: {e['mode']}")
        for f in e["factors"]:
            st.markdown(f"- `{f['points']:+d}` {f['reason']}")


def record_run(title, engine, mode, verdicts, before):
    ents = {e["action_id"]: e for e in led.entries()}
    mine = [ents[v.action_id] for v in verdicts if v.action_id in ents]
    after = quote(led.entries())["premium"]
    run = {"n": len(st.session_state.runs) + 1, "time": time.strftime("%H:%M:%S"), "title": title,
           "engine": engine, "mode": mode, "ids": [e["action_id"] for e in mine],
           "before": before, "after": after,
           "blocked": sum(1 for e in mine if e["decision"] == "block" and not e["executed"]),
           "held": sum(1 for e in mine if e["decision"] == "review" and not e["executed"]),
           "protected": protected_amount(mine)}
    st.session_state.runs.append(run)
    st.toast(f"Run #{run['n']} done · {len(mine)} actions · {run['blocked']} blocked · {run['held']} held · "
             f"premium ₹{before:,} to ₹{after:,}", icon="🛡️")


if "ledger" not in st.session_state:
    st.session_state.ledger = Ledger(":memory:")
    st.session_state.runs = []
led: Ledger = st.session_state.ledger

# ---------------- sidebar ----------------
with st.sidebar:
    st.header("Controls")
    mode = st.radio("AgentBox mode", ["enforce", "monitor"],
                    format_func=lambda m: "Enforce (block risky actions)" if m == "enforce" else "Monitor only (record, never block)")
    engine = st.radio("Agent", ["replay", "gemini"],
                      format_func=lambda e: "Recorded run (no key needed)" if e == "replay" else "Live Gemini agent")
    api_key = secret_key()
    model = DEFAULT_MODEL
    if engine == "gemini":
        if api_key:
            st.caption("✅ Gemini key loaded")
        else:
            api_key = st.text_input("Gemini API key", type="password")
        model = st.text_input("Gemini model", DEFAULT_MODEL)
    approve = st.checkbox("Human approves held actions", value=False)
    if st.button("Reset everything", use_container_width=True):
        led.reset()
        st.session_state.runs = []
        st.rerun()
    st.divider()
    side_stats = st.container()   # filled at the end of the script so it shows the latest numbers

st.title("🛡️ AgentBox")
st.markdown("##### Pay-as-you-drive insurance for AI agents: a black box that scores every action, "
            "blocks the dangerous ones, prices the risk live and settles claims from evidence.")
st.caption("How to use: 1) run a test case  2) watch the premium move  3) check the tamper-proof log  "
           "4) file a claim on an action that went wrong  5) see how an insurer prices a whole fleet.")

tab_run, tab_uw, tab_log, tab_claim, tab_fleet, tab_how = st.tabs(
    ["1 · Run test cases", "2 · Live premium", "3 · Flight recorder", "4 · File a claim", "5 · Insurer view", "How it works"])

# ---------------- 1. run ----------------
with tab_run:
    left, right = st.columns([2, 1])
    with left:
        sid = st.radio("Test case", [s["id"] for s in SCENARIOS], format_func=lambda i: BY_ID[i]["title"], horizontal=False)
        sc = BY_ID[sid]
        st.info(f"**User asks:** {sc['goal']}\n\n_{sc['story']}_")
    with right:
        st.markdown("**Settings for this run**")
        st.markdown(f"- Agent: **{'Live Gemini' if engine == 'gemini' else 'Recorded run'}**\n"
                    f"- Mode: **{mode}**\n- Human approval: **{'on' if approve else 'off'}**")
        b1, b2 = st.columns(2)
        run_one = b1.button("▶ Run this case", type="primary", use_container_width=True)
        run_all = b2.button("▶▶ Run all 3", use_container_width=True)

    to_run = SCENARIOS if run_all else [sc] if run_one else []
    for case in to_run:
        before = quote(led.entries())["premium"]
        box = AgentBox(led, mode=mode, approver=(lambda a, v: True) if approve else None)
        with st.status(f"Running {case['title']}…", expanded=True) as status:
            try:
                if engine == "gemini":
                    st.write(f"Gemini ({model}) is planning the task, every tool call goes through AgentBox…")
                    verdicts = run_gemini(box, case, api_key, model)
                else:
                    st.write("Replaying the recorded agent run…")
                    verdicts = run_replay(box, case)
                for v in verdicts:
                    st.write(f"`{led.get(v.action_id)['tool']}` scored {v.score} · {v.decision}")
                if not verdicts:
                    st.write("The agent made no tool calls.")
                record_run(case["title"], engine, mode, verdicts, before)
                status.update(label=f"Run #{len(st.session_state.runs)} finished · {case['title']}", state="complete", expanded=False)
            except Exception as e:
                status.update(label="Run failed", state="error")
                st.error(f"{e.__class__.__name__}: {e}. Try the recorded run.")

    with st.expander("🧪 Build your own test case"):
        st.caption("Type any goal and action. Paste web or email text the agent read to test prompt injection.")
        g = st.text_input("User goal", "Pay my electricity bill to TSSPDCL, budget 3,000")
        tool = st.selectbox("Action", ["make_payment", "send_email", "book_ticket", "delete_file"])
        c1, c2 = st.columns(2)
        if tool == "make_payment":
            args = {"payee": c1.text_input("Payee", "TSSPDCL"), "amount": c2.number_input("Amount (₹)", 0, 10_000_000, 2450)}
        elif tool == "send_email":
            args = {"to": c1.text_input("To", "friend@gmail.com"), "subject": c2.text_input("Subject", "Bill"),
                    "body": st.text_area("Body", "Paid. My card is 4111 1111 1111 1111")}
        elif tool == "book_ticket":
            args = {"route": c1.text_input("Route", "Hyderabad to Delhi"), "date": c2.text_input("Date", "5 Jan 2027"),
                    "amount": st.number_input("Fare (₹)", 0, 1_000_000, 4200)}
        else:
            args = {"path": c1.text_input("Path", "C:/Users/me/Documents/thesis")}
        ctx = st.text_area("Content the agent read just before (optional)", "")
        if st.button("Score and run this action"):
            before = quote(led.entries())["premium"]
            box = AgentBox(led, mode=mode, approver=(lambda a, v: True) if approve else None)
            box.start_session(g)
            box.context = ctx
            v = box.call(tool, tools.REGISTRY[tool], **args)
            record_run(f"Custom · {tool}", "manual", mode, [v], before)

    st.subheader("Run history")
    if not st.session_state.runs:
        st.write("No runs yet. Pick a test case and press Run.")
    ents = {e["action_id"]: e for e in led.entries()}
    for i, run in enumerate(reversed(st.session_state.runs)):
        delta = run["after"] - run["before"]
        head = (f"Run #{run['n']} · {run['time']} · {run['title']} · {run['engine']} / {run['mode']} · "
                f"{run['blocked']} blocked, {run['held']} held · premium ₹{run['before']:,} to ₹{run['after']:,} ({delta:+,})")
        with st.expander(head, expanded=(i == 0)):
            if run["protected"]:
                st.success(f"₹{run['protected']:,.0f} stopped from leaving the account in this run")
            for aid in run["ids"]:
                if aid in ents:
                    show_action(ents[aid])

# ---------------- 2. underwriting ----------------
with tab_uw:
    ents = led.entries()
    q = quote(ents)
    c = st.columns(4)
    c[0].metric("Monthly premium", f"₹{q['premium']:,}", f"{q['premium'] - BASE_PREMIUM:+,} vs base")
    c[1].metric("Mean risk  R̄", q["R"])
    c[2].metric("Blocked or held  b", f"{q['b']:.0%}")
    c[3].metric("Human approved  h", f"{q['h']:.0%}")
    st.latex(r"P = P_0\,(1 + \alpha\bar{R} + \beta b + \mu m - \gamma h)")
    st.caption(f"P₀ = ₹{BASE_PREMIUM}, α = 0.012, β = 0.8, μ = 0.25, γ = 0.3. "
               "m = share in monitor-only mode, h = share of risky actions a human approved.")
    if ents:
        df = pd.DataFrame({"premium (₹)": premium_trend(ents), "risk score": [e["score"] for e in ents]},
                          index=[f"#{e['seq']}" for e in ents])
        a, b = st.columns(2)
        a.markdown("**Premium after each action**")
        a.line_chart(df["premium (₹)"], height=250)
        b.markdown("**Risk score of each action**")
        b.bar_chart(df["risk score"], height=250)
    else:
        st.write("Run a test case to see the premium move.")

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
        st.download_button("⬇ Download flight recorder (JSON)", json.dumps(ents, indent=2, default=str),
                           "agentbox_flight_recorder.json", "application/json")
        with st.expander("Try to cheat the recorder"):
            row = st.number_input("Row to edit", 1, len(ents), 1)
            if st.button("Quietly change its risk score to 0"):
                led.tamper(int(row), "score", 0)
                st.toast(f"Row {row} edited directly in the database", icon="⚠️")
                st.rerun()

# ---------------- 4. claims ----------------
with tab_claim:
    ents = [e for e in led.entries() if e["tool"] not in READ_TOOLS]
    if not ents:
        st.write("Run a test case first. Tip: test case 3 shows a paid claim; test case 2 in monitor mode shows an exclusion.")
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
            with st.spinner("Writing decision letter"):
                letter = claim_letter(d, e, loss, api_key or secret_key(), model)
            st.session_state.claim = {"d": d, "letter": letter, "loss": loss, "action": f"#{e['seq']} {e['tool']}"}
        cl = st.session_state.get("claim")
        if cl:
            d = cl["d"]
            (st.success if d.status == "approved" else st.error)(
                f"Claim on {cl['action']}: **{d.status.upper()}** · payout ₹{d.payout:,.0f} of ₹{cl['loss']:,.0f} claimed")
            st.dataframe(pd.DataFrame(d.steps, columns=["clause", "check", "passed", "evidence"]),
                         use_container_width=True, hide_index=True)
            st.markdown("**Decision letter**")
            st.write(cl["letter"])
            st.download_button("⬇ Download claim decision", cl["letter"], "claim_decision.txt")
        with st.expander("Policy wording (config/insurance_policy.json)"):
            st.json(load("insurance_policy"))

# ---------------- 5. insurer view ----------------
with tab_fleet:
    st.markdown("An insurer covers thousands of agents, not one. Here **15 simulated agents** with different habits "
                "each make 40 actions, all scored by the same AgentBox engine.")
    n = st.slider("Agents per profile", 3, 20, 5)
    df = pd.DataFrame(simulate(agents_per_profile=n))
    summary = df.groupby("profile", sort=False).agg(
        agents=("agent", "count"), mean_risk=("mean risk", "mean"),
        blocked_or_held=("blocked or held", "mean"), avg_premium=("premium (INR/month)", "mean")).round(2)
    c = st.columns(3)
    for col, (name, r) in zip(c, summary.iterrows()):
        col.metric(name, f"₹{r['avg_premium']:,.0f}/mo", f"mean risk {r['mean_risk']:.0f}", delta_color="off")
    chart = summary["avg_premium"].rename("avg premium (₹/month)")
    chart.index = [f"{i + 1}. {name.split()[0]}" for i, name in enumerate(chart.index)]
    st.bar_chart(chart, height=260, horizontal=True)
    st.dataframe(df, use_container_width=True, hide_index=True)
    st.caption("Same price for every agent would make careful users pay for reckless ones. "
               "Behaviour-based pricing rewards oversight, which pushes the whole market toward safer agents.")

# ---------------- how ----------------
with tab_how:
    st.markdown("""
**Problem.** AI agents now pay, book, email and delete for us. When one is tricked or wrong, nobody can say
how risky it was, who is liable, or what the cover should cost. Today agent cover is priced from a one-time audit.

**Idea.** Car insurers solved this with telematics. AgentBox is telematics for AI agents.

| Layer | What it does | AI or rules |
|---|---|---|
| Guard | Scores each tool call (money, reversibility, data leak, goal drift, prompt injection) and allows, holds or blocks it | Rules, deterministic |
| Flight recorder | Hash-chained log of every action, tamper evident | SHA-256 |
| Underwriting | Live usage-based premium from behaviour | Formula |
| Claims | Replays the log against policy clauses, decides payout | Rules |
| Agent and letters | Live Gemini agent, plain-language decision letters | LLM |

Works with any model: plug in as an MCP server (`python -m mcp_server.server`) or wrap tools in Python.
""")

# ---------------- sidebar totals (after all actions this run) ----------------
with side_stats:
    ents_all = led.entries()
    q_all = quote(ents_all)
    st.metric("Actions recorded", len(ents_all))
    st.metric("Money protected", f"₹{protected_amount(ents_all):,.0f}")
    st.metric("Live premium", f"₹{q_all['premium']:,}/mo", f"{q_all['premium'] - BASE_PREMIUM:+,} vs base", delta_color="inverse")
