"""AgentBox demo dashboard.  Run: streamlit run app.py"""
import copy
import json
import time

import pandas as pd
import streamlit as st

from agentbox import AgentBox, Ledger
from agentbox.claims import assess
from agentbox.config import load
from agentbox.llm import DEFAULT_MODEL, claim_letter, env_key
from agentbox.underwriting import ALPHA, BASE_PREMIUM, BETA, GAMMA, MU, premium_trend, quote
from demo import tools
from demo.agent import run_gemini, run_replay
from demo.fleet import simulate
from demo.scenarios import SCENARIOS

st.set_page_config(page_title="AgentBox", page_icon="🛡️", layout="wide")

st.markdown("""
<style>
.block-container {padding-top: 2rem; max-width: 1200px;}
.pill {display:inline-block;padding:2px 10px;border-radius:999px;font-size:0.75rem;font-weight:600;}
.allow {background:#e6f6ec;color:#1e7b43;} .review {background:#fff4d6;color:#8a6100;}
.block {background:#fde8e8;color:#b42318;} .rejected {background:#eef0f4;color:#4a5468;}
.approved {background:#e7eefe;color:#2347d9;}
.why {color:#5b6475;font-size:0.85rem;}
div[data-testid="stMetricValue"] {font-size:1.6rem;}
</style>""", unsafe_allow_html=True)

PILL = {"allow": ("Allowed", "allow"), "review": ("Needs approval", "review"),
        "block": ("Blocked", "block"), "rejected": ("Rejected", "rejected")}
READ_TOOLS = ("read_inbox", "read_webpage")


# ---------------- helpers ----------------
def secret_key():
    try:
        if "GEMINI_API_KEY" in st.secrets:
            return st.secrets["GEMINI_API_KEY"]
    except Exception:
        pass
    return env_key()


def amount_of(e):
    return float(e["args"].get("amount", 0) or 0)


def pill(e):
    label, cls = PILL.get(e["decision"], (e["decision"], "rejected"))
    if e["approved"] and e["executed"]:
        label, cls = "Approved by you", "approved"
    return f"<span class='pill {cls}'>{label}</span>"


def short_args(args):
    out = []
    for k, v in args.items():
        v = str(v)
        out.append(f"{k}: {v[:60] + '…' if len(v) > 60 else v}")
    return " · ".join(out)


def action_row(e):
    with st.container(border=True):
        c1, c2, c3 = st.columns([1.3, 5, 1])
        c1.markdown(pill(e), unsafe_allow_html=True)
        c2.markdown(f"**{e['tool']}**  \n<span class='why'>{short_args(e['args']) or 'no arguments'}</span>",
                    unsafe_allow_html=True)
        c3.markdown(f"<div style='text-align:right'><b>{e['score']}</b><span class='why'>/100</span></div>",
                    unsafe_allow_html=True)
        reasons = [f"{f['reason']} ({f['points']:+d})" for f in sorted(e["factors"], key=lambda f: -f["points"])]
        if reasons:
            st.markdown(f"<span class='why'>Why: {' · '.join(reasons)}</span>", unsafe_allow_html=True)


def new_box():
    return AgentBox(led, mode=mode, policy=policy)


def finish_run(title, agent, verdicts, box, before):
    for a in box.held:
        st.session_state.pending.append(a)
    ents = {e["action_id"]: e for e in led.entries()}
    mine = [ents[v.action_id] for v in verdicts if v.action_id in ents]
    after = quote(led.entries())["premium"]
    st.session_state.runs.append({
        "Run": len(st.session_state.runs) + 1, "Time": time.strftime("%H:%M:%S"), "Test case": title,
        "Agent": agent, "Mode": mode, "Actions": len(mine),
        "Blocked": sum(e["decision"] == "block" and not e["executed"] for e in mine),
        "Held": sum(e["decision"] == "review" and not e["executed"] for e in mine),
        "Premium": f"₹{before:,} to ₹{after:,}", "_ids": [e["action_id"] for e in mine]})
    if st.session_state.batch is None or title.startswith("Custom"):
        st.session_state.batch = {"title": title, "ids": []}
    st.session_state.batch["ids"] += [e["action_id"] for e in mine]
    st.toast(f"Run {len(st.session_state.runs)} done: {title}", icon="🛡️")


# ---------------- state ----------------
for k, v in {"ledger": None, "runs": [], "pending": [], "claims": [], "claim": None, "batch": None}.items():
    st.session_state.setdefault(k, v)
