"""Usage-based premium for an AI agent, like car telematics.

    P = P0 * (1 + alpha*R + beta*b + mu*m - gamma*h)

R: mean risk score of executed actions, b: share of actions blocked or held,
m: share of actions run in monitor-only mode, h: share of risky actions a human approved.
"""

BASE_PREMIUM = 999          # INR per agent per month
ALPHA, BETA, MU, GAMMA = 0.012, 0.8, 0.25, 0.3
FLOOR, CAP = 0.6, 3.0


def quote(entries: list, base: float = BASE_PREMIUM) -> dict:
    n = len(entries)
    if n == 0:
        return {"premium": base, "multiplier": 1.0, "R": 0, "b": 0, "m": 0, "h": 0, "n": 0}
    R = sum(e["score"] for e in entries) / n
    b = sum(1 for e in entries if not e["executed"]) / n
    m = sum(1 for e in entries if e["mode"] == "monitor") / n
    risky = [e for e in entries if e["score"] >= 45 or e["approved"]]
    h = sum(1 for e in risky if e["approved"]) / len(risky) if risky else 0
    mult = 1 + ALPHA * R + BETA * b + MU * m - GAMMA * h
    mult = max(FLOOR, min(CAP, mult))
    return {"premium": round(base * mult), "multiplier": round(mult, 3),
            "R": round(R, 1), "b": round(b, 3), "m": round(m, 3), "h": round(h, 3), "n": n}


def premium_trend(entries: list) -> list:
    """Premium after each logged action, for the live chart."""
    return [quote(entries[: i + 1])["premium"] for i in range(len(entries))]
