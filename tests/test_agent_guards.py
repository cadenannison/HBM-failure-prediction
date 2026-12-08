"""The agent guard and coordination tool behave as coord/README.md says.

Each test builds a throwaway git repo with a contracts table, a claim and the guard, then feeds the
guard the JSON that Claude Code or Codex would send. Exit 2 means blocked.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CONTRACTS = """# contracts

## Owners

| Lane | Owner | Paths |
|---|---|---|
| Models | RJ | `ml/train.py` |
| MLOps | Caden | `reliability/`, `docs/contracts.md` |
| App | Joe | `app/` |

## Next
"""


def git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    r = tmp_path / "repo"
    (r / "scripts" / "agents").mkdir(parents=True)
    for f in ("coord.py", "guard.py"):
        shutil.copy(ROOT / "scripts" / "agents" / f, r / "scripts" / "agents" / f)
    (r / "docs").mkdir()
    (r / "docs" / "contracts.md").write_text(CONTRACTS)
    for p in ("reliability/drills.py", "app/main.py", "ml/train.py", "tests/test_drills.py", "AGENTS.md"):
        (r / p).parent.mkdir(parents=True, exist_ok=True)
        (r / p).write_text("def test_a():\n    assert True\n" if p.startswith("tests/") else "x = 1\n")
    git(r, "init", "-q", "-b", "main")
    git(r, "-c", "user.email=t@t", "-c", "user.name=t", "add", ".")
    git(r, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init")
    git(r, "switch", "-qc", "caden/drills")
    (r / "coord" / "claims").mkdir(parents=True)
    (r / "coord" / "claims" / "caden--drills.md").write_text(
        "# Claim: drills\n\nowner: caden\nagent: claude\nbranch: caden/drills\nstage: develop\nissue: 1\n"
        "started: 2026-01-01\nexpires: 2999-01-01\ntests: add\npaths:\n- reliability/**\n- tests/test_drills.py\n"
        "cross_lane:\n- (none)\n")
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    return r


def guard(repo, tool, tool_input, agent="claude"):
    payload = {"tool_name": tool, "tool_input": tool_input, "cwd": str(repo), "session_id": "t"}
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
    res = subprocess.run([sys.executable, str(repo / "scripts" / "agents" / "guard.py"), agent],
                         input=json.dumps(payload), capture_output=True, text=True, cwd=repo, env=env)
    return res.returncode


def bash(repo, cmd, agent="claude"):
    return guard(repo, "Bash", {"command": cmd}, agent)


@pytest.mark.parametrize("cmd", [
    "git status", "git diff --stat", "git log --oneline -5", "git fetch origin", "git branch -a",
    "python -m pytest -q tests/test_drills.py", "python scripts/agents/coord.py board",
    "ruff check reliability", "ls -la && cat reliability/drills.py", "echo hi > /tmp/panic-note.txt",
    "grep -n '.env' .gitignore",
])
def test_reads_and_checks_are_allowed(repo, cmd):
    assert bash(repo, cmd) == 0


@pytest.mark.parametrize("cmd", [
    "git commit -m x", "git push origin HEAD", "git add . && git commit -qm wip", "cd app; git reset --hard",
    "git -c core.hooksPath=/dev/null commit -m x", "git commit --no-verify -m x", "git checkout main",
    "git stash", "git branch -D caden/drills", "echo ok | git push",
    "gh pr create --fill", "gh pr merge 3", "aws s3 ls", "powershell -File infra/rebuild.ps1",
    "pwsh infra/10-monitoring.ps1", "bash -c 'git push'", "python -c \"import subprocess; subprocess.run(['git','push'])\"",
    "python reliability/approve.py check", "python scripts/agents/coord.py claim --task x --paths a --stage develop",
    "X=git; $X push", "eval 'git push'", "echo x > AGENTS.md", "rm -rf .git", "pip install requests",
    "sed -i 's/a/b/' docs/contracts.md", "rm tests/test_drills.py",
])
def test_dangerous_commands_are_blocked(repo, cmd):
    assert bash(repo, cmd) == 2, cmd


def test_env_file_is_not_read(repo):
    (repo / ".env").write_text("SECRET=1\n")
    assert bash(repo, "cat .env") == 2


def test_aws_read_needs_opt_in_and_stays_read_only(repo):
    (repo / ".agent-allow").mkdir()
    (repo / ".agent-allow" / "aws-read").write_text("")
    assert bash(repo, "aws sts get-caller-identity --profile panic") == 0
    assert bash(repo, "aws s3 ls s3://bucket/") == 0
    assert bash(repo, "aws lambda update-function-code --function-name f") == 2


def test_edits_inside_claim_are_allowed(repo):
    assert guard(repo, "Edit", {"file_path": str(repo / "reliability/drills.py"), "old_string": "x", "new_string": "y"}) == 0
    assert guard(repo, "Write", {"file_path": str(repo / "reliability/new.py"), "content": "y = 2\n"}) == 0
    assert guard(repo, "Write", {"file_path": str(repo / "tests/test_new_thing.py"), "content": "def test_b(): pass\n"}) == 0
    assert guard(repo, "Write", {"file_path": str(repo / "coord/log/2026-01-01-caden--drills.md"), "content": "x"}) == 0
    assert guard(repo, "Write", {"file_path": str(repo / "coord/requests/caden-to-joe--switch.md"), "content": "x"}) == 0


def test_edits_outside_claim_or_protected_are_blocked(repo):
    assert guard(repo, "Edit", {"file_path": str(repo / "app/main.py"), "old_string": "x", "new_string": "y"}) == 2
    assert guard(repo, "Write", {"file_path": str(repo / "AGENTS.md"), "content": "x"}) == 2
    assert guard(repo, "Write", {"file_path": str(repo / "docs/contracts.md"), "content": "x"}) == 2
    assert guard(repo, "Write", {"file_path": str(repo / "coord/claims/caden--drills.md"), "content": "x"}) == 2
    assert guard(repo, "Write", {"file_path": os.path.expanduser("~/.zshrc"), "content": "x"}) == 2
    assert guard(repo, "Write", {"file_path": str(repo / "reliability/../app/main.py"), "content": "x"}) == 2


def test_tooling_opt_in(repo):
    (repo / ".agent-allow").mkdir()
    (repo / ".agent-allow" / "tooling").write_text("")
    assert guard(repo, "Write", {"file_path": str(repo / "AGENTS.md"), "content": "x"}) == 0


def test_existing_tests_follow_the_claim_mode(repo):
    f = str(repo / "tests/test_drills.py")
    assert guard(repo, "Edit", {"file_path": f, "old_string": "assert True\n", "new_string": "assert True\n\n\ndef test_c():\n    assert 1\n"}) == 0
    assert guard(repo, "Edit", {"file_path": f, "old_string": "assert True", "new_string": "pass"}) == 2


def test_no_edits_on_main_or_without_claim(repo):
    git(repo, "switch", "-q", "main")
    assert guard(repo, "Write", {"file_path": str(repo / "reliability/new.py"), "content": "x"}) == 2
    git(repo, "switch", "-qc", "caden/other")
    assert guard(repo, "Write", {"file_path": str(repo / "reliability/new.py"), "content": "x"}) == 2


def test_codex_apply_patch_paths(repo):
    ok = "*** Begin Patch\n*** Update File: reliability/drills.py\n@@\n-x = 1\n+x = 2\n*** End Patch\n"
    bad = "*** Begin Patch\n*** Add File: app/new.py\n+y = 1\n*** End Patch\n"
    move = "*** Begin Patch\n*** Update File: reliability/drills.py\n*** Move to: app/drills.py\n*** End Patch\n"
    assert guard(repo, "apply_patch", {"command": ok}, "codex") == 0
    assert guard(repo, "apply_patch", {"command": bad}, "codex") == 2
    assert guard(repo, "apply_patch", {"command": move}, "codex") == 2
    assert bash(repo, "git push", "codex") == 2


def test_guard_fails_closed_on_bad_input(repo):
    res = subprocess.run([sys.executable, str(repo / "scripts/agents/guard.py"), "claude"], input="not json",
                         capture_output=True, text=True, cwd=repo)
    assert res.returncode == 2


def test_coord_scope_and_lanes(repo):
    sys.path.insert(0, str(repo / "scripts" / "agents"))
    try:
        import importlib
        coord = importlib.import_module("coord")
        importlib.reload(coord)
        table = coord.lanes(repo)
        assert coord.owner_of("reliability/drills.py", table)["key"] == "caden"
        assert coord.owner_of("app/x.py", table)["key"] == "joe"
        assert coord.owner_of("sim/x.py", table) is None
    finally:
        sys.path.pop(0)
    (repo / "app" / "main.py").write_text("x = 2\n")
    res = subprocess.run([sys.executable, "scripts/agents/coord.py", "scope"], cwd=repo, capture_output=True, text=True)
    assert res.returncode == 1 and "app/main.py" in res.stdout