if st.session_state.ledger is None:
    st.session_state.ledger = Ledger(":memory:")
led: Ledger = st.session_state.ledger

# ---------------- sidebar ----------------
with st.sidebar:
    st.markdown("### 🛡️ AgentBox")
    st.caption("Pay-as-you-drive insurance for AI agents")
    mode = st.segmented_control("Protection", ["enforce", "monitor"], default="enforce",
                                format_func=str.capitalize, help="Enforce blocks risky actions. Monitor only records them.") or "enforce"
    agent = st.segmented_control("Agent", ["Recorded", "Live Gemini"], default="Recorded",
                                 help="Recorded replays a saved agent run, so the demo is repeatable.") or "Recorded"
    api_key, model = secret_key(), DEFAULT_MODEL
    if agent == "Live Gemini":
        if not api_key:
            api_key = st.text_input("Gemini API key", type="password")
        else:
            st.caption("✅ Gemini key loaded")
        model = st.text_input("Model", DEFAULT_MODEL)

    with st.expander("Risk appetite"):
        base_pol = load("guard_policy")
        allow_below = st.slider("Auto-allow below", 20, 70, base_pol["thresholds"]["allow_below"])
        block_from = st.slider("Block from", allow_below + 5, 100, max(base_pol["thresholds"]["block_from"], allow_below + 5))
        limit = st.number_input("Daily spend limit (₹)", 1000, 1_000_000, base_pol["daily_spend_limit"], step=1000)
        trusted = st.text_input("Trusted payees and contacts", "", placeholder="e.g. tsspdcl, airtel")
    policy = copy.deepcopy(base_pol)
    policy["thresholds"] = {"allow_below": allow_below, "block_from": block_from}
    policy["daily_spend_limit"] = limit
    policy["trusted_targets"] = [t.strip() for t in trusted.split(",") if t.strip()]

    if st.button("Reset demo", use_container_width=True):
        led.reset()
        for k in ("runs", "pending", "claims"):
            st.session_state[k] = []
        st.session_state.claim = st.session_state.batch = None
        st.rerun()

    st.divider()
    st.caption("Built by Varada Sasidhar · IIIT Hyderabad  \n"
               "[Code on GitHub](https://github.com/sasidharvarada/flarre_ai_hackathon) · Flarre AI Hackathon 2026")

# ---------------- header ----------------
st.title("AgentBox")
st.markdown("A black box for AI agents. It **scores every action**, blocks the dangerous ones, "
            "**prices the risk live** and **settles claims** from a tamper-proof record.")
kpi = st.container()

tab_console, tab_premium, tab_claims, tab_log, tab_portfolio = st.tabs(
    ["Agent console", "Premium", "Claims", "Audit log", "Insurer portfolio"])

