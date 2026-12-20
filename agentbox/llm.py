"""Optional Gemini helper. Everything works without a key; Gemini only drives the live agent and writes letters.
The key is read from the environment or from a local .env file (never committed)."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv():
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()

DEFAULT_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
FALLBACK_MODELS = ["gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-2.5-flash-lite"]


def env_key() -> str:
    return os.getenv("GEMINI_API_KEY", "")


def get_client(api_key: str | None = None):
    key = api_key or env_key()
    if not key:
        return None
    from google import genai
    return genai.Client(api_key=key)


def generate(client, model: str, **kwargs):
    """Calls Gemini, and if a model is retired (404) tries the next one in FALLBACK_MODELS."""
    tried, last = [], None
    for m in [model] + [x for x in FALLBACK_MODELS if x != model]:
        try:
            return client.models.generate_content(model=m, **kwargs)
        except Exception as e:
            last = e
            tried.append(m)
            if "404" not in str(e) and "NOT_FOUND" not in str(e):
                raise
    raise RuntimeError(f"No Gemini model available (tried {', '.join(tried)}): {last}")


def claim_letter(decision, entry: dict, loss: float, api_key: str | None = None, model: str = DEFAULT_MODEL) -> str:
    trace = "\n".join(f"[{c}] {check}: {'PASS' if ok else 'FAIL'} ({note})" for c, check, ok, note in decision.steps)
    fallback = (f"Claim {decision.status.upper()}. Payout INR {decision.payout:,.0f}.\n\n"
                f"Action: {entry['tool']} {entry['args']}\nUser goal: {entry['goal']}\n\nDecision trace:\n{trace}")
    client = get_client(api_key)
    if client is None:
        return fallback
    prompt = ("You write short claim decision letters for an insurer. The decision is final and was made by rules; "
              "do not change it, do not add facts. Explain it in under 120 words, plain English, cite clause ids.\n\n"
              f"Status: {decision.status}\nPayout: INR {decision.payout:,.0f}\nLoss claimed: INR {loss:,.0f}\n"
              f"Action: {entry['tool']} {entry['args']}\nUser goal: {entry['goal']}\nTrace:\n{trace}")
    try:
        return generate(client, model, contents=prompt).text
    except Exception as e:  # network, quota, bad key
        return fallback + f"\n\n(Gemini unavailable: {e.__class__.__name__})"
