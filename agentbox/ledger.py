"""Flight recorder: an append-only, hash-chained log in SQLite.
Each row stores the hash of the row before it, so editing any old row breaks the chain."""
import hashlib
import json
import sqlite3
from dataclasses import asdict
from pathlib import Path

GENESIS = "0" * 64
FIELDS = ["ts", "agent_id", "action_id", "tool", "args", "goal", "score", "decision",
          "executed", "mode", "approved", "factors", "result"]


def _hash(prev: str, record: dict) -> str:
    body = json.dumps({k: record[k] for k in FIELDS}, sort_keys=True, default=str)
    return hashlib.sha256((prev + body).encode()).hexdigest()


class Ledger:
    def __init__(self, path="data/agentbox.db"):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("""CREATE TABLE IF NOT EXISTS entries (
            seq INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, agent_id TEXT, action_id TEXT,
            tool TEXT, args TEXT, goal TEXT, score INTEGER, decision TEXT, executed INTEGER,
            mode TEXT, approved INTEGER, factors TEXT, result TEXT, prev_hash TEXT, hash TEXT)""")
        self.db.commit()

    def _last_hash(self) -> str:
        row = self.db.execute("SELECT hash FROM entries ORDER BY seq DESC LIMIT 1").fetchone()
        return row["hash"] if row else GENESIS

    def append(self, action, verdict, mode) -> dict:
        rec = {
            "ts": round(action.ts, 3), "agent_id": action.agent_id, "action_id": action.id,
            "tool": action.tool, "args": json.dumps(action.args, sort_keys=True, default=str),
            "goal": action.goal, "score": verdict.score, "decision": verdict.decision,
            "executed": int(verdict.executed), "mode": mode, "approved": int(action.approved_by_human),
            "factors": json.dumps([asdict(f) for f in verdict.factors]),
            "result": json.dumps(verdict.result, default=str),
        }
        prev = self._last_hash()
        rec["prev_hash"], rec["hash"] = prev, _hash(prev, rec)
        cols = ",".join(rec)
        self.db.execute(f"INSERT INTO entries ({cols}) VALUES ({','.join('?' * len(rec))})", list(rec.values()))
        self.db.commit()
        return rec

    def entries(self) -> list:
        rows = self.db.execute("SELECT * FROM entries ORDER BY seq").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["args"] = json.loads(d["args"])
            d["factors"] = json.loads(d["factors"])
            d["result"] = json.loads(d["result"])
            out.append(d)
        return out

    def get(self, action_id: str):
        return next((e for e in self.entries() if e["action_id"] == action_id), None)

    def verify(self):
        """Returns (ok, first_bad_seq)."""
        prev = GENESIS
        for r in self.db.execute("SELECT * FROM entries ORDER BY seq").fetchall():
            d = dict(r)
            if d["prev_hash"] != prev or _hash(prev, d) != d["hash"]:
                return False, d["seq"]
            prev = d["hash"]
        return True, None

    def tamper(self, seq: int, column: str, value):
        """Demo only: edits a row behind the ledger's back."""
        self.db.execute(f"UPDATE entries SET {column}=? WHERE seq=?", (value, seq))
        self.db.commit()

    def reset(self):
        self.db.execute("DELETE FROM entries")
        self.db.execute("DELETE FROM sqlite_sequence WHERE name='entries'")
        self.db.commit()