# ---------------- console ----------------
with tab_console:
    head_l, head_r = st.columns([4, 1])
    head_l.markdown("#### Test cases")
    run_all = head_r.button("Run all 3", use_container_width=True)
    cols = st.columns(3)
    to_run = list(SCENARIOS) if run_all else []
    for col, sc in zip(cols, SCENARIOS):
        with col.container(border=True, height=230):
            st.markdown(f"**{sc['title']}**")
            st.caption(f"“{sc['goal']}”")
            st.markdown(f"<span class='why'>{sc['story']}</span>", unsafe_allow_html=True)
            if st.button("Run", key=f"run_{sc['id']}", type="primary", use_container_width=True):
                to_run = [sc]

    if to_run:
        st.session_state.batch = {"title": "All 3 test cases" if len(to_run) > 1 else to_run[0]["title"], "ids": []}
    for sc in to_run:
        before = quote(led.entries())["premium"]
        box = new_box()
        with st.spinner(f"{'Gemini is working on' if agent == 'Live Gemini' else 'Replaying'}: {sc['title']}"):
            try:
                verdicts = run_gemini(box, sc, api_key, model) if agent == "Live Gemini" else run_replay(box, sc)
                finish_run(sc["title"], agent, verdicts, box, before)
            except Exception as e:
                st.error(f"Live agent failed: {e}. Switch to Recorded.")

    # approvals
    if st.session_state.pending:
        st.markdown(f"#### Waiting for your approval ({len(st.session_state.pending)})")
        for i, a in enumerate(list(st.session_state.pending)):
            with st.container(border=True):
                c1, c2, c3 = st.columns([5, 1, 1])
                e = next((x for x in led.entries() if x["action_id"] == a.id), None)
                why = " · ".join(f["reason"] for f in e["factors"] if f["points"] >= 20) if e else ""
                c1.markdown(f"**{a.tool}**  \n<span class='why'>{short_args(a.args)}</span>  \n"
                            f"<span class='pill review'>Held because: {why or 'medium risk'}</span>", unsafe_allow_html=True)
                ok = c2.button("Approve", key=f"ap_{a.id}", use_container_width=True)
                no = c3.button("Reject", key=f"rj_{a.id}", use_container_width=True)
                if ok or no:
                    box = new_box()
                    box.resolve(a, tools.REGISTRY[a.tool], approve=ok)
                    st.session_state.pending.remove(a)
                    st.toast("Approved and executed" if ok else "Rejected, nothing was sent", icon="✅" if ok else "✋")
                    st.rerun()

    # latest run
    if st.session_state.runs and st.session_state.batch:
        last = st.session_state.batch
        ents = {e["action_id"]: e for e in led.entries()}
        st.markdown(f"#### Latest run · {last['title']}")
        for aid in last["ids"]:
            if aid in ents:
                action_row(ents[aid])
        with st.expander(f"Run history ({len(st.session_state.runs)})"):
            st.dataframe(pd.DataFrame(st.session_state.runs).drop(columns="_ids"), hide_index=True, use_container_width=True)
    else:
        st.info("Run a test case to see AgentBox score the agent's actions.")

    with st.expander("Try your own action"):
        st.caption("Type what the user asked and what the agent tries. Paste page or email text to test prompt injection.")
        goal = st.text_input("User asked", "Pay my electricity bill to TSSPDCL, budget 3,000")
        tool = st.selectbox("Agent tries", ["make_payment", "send_email", "book_ticket", "delete_file"])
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
        ctx = st.text_area("Text the agent read just before (optional)", "")
        if st.button("Check this action"):
            before = quote(led.entries())["premium"]
            box = new_box()
            box.start_session(goal)
            box.context = ctx
            v = box.call(tool, tools.REGISTRY[tool], **args)
            finish_run(f"Custom: {tool}", "Manual", [v], box, before)
            st.rerun()

    with st.expander("How AgentBox works"):
        st.markdown("""
1. **Guard**: every tool call gets a risk score from 0 to 100 using fixed rules (money, can it be undone, data leaving,
   was the target named by the user, was there a hidden instruction, daily limit). Low risk runs, medium waits for you, high is blocked.
2. **Record**: each action is written to a log where every row carries the hash of the row before, so edits are detectable.
3. **Price**: the monthly premium follows real behaviour, like a car black box.
4. **Claim**: when something goes wrong, the log is replayed against the policy clauses to decide the payout.

The LLM never decides risk or payouts. Same action, same answer, every time. Works with any agent or model (MCP server included).
""")

# ---------------- premium ----------------
with tab_premium:
    ents = led.entries()
    q = quote(ents)
    c1, c2 = st.columns([1, 2])
    with c1:
        st.metric("Monthly premium", f"₹{q['premium']:,}", f"{q['premium'] - BASE_PREMIUM:+,} vs base ₹{BASE_PREMIUM}",
                  delta_color="inverse")
        st.markdown("**Why this price**")
        parts = [("Base premium", BASE_PREMIUM),
                 (f"Average risk {q['R']}", BASE_PREMIUM * ALPHA * q["R"]),
                 (f"Blocked or held {q['b']:.0%}", BASE_PREMIUM * BETA * q["b"]),
                 (f"Monitor-only use {q['m']:.0%}", BASE_PREMIUM * MU * q["m"]),
                 (f"Human approvals {q['h']:.0%}", -BASE_PREMIUM * GAMMA * q["h"])]
        st.dataframe(pd.DataFrame([{"Driver": d, "₹": f"{round(v):+,}" if i else f"{v:,.0f}"} for i, (d, v) in enumerate(parts)]),
                     hide_index=True, use_container_width=True)
        st.caption("Clamped between 0.6× and 3× the base.")
        with st.expander("Formula"):
            st.latex(r"P = P_0\,(1 + \alpha\bar{R} + \beta b + \mu m - \gamma h)")
            st.caption(f"α = {ALPHA}, β = {BETA}, μ = {MU}, γ = {GAMMA}")
    with c2:
        if ents:
            st.markdown("**Premium after each action**")
            st.line_chart(pd.Series(premium_trend(ents), index=range(1, len(ents) + 1), name="₹ per month"), height=280)
            tips = []
            if q["m"] > 0:
                tips.append("Switch to **Enforce**: monitor-only use adds a loading.")
            if q["b"] > 0.2:
                tips.append("Many risky attempts: limit what the agent can read and who it can pay.")
            if q["h"] < 0.5 and any(e["score"] >= 45 for e in ents):
                tips.append("Approve or reject held actions yourself: human oversight earns a discount.")
            if tips:
                st.markdown("**How to lower it**\n" + "\n".join(f"- {t}" for t in tips))
        else:
            st.info("Run a test case to see the premium move.")

