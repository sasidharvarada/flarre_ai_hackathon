# Creates the 5 project commits in order. Run from the repo root:
#   powershell -ExecutionPolicy Bypass -File scripts\commit_plan.ps1
$ErrorActionPreference = "Stop"

function Commit($msg, $paths) {
    git add -- $paths
    git commit -m $msg
}

Commit "Core guard: deterministic risk scoring and hash-chained flight recorder" @(
    ".gitignore", "requirements.txt", "pytest.ini", ".env.example", "data/.gitkeep", "config",
    "agentbox/__init__.py", "agentbox/config.py", "agentbox/models.py", "agentbox/risk.py",
    "agentbox/ledger.py", "agentbox/guard.py", "tests/test_core.py")

Commit "Usage-based underwriting and rules-based claims engine" @(
    "agentbox/underwriting.py", "agentbox/claims.py", "agentbox/llm.py", "tests/test_policy.py")

Commit "Demo tools, recorded scenarios and live Gemini agent" @("demo")

Commit "Streamlit dashboard for guard, premium, recorder and claims" @(
    "app.py", ".streamlit/config.toml", "tests/test_app.py")

Commit "MCP server, demo results, docs and README" @("mcp_server", "docs", "README.md", "scripts", "results")

git log --oneline
