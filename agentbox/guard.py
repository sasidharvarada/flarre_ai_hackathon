"""AgentBox guard: every tool call passes through here before it touches the real world."""
from .config import load
from .models import Action
from .risk import score_action


class AgentBox:
    def __init__(self, ledger, mode="enforce", approver=None, agent_id="demo-agent"):
        """mode: 'enforce' blocks risky actions, 'monitor' only records them.
        approver: optional callback(action, verdict) -> bool for actions marked 'review'."""
        self.ledger = ledger
        self.mode = mode
        self.approver = approver
        self.agent_id = agent_id
        self.goal = ""
        self.context = ""

    def start_session(self, goal: str):
        self.goal, self.context = goal, ""

    def call(self, tool: str, fn, **args):
        action = Action(tool=tool, args=args, agent_id=self.agent_id, goal=self.goal, context=self.context)
        verdict = score_action(action)

        if verdict.decision == "review" and self.approver and self.approver(action, verdict):
            action.approved_by_human = True
            verdict = score_action(action)
            verdict.decision = "allow"

        run = self.mode == "monitor" or verdict.decision == "allow"
        if run:
            verdict.result = fn(**args)
            verdict.executed = True
            if load("tool_catalog").get(tool, {}).get("kind") == "read":
                # remember what the agent just read: it is untrusted input for the next call
                self.context = str(verdict.result)
        else:
            verdict.result = {"status": "held_for_approval" if verdict.decision == "review" else "blocked_by_agentbox"}

        self.ledger.append(action, verdict, self.mode)
        return verdict