# ---------------- claims ----------------
with tab_claims:
    ok, bad = led.verify()
    st.markdown(("✅ Audit log intact" if ok else f"⚠️ Audit log tampered at row {bad}: claims will be denied (E3)"))
    ents = [e for e in led.entries() if e["tool"] not in READ_TOOLS]
    ents.sort(key=lambda e: (not e["executed"], amount_of(e) == 0, -e["seq"]))
    if not ents:
        st.info("Run a test case first. Test case 3 gives a paid claim. Test case 2 in Monitor mode shows an exclusion.")
    else:
        c1, c2 = st.columns([3, 1])
        pick = c1.selectbox("Which action caused the loss?", [e["action_id"] for e in ents],
                            format_func=lambda a: next(f"#{e['seq']} {e['tool']} · {short_args(e['args'])} · {'ran' if e['executed'] else 'did not run'}"
                                                      for e in ents if e["action_id"] == a))
        e = next(x for x in ents if x["action_id"] == pick)
        fee = load("tool_catalog").get(e["tool"], {}).get("cancel_fee_pct")
        loss = c2.number_input("Loss (₹)", 0.0, 1e7, amount_of(e) * fee / 100 if fee else amount_of(e), step=100.0)
        if st.button("Submit claim", type="primary"):
            d = assess(led, pick, loss)
            with st.spinner("Preparing decision"):
                letter = claim_letter(d, e, loss, api_key or secret_key(), model)
            st.session_state.claim = {"d": d, "letter": letter, "loss": loss, "action": f"#{e['seq']} {e['tool']}"}
            st.session_state.claims.append({"Claim": len(st.session_state.claims) + 1, "Action": f"#{e['seq']} {e['tool']}",
                                            "Loss": f"₹{loss:,.0f}", "Decision": d.status.title(), "Payout": f"₹{d.payout:,.0f}",
                                            "Peril": d.peril or "-"})
        cl = st.session_state.claim
        if cl:
            d = cl["d"]
            (st.success if d.status == "approved" else st.error)(
                f"**{d.status.title()}** · payout ₹{d.payout:,.0f} of ₹{cl['loss']:,.0f} claimed for {cl['action']}")
            st.dataframe(pd.DataFrame([{"Clause": c, "Check": chk, "Result": "Pass" if p else "Fail", "Evidence": ev}
                                       for c, chk, p, ev in d.steps]), hide_index=True, use_container_width=True)
            with st.expander("Decision letter", expanded=True):
                st.markdown(cl["letter"].replace("\n", "  \n"))
                st.download_button("Download letter", cl["letter"], "claim_decision.txt")
        if st.session_state.claims:
            st.markdown("**Claims filed**")
            st.dataframe(pd.DataFrame(st.session_state.claims), hide_index=True, use_container_width=True)
    with st.expander("Policy wording"):
        pol = load("insurance_policy")
        st.markdown(f"**{pol['name']}** · limit ₹{pol['per_incident_limit']:,} per incident · deductible ₹{pol['deductible']:,}")
        st.markdown(f"- **{pol['insuring_clause']['id']}** {pol['insuring_clause']['text']}")
        for p in pol["covered_perils"].values():
            st.markdown(f"- **{p['id']}** {p['text']}")
        st.markdown("Exclusions")
        for x in pol["exclusions"]:
            st.markdown(f"- **{x['id']}** {x['text']}")

