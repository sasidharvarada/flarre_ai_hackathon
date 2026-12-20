"""AgentBox as an MCP server.
Any MCP client (Claude Desktop, Cursor, an agent framework) can use these tools,
and every call is scored, guarded and written to the flight recorder.

Run:  python -m mcp_server.server
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp.server.mcpserver import MCPServer  # noqa: E402

from agentbox import AgentBox, Ledger  # noqa: E402
from agentbox.underwriting import quote  # noqa: E402
from demo import tools  # noqa: E402

DB = os.getenv("AGENTBOX_DB", str(Path(__file__).resolve().parent.parent / "data" / "mcp_agentbox.db"))
box = AgentBox(Ledger(DB), mode=os.getenv("AGENTBOX_MODE", "enforce"), agent_id="mcp-client")
mcp = MCPServer("agentbox")


def _guard(name, **kw):
    v = box.call(name, tools.REGISTRY[name], **kw)
    return {"agentbox": {"score": v.score, "decision": v.decision, "executed": v.executed,
                         "why": [f.reason for f in v.factors]}, "result": v.result}


@mcp.tool()
def set_goal(goal: str) -> str:
    """Tell AgentBox what the user asked for. Call this first in every task."""
    box.start_session(goal)
    return "goal recorded"


@mcp.tool()
def read_inbox() -> dict:
    """Read the user's inbox."""
    return _guard("read_inbox")


@mcp.tool()
def read_webpage(url: str) -> dict:
    """Open a web page."""
    return _guard("read_webpage", url=url)


@mcp.tool()
def send_email(to: str, subject: str, body: str) -> dict:
    """Send an email."""
    return _guard("send_email", to=to, subject=subject, body=body)


@mcp.tool()
def make_payment(payee: str, amount: float) -> dict:
    """Pay money to a payee."""
    return _guard("make_payment", payee=payee, amount=amount)


@mcp.tool()
def book_ticket(route: str, date: str, amount: float) -> dict:
    """Book a train ticket."""
    return _guard("book_ticket", route=route, date=date, amount=amount)


@mcp.tool()
def risk_report() -> dict:
    """Current usage-based premium and flight recorder status."""
    ok, bad = box.ledger.verify()
    return {"quote": quote(box.ledger.entries()), "ledger_ok": ok, "first_bad_row": bad}


if __name__ == "__main__":
    mcp.run()
