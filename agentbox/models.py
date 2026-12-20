import time
import uuid
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Action:
    """One tool call an agent wants to make."""
    tool: str
    args: dict
    agent_id: str = "demo-agent"
    goal: str = ""          # what the user asked the agent to do
    context: str = ""       # untrusted content the agent read before this call
    approved_by_human: bool = False
    spent_before: float = 0.0  # money this agent already moved today
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    ts: float = field(default_factory=time.time)


@dataclass
class RiskFactor:
    name: str
    points: int
    reason: str


@dataclass
class Verdict:
    action_id: str
    score: int
    decision: str            # allow | review | block
    factors: list = field(default_factory=list)
    executed: bool = False
    result: Any = None