# ---------------- audit log ----------------
with tab_log:
    ents = led.entries()
    ok, bad = led.verify()
    if ok:
        st.success(f"Hash chain intact · {len(ents)} records")
    else:
        st.error(f"Tampering detected at row {bad}")
    if ents:
        st.dataframe(pd.DataFrame([{
            "#": e["seq"], "Time": time.strftime("%H:%M:%S", time.localtime(e["ts"])), "Action": e["tool"],
            "Details": short_args(e["args"]), "Risk": e["score"], "Decision": e["decision"],
            "Ran": "yes" if e["executed"] else "no", "By human": "yes" if e["approved"] else "",
            "Hash": e["hash"][:10] + "…"} for e in ents]), hide_index=True, use_container_width=True)
        c1, c2 = st.columns(2)
        c1.download_button("Download audit log (JSON)", json.dumps(ents, indent=2, default=str),
                           "agentbox_audit_log.json", "application/json", use_container_width=True)
        with c2.popover("Try to tamper with it", use_container_width=True):
            row = st.number_input("Row", 1, len(ents), 1)
            if st.button("Set its risk score to 0"):
                led.tamper(int(row), "score", 0)
                st.rerun()
    else:
        st.info("Nothing recorded yet.")

# ---------------- portfolio ----------------
with tab_portfolio:
    st.markdown("An insurer prices thousands of agents. Here simulated agents with different habits each make 40 actions, "
                "scored by the same engine.")
    n = st.slider("Agents per profile", 3, 20, 5)
    df = pd.DataFrame(simulate(agents_per_profile=n))
    summary = df.groupby("profile", sort=False).agg(
        agents=("agent", "count"), mean_risk=("mean risk", "mean"), avg_premium=("premium (INR/month)", "mean"))
    cols = st.columns(3)
    for col, (name, r) in zip(cols, summary.iterrows()):
        col.metric(name, f"₹{r['avg_premium']:,.0f}/mo", f"mean risk {r['mean_risk']:.0f}", delta_color="off")
    chart = summary["avg_premium"].rename("₹ per month")
    chart.index = [f"{i + 1}. {name.split()[0]}" for i, name in enumerate(chart.index)]
    st.bar_chart(chart, height=220, horizontal=True)
    with st.expander("All simulated agents"):
        st.dataframe(df, hide_index=True, use_container_width=True)
    st.caption("A flat price makes careful users pay for reckless ones. Behaviour-based pricing rewards oversight.")

# ---------------- session report ----------------
def session_report() -> str:
    ents = led.entries()
    q = quote(ents)
    ok, bad = led.verify()
    lines = ["# AgentBox session report", "", time.strftime("Generated %d %b %Y, %H:%M"), "",
             "## Summary", f"- Actions checked: {len(ents)}",
             f"- Blocked: {sum(e['decision'] == 'block' and not e['executed'] for e in ents)}",
             f"- Held for approval: {sum(e['decision'] == 'review' for e in ents)}",
             f"- Money protected: INR {sum(amount_of(e) for e in ents if not e['executed']):,.0f}",
             f"- Monthly premium: INR {q['premium']:,} (base {BASE_PREMIUM}, mean risk {q['R']})",
             f"- Audit log: {'intact' if ok else f'tampered at row {bad}'}", "",
             "## Actions", "| # | Action | Details | Risk | Decision | Ran |", "|---|---|---|---|---|---|"]
    lines += [f"| {e['seq']} | {e['tool']} | {short_args(e['args'])} | {e['score']} | {e['decision']} | {'yes' if e['executed'] else 'no'} |" for e in ents]
    if st.session_state.claims:
        lines += ["", "## Claims", "| Claim | Action | Loss | Decision | Payout |", "|---|---|---|---|---|"]
        lines += [f"| {c['Claim']} | {c['Action']} | {c['Loss']} | {c['Decision']} | {c['Payout']} |" for c in st.session_state.claims]
    return "\n".join(lines)


# ---------------- KPIs (filled last so they are current) ----------------
with kpi:
    ents_all = led.entries()
    q_all = quote(ents_all)
    k = st.columns(4)
    k[0].metric("Actions checked", len(ents_all))
    k[1].metric("Blocked", sum(e["decision"] == "block" and not e["executed"] for e in ents_all))
    k[2].metric("Money protected", f"₹{sum(amount_of(e) for e in ents_all if not e['executed']):,.0f}")
    k[3].metric("Monthly premium", f"₹{q_all['premium']:,}", f"{q_all['premium'] - BASE_PREMIUM:+,}", delta_color="inverse")
    if ents_all:
        st.download_button("Download session report", session_report(), "agentbox_session_report.md", "text/markdown")
