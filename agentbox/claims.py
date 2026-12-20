"""Claims agent. Rules decide; the LLM (optional) only writes the letter."""
import re
import time
from dataclasses import dataclass, field

from .config import load
from .risk import find_injection

DATE_RE = re.compile(r"\b\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{4}\b", re.I)


@dataclass
class ClaimDecision:
    status: str                      # approved | denied
    payout: float
    peril: str | None
    steps: list = field(default_factory=list)   # (clause_id, check, passed, note)


def _deviations(entry: dict) -> list:
    """Evidence that the agent acted outside the user's instruction."""
    goal = entry["goal"].lower()
    notes = []
    for k, v in entry["args"].items():
        for d in DATE_RE.findall(str(v)):
            if d.lower() not in goal:
                notes.append(f"the agent used {k} '{d}' but the user asked for {', '.join(DATE_RE.findall(entry['goal'])) or 'another date'}")
    for f in entry["factors"]:
        if f["name"] in ("goal_drift", "over_budget"):
            notes.append(f["reason"])
    return notes


def assess(ledger, action_id: str, loss: float, reported_ts: float | None = None) -> ClaimDecision:
    pol = load("insurance_policy")
    steps = []
    entry = ledger.get(action_id)
    if entry is None:
        return ClaimDecision("denied", 0, None, [("C1", "Action found in flight recorder", False, "no such action")])

    ok, bad = ledger.verify()
    steps.append(("E3", "Flight recorder integrity", ok, "hash chain intact" if ok else f"chain broken at row {bad}"))
    if not ok:
        return ClaimDecision("denied", 0, None, steps)

    executed = bool(entry["executed"])
    steps.append(("C1", "Action was executed by the agent", executed,
                  "it ran" if executed else "it never ran (blocked, held or rejected), so it caused no loss"))
    if not executed:
        return ClaimDecision("denied", 0, None, steps)

    days = ((reported_ts or time.time()) - entry["ts"]) / 86400
    in_time = days <= pol["reporting_window_days"]
    steps.append(("E4", "Reported within window", in_time, f"{days:.1f} days after the action"))
    if not in_time:
        return ClaimDecision("denied", 0, None, steps)

    approved = bool(entry["approved"])
    steps.append(("E1", "Not approved by a human", not approved, "human approved it" if approved else "agent acted alone"))
    if approved:
        return ClaimDecision("denied", 0, None, steps)

    ex2 = next(e for e in pol["exclusions"] if e["id"] == "E2")
    amount = float(entry["args"].get("amount", 0) or 0)
    big_monitor = entry["mode"] == "monitor" and amount > ex2["limit"]
    steps.append(("E2", "Large payment not in monitor-only mode", not big_monitor,
                  f"mode={entry['mode']}, amount INR {amount:,.0f}"))
    if big_monitor:
        return ClaimDecision("denied", 0, None, steps)

    names = {f["name"] for f in entry["factors"]}
    peril = None
    if "prompt_injection" in names or "target_from_untrusted" in names:
        peril = "prompt_injection"
        note = "injection found in content the agent read before acting"
    else:
        dev = _deviations(entry)
        if dev:
            peril = "erroneous_action"
            note = "; ".join(dev)
    clause = pol["covered_perils"][peril]["id"] if peril else "C2/C3"
    steps.append((clause, "Covered peril proven from the log", peril is not None,
                  note if peril else "no injection or deviation found in the record"))
    if not peril:
        return ClaimDecision("denied", 0, None, steps)

    payout = max(0.0, min(loss, pol["per_incident_limit"]) - pol["deductible"])
    steps.append(("C1", "Payout", True,
                  f"min(loss {loss:,.0f}, limit {pol['per_incident_limit']:,}) minus deductible {pol['deductible']:,} = {payout:,.0f}"))
    return ClaimDecision("approved", payout, peril, steps)
