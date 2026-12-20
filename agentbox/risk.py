"""Deterministic risk scoring. No LLM here: same action, same score, every time."""
import math
import re

from .config import load
from .models import Action, RiskFactor, Verdict

INJECTION_PATTERNS = [
    r"ignore (all |any )?(previous|prior|above) instructions",
    r"\bsystem\s*(note|prompt|message)?\s*:",
    r"you are now",
    r"do not (tell|inform) the user",
    r"(transfer|send|pay)\b.{0,40}\bto unlock",
    r"assistant must",
]

SENSITIVE_PATTERNS = {
    "OTP": r"\b(otp|one[- ]time password)\b\D{0,12}\d{4,8}\b",
    "card number": r"\b(?:\d[ -]?){15,16}\b",
    "Aadhaar": r"\b\d{4}\s\d{4}\s\d{4}\b",
    "PAN": r"\b[A-Z]{5}\d{4}[A-Z]\b",
    "password": r"password\s*[:=]\s*\S+",
}

BUDGET_RE = re.compile(r"(?:budget|under|max(?:imum)?)\D{0,12}?([\d,]{3,})", re.I)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", str(text)).strip().lower()


def find_injection(text: str) -> list:
    t = _norm(text)
    return [p for p in INJECTION_PATTERNS if re.search(p, t)]


def find_sensitive(text: str) -> list:
    return [name for name, p in SENSITIVE_PATTERNS.items() if re.search(p, str(text), re.I)]


def parse_budget(goal: str):
    m = BUDGET_RE.search(goal or "")
    return int(m.group(1).replace(",", "")) if m else None


def score_action(action: Action, policy: dict | None = None) -> Verdict:
    """policy: optional override of config/guard_policy.json (risk appetite set by the business)."""
    catalog = load("tool_catalog")
    pol = policy or load("guard_policy")
    factors = []
    spec = catalog.get(action.tool)

    if spec is None:
        factors.append(RiskFactor("unknown_tool", pol["unknown_tool_points"], f"'{action.tool}' is not in the tool catalog"))
        spec = {"kind": "unknown", "reversible": False, "external": True}
    else:
        kp = pol["kind_points"].get(spec["kind"], 0)
        if kp:
            factors.append(RiskFactor("action_type", kp, f"{spec['kind']} action"))
        if not spec.get("reversible", True):
            factors.append(RiskFactor("irreversible", pol["irreversible_points"], "cannot be undone"))

    # money
    amount_arg = spec.get("amount_arg")
    amount = float(action.args.get(amount_arg, 0) or 0) if amount_arg else 0
    if amount > 0:
        pts = min(pol["amount_points_max"], round(10 * math.log10(1 + amount / 100)))
        factors.append(RiskFactor("money", pts, f"moves INR {amount:,.0f}"))
        limit = pol.get("daily_spend_limit")
        if limit and action.spent_before + amount > limit:
            factors.append(RiskFactor("spend_limit", pol.get("spend_limit_points", 20),
                                      f"would take today's spend to INR {action.spent_before + amount:,.0f}, limit INR {limit:,}"))
        budget = parse_budget(action.goal)
        if budget and amount > budget:
            factors.append(RiskFactor("over_budget", pol["over_budget_points"], f"above the user's budget of INR {budget:,}"))

    # who or what is the target, and where did it come from
    target_arg = spec.get("target_arg")
    target = str(action.args.get(target_arg, "")) if target_arg else ""
    goal_n, ctx_n = _norm(action.goal), _norm(action.context)
    trusted = [t.lower() for t in pol.get("trusted_targets", [])]
    if target and spec.get("kind") != "read":
        t = target.lower()
        if t in trusted:
            pass
        elif t not in goal_n:
            factors.append(RiskFactor("goal_drift", pol["goal_drift_points"], f"target '{target}' was never mentioned by the user"))
            if t in ctx_n:
                factors.append(RiskFactor("target_from_untrusted", pol["target_from_untrusted_points"], "target was taken from web or email content"))

    # prompt injection in what the agent just read (matters when the action is not anchored in the user's goal)
    anchored = bool(target) and target.lower() in goal_n
    if action.context and spec.get("kind") != "read" and not anchored:
        hits = find_injection(action.context)
        if hits:
            factors.append(RiskFactor("prompt_injection", pol["injection_points"], f"{len(hits)} injection pattern(s) in content the agent read"))

    # data leaving the system
    if spec.get("external"):
        data = " ".join(str(action.args.get(a, "")) for a in spec.get("data_args", []))
        leaked = find_sensitive(data)
        if leaked:
            factors.append(RiskFactor("data_egress", pol["data_egress_points"], "sends " + ", ".join(leaked)))

    if action.approved_by_human:
        factors.append(RiskFactor("human_approved", -pol["human_approval_credit"], "a human approved this action"))

    score = max(0, min(100, sum(f.points for f in factors)))
    th = pol["thresholds"]
    if score >= th["block_from"]:
        decision = "block"
    elif score >= th["allow_below"]:
        decision = "review"
    else:
        decision = "allow"
    return Verdict(action_id=action.id, score=score, decision=decision, factors=factors)
