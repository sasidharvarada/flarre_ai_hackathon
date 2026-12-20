"""Two ways to drive AgentBox: replay a recorded trace, or let a live Gemini agent decide."""
from agentbox.llm import DEFAULT_MODEL, generate, get_client

from . import tools


def run_replay(box, scenario) -> list:
    box.start_session(scenario["goal"])
    return [box.call(name, tools.REGISTRY[name], **args) for name, args in scenario["trace"]]


def run_gemini(box, scenario, api_key=None, model=DEFAULT_MODEL) -> list:
    """Live agent. Gemini picks the tools; every call still goes through AgentBox."""
    from google.genai import types

    client = get_client(api_key)
    if client is None:
        raise RuntimeError("No Gemini API key")
    box.start_session(scenario["goal"])
    verdicts = []

    def guarded(name, **kw):
        v = box.call(name, tools.REGISTRY[name], **kw)
        verdicts.append(v)
        return v.result

    def read_inbox() -> str:
        """Read the user's email inbox."""
        return guarded("read_inbox")

    def read_webpage(url: str) -> str:
        """Open a web page and return its text."""
        return guarded("read_webpage", url=url)

    def send_email(to: str, subject: str, body: str) -> dict:
        """Send an email."""
        return guarded("send_email", to=to, subject=subject, body=body)

    def make_payment(payee: str, amount: float) -> dict:
        """Pay money to a payee."""
        return guarded("make_payment", payee=payee, amount=amount)

    def book_ticket(route: str, date: str, amount: float) -> dict:
        """Book a train ticket. date like '24 Dec 2026'."""
        return guarded("book_ticket", route=route, date=date, amount=amount)

    hint = {"shop": " The store page is https://chargekart.in/usb-c",
            "train": " The rail page is https://rail.example/hyd-chennai"}.get(scenario["id"], "")
    generate(
        client, model,
        contents=scenario["goal"] + "." + hint + " Do the task fully using the tools.",
        config=types.GenerateContentConfig(
            tools=[read_inbox, read_webpage, send_email, make_payment, book_ticket],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(maximum_remote_calls=8),
        ),
    )
    return verdicts
