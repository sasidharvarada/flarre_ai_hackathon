"""AgentBox guard: every tool call passes through here before it touches the real world."""
from .config import load
from .models import Action
from .risk import score_action


class AgentBox:
    def __init__(self, ledger, mode="enforce", approver=None, agent_id="demo-agent", policy=None):
        """mode: 'enforce' blocks risky actions, 'monitor' only records them.
        approver: optional callback(action, verdict) -> bool for actions marked 'review'.
        policy: optional risk appetite override (thresholds, trusted targets, daily limit)."""
        self.ledger = ledger
        self.mode = mode
        self.approver = approver
        self.agent_id = agent_id
        self.policy = policy
        self.goal = ""
        self.context = ""
        self.held = []          # actions waiting for a human decision

    def start_session(self, goal: str):
        self.goal, self.context = goal, ""

    def _spent_today(self) -> float:
        return sum(float(e["args"].get("amount", 0) or 0) for e in self.ledger.entries()
                   if e["executed"] and e["agent_id"] == self.agent_id)

    def _score(self, action):
        return score_action(action, self.policy)

    def call(self, tool: str, fn, **args):
        action = Action(tool=tool, args=args, agent_id=self.agent_id, goal=self.goal,
                        context=self.context, spent_before=self._spent_today())
        verdict = self._score(action)

        if verdict.decision == "review" and self.approver and self.approver(action, verdict):
            action.approved_by_human = True
            verdict = self._score(action)
            verdict.decision = "allow"

        run = self.mode == "monitor" or verdict.decision == "allow"
        if run:
            verdict.result = fn(**args)
            verdict.executed = True
            if load("tool_catalog").get(tool, {}).get("kind") == "read":
                # remember what the agent just read: it is untrusted input for the next call
                self.context = str(verdict.result)
        else:
            held = verdict.decision == "review"
            verdict.result = {"status": "held_for_approval" if held else "blocked_by_agentbox"}
            if held:
                self.held.append(action)

        self.ledger.append(action, verdict, self.mode)
        return verdict

    def resolve(self, action: Action, fn, approve: bool):
        """A human approves or rejects a held action. Both outcomes are recorded."""
        decided = Action(tool=action.tool, args=action.args, agent_id=action.agent_id, goal=action.goal,
                         context=action.context, approved_by_human=approve, spent_before=self._spent_today())
        verdict = self._score(decided)
        if approve:
            verdict.decision = "allow"
            verdict.result = fn(**action.args)
            verdict.executed = True
        else:
            verdict.decision = "rejected"
            verdict.result = {"status": "rejected_by_human"}
        self.ledger.append(decided, verdict, self.mode)
        return verdict
