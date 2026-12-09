"""Light mode (Dec 8 decision): cross-lane claims are allowed and disclosed, agents write their own claims, and the
guard still blocks the things a person must say yes to. Same throwaway-repo style as test_agent_guards.py.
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
CLAIM = ("# Claim: {title}\n\nowner: {owner}\nagent: claude\nclaimed_by: agent\nbranch: {branch}\nstage: develop\n"
         "issue: 1\nstarted: 2026-01-01\nexpires: 2999-01-01\ntests: {tests}\npaths:\n{paths}\n")


def git(repo, *args):
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=repo, check=True,
                   capture_output=True)


def write_claim(repo, branch, paths, owner="caden", tests="new-only", title="task"):
    f = repo / "coord" / "claims" / (branch.replace("/", "--") + ".md")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(CLAIM.format(title=title, owner=owner, branch=branch, tests=tests,
                              paths="\n".join(f"- {p}" for p in paths)))
    return f


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    r = tmp_path / "repo"
    (r / "scripts" / "agents").mkdir(parents=True)
    for f in ("coord.py", "guard.py"):
        shutil.copy(ROOT / "scripts" / "agents" / f, r / "scripts" / "agents" / f)
    (r / "docs").mkdir()
    (r / "docs" / "contracts.md").write_text(CONTRACTS)
    for p in ("reliability/drills.py", "app/main.py", "ml/train.py", "tests/test_drills.py"):
        (r / p).parent.mkdir(parents=True, exist_ok=True)
        (r / p).write_text("def test_a():\n    assert True\n" if p.startswith("tests/") else "x = 1\n")
    git(r, "init", "-q", "-b", "main")
    git(r, "add", ".")
    git(r, "commit", "-qm", "init")
    git(r, "switch", "-qc", "caden/probe")
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    return r


def run_guard(repo, tool, tool_input):
    payload = {"tool_name": tool, "tool_input": tool_input, "cwd": str(repo), "session_id": "t"}
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
    return subprocess.run([sys.executable, str(repo / "scripts" / "agents" / "guard.py"), "claude"],
                          input=json.dumps(payload), capture_output=True, text=True, cwd=repo, env=env)


def guard(repo, tool, tool_input):
    return run_guard(repo, tool, tool_input).returncode


def coord(repo, *args, agent=False):
    env = {k: v for k, v in os.environ.items() if k not in ("PANIC_AGENT", "CLAUDE_PROJECT_DIR")}
    if agent:
        env["PANIC_AGENT"] = "claude"
    return subprocess.run([sys.executable, "scripts/agents/coord.py", *args], cwd=repo, capture_output=True,
                          text=True, env=env)


def claim_args(paths, task="probe"):
    return ["claim", "--task", task, "--stage", "develop", "--issue", "0", "--paths", paths]


# ---------------------------------------------------------------- cross-lane claims

def test_claim_with_another_lanes_path_is_accepted_with_an_fyi(repo):
    res = coord(repo, *claim_args("app/main.py"))
    assert res.returncode == 0, res.stdout + res.stderr
    assert "FYI: app/main.py is Joe's (App). Say so in the hand-back and the PR." in res.stdout
    assert "ok before" not in res.stdout and "CROSS-LANE" not in res.stdout
    text = (repo / "coord/claims/caden--probe.md").read_text()
    assert "- app/main.py" in text and "claimed_by: person" in text


def test_old_claims_with_cross_lane_still_parse(repo):
    f = write_claim(repo, "caden/probe", ["reliability/**"])
    f.write_text(f.read_text() + "cross_lane:\n- app/main.py\n")
    sys.path.insert(0, str(repo / "scripts" / "agents"))
    try:
        import importlib
        mod = importlib.import_module("coord")
        importlib.reload(mod)
        parsed = mod.parse_claim(f.read_text(), f.name)
    finally:
        sys.path.pop(0)
    assert parsed["problems"] == [] and parsed["cross_lane"] == ["app/main.py"]


def test_scope_passes_for_a_cross_lane_path_in_the_claim(repo):
    assert coord(repo, *claim_args("app/main.py")).returncode == 0
    (repo / "app" / "main.py").write_text("x = 2\n")
    res = coord(repo, "scope")
    assert res.returncode == 0, res.stdout
    assert "scope ok" in res.stdout


def test_guard_allows_a_claimed_cross_lane_edit(repo):
    write_claim(repo, "caden/probe", ["app/main.py"])
    assert guard(repo, "Edit", {"file_path": str(repo / "app/main.py"), "old_string": "x", "new_string": "y"}) == 0


def test_review_says_ping_these_owners(repo):
    (repo / "app" / "main.py").write_text("x = 2\n")
    res = coord(repo, "review", "--base", "main")
    assert res.returncode == 0
    assert "Ping these owners" in res.stdout and "must review" not in res.stdout


# ---------------------------------------------------------------- what the guard still blocks

def test_guard_still_blocks_edit_outside_the_claim(repo):
    write_claim(repo, "caden/probe", ["reliability/**"])
    res = run_guard(repo, "Edit", {"file_path": str(repo / "app/main.py"), "old_string": "x", "new_string": "y"})
    assert res.returncode == 2
    assert "outside this branch's claim" in res.stderr
    assert "add the path to the claim" in res.stderr
    assert "approval" not in res.stderr.lower() and "request" not in res.stderr.lower()


def test_guard_still_blocks_edit_on_main(repo):
    write_claim(repo, "caden/probe", ["reliability/**"])
    git(repo, "switch", "-q", "main")
    assert guard(repo, "Write", {"file_path": str(repo / "reliability/new.py"), "content": "x"}) == 2


@pytest.mark.parametrize("cmd", ["git commit -m x", "git push", "git push origin HEAD"])
def test_guard_still_blocks_commit_and_push(repo, cmd):
    assert guard(repo, "Bash", {"command": cmd}) == 2


def test_contracts_edit_needs_a_person_and_the_message_says_tell_the_lanes(repo):
    write_claim(repo, "caden/probe", ["docs/contracts.md"])
    res = run_guard(repo, "Write", {"file_path": str(repo / "docs/contracts.md"), "content": CONTRACTS + "x\n"})
    assert res.returncode == 2
    assert ".agent-allow/contracts" in res.stderr and "tell the lanes" in res.stderr
    assert "both approve" not in res.stderr
    (repo / ".agent-allow").mkdir()
    (repo / ".agent-allow" / "contracts").write_text("")
    assert guard(repo, "Write", {"file_path": str(repo / "docs/contracts.md"), "content": CONTRACTS + "x\n"}) == 0


def test_guard_still_blocks_a_removed_test_assertion(repo):
    write_claim(repo, "caden/probe", ["tests/test_drills.py"], tests="add")
    f = str(repo / "tests/test_drills.py")
    assert guard(repo, "Edit", {"file_path": f, "old_string": "    assert True\n", "new_string": "    pass\n"}) == 2
    grown = "    assert True\n\n\ndef test_b():\n    assert 1\n"
    assert guard(repo, "Edit", {"file_path": f, "old_string": "    assert True\n", "new_string": grown}) == 0


# ---------------------------------------------------------------- agents write their own claims

def test_agent_can_run_claim_and_board_but_not_setup(repo):
    assert guard(repo, "Bash", {"command": "python scripts/agents/coord.py board"}) == 0
    assert guard(repo, "Bash", {"command": "python scripts/agents/coord.py claim --task x --stage develop --paths a"}) == 0
    assert guard(repo, "Bash", {"command": "python scripts/agents/coord.py setup"}) == 2
    assert guard(repo, "Bash", {"command": "PANIC_AGENT= python scripts/agents/coord.py claim --task x"
                                           " --stage develop --paths a"}) == 2


def test_agent_writes_its_own_claim(repo):
    res = coord(repo, *claim_args("reliability/drills.py,app/main.py"), agent=True)
    assert res.returncode == 0, res.stdout + res.stderr
    text = (repo / "coord/claims/caden--probe.md").read_text()
    assert "claimed_by: agent" in text and "branch: caden/probe" in text
    assert "FYI: app/main.py is Joe's" in res.stdout
    board = coord(repo, "board", agent=True)
    assert "agent" in board.stdout and "caden/probe" in board.stdout


def test_agent_claim_again_adds_paths(repo):
    assert coord(repo, *claim_args("reliability/drills.py"), agent=True).returncode == 0
    assert coord(repo, *claim_args("ml/train.py"), agent=True).returncode == 0
    text = (repo / "coord/claims/caden--probe.md").read_text()
    assert "- reliability/drills.py" in text and "- ml/train.py" in text


def test_guard_lets_an_agent_write_only_its_own_claim_file(repo):
    own = repo / "coord/claims/caden--probe.md"
    body = CLAIM.format(title="t", owner="caden", branch="caden/probe", tests="new-only", paths="- reliability/**")
    assert guard(repo, "Write", {"file_path": str(own), "content": body}) == 0
    other = CLAIM.format(title="t", owner="joe", branch="joe/app", tests="new-only", paths="- app/**")
    assert guard(repo, "Write", {"file_path": str(repo / "coord/claims/joe--app.md"), "content": other}) == 2
    wrong_branch = CLAIM.format(title="t", owner="joe", branch="joe/app", tests="new-only", paths="- app/**")
    assert guard(repo, "Write", {"file_path": str(own), "content": wrong_branch}) == 2


def test_agent_cannot_edit_another_branchs_claim_or_delete_a_claim(repo):
    mine = write_claim(repo, "caden/probe", ["reliability/**"])
    theirs = write_claim(repo, "joe/app", ["app/**"], owner="joe")
    edit_theirs = {"file_path": str(theirs), "old_string": "app/**", "new_string": "app/x.py"}
    assert guard(repo, "Edit", edit_theirs) == 2
    assert guard(repo, "Bash", {"command": "rm coord/claims/joe--app.md"}) == 2
    assert guard(repo, "Bash", {"command": "rm coord/claims/caden--probe.md"}) == 2
    assert guard(repo, "Bash", {"command": f"echo x > {theirs}"}) == 2
    delete_own = f"*** Begin Patch\n*** Delete File: coord/claims/{mine.name}\n*** End Patch\n"
    assert guard(repo, "apply_patch", {"command": delete_own}) == 2


def test_agent_claim_that_overlaps_another_active_claim_is_refused(repo):
    git(repo, "switch", "-qc", "joe/app")
    write_claim(repo, "joe/app", ["app/**"], owner="joe", title="dashboard work")
    git(repo, "add", "coord")
    git(repo, "commit", "-qm", "claim: dashboard work")
    git(repo, "switch", "-q", "caden/probe")
    res = coord(repo, *claim_args("app/main.py"), agent=True)
    assert res.returncode == 1
    assert "joe/app" in res.stdout and "dashboard work" in res.stdout and "app/main.py" in res.stdout
    assert not (repo / "coord/claims/caden--probe.md").exists()
    # the guard refuses the same overlap when the claim is written by a direct edit
    body = CLAIM.format(title="t", owner="caden", branch="caden/probe", tests="new-only", paths="- app/main.py")
    refused = run_guard(repo, "Write", {"file_path": str(repo / "coord/claims/caden--probe.md"), "content": body})
    assert refused.returncode == 2 and "joe/app" in refused.stderr
    # a person is warned and the claim is still written
    person = coord(repo, *claim_args("app/main.py"))
    assert "OVERLAP" in person.stdout and (repo / "coord/claims/caden--probe.md").exists()


def test_edit_before_any_claim_says_board_then_claim(repo):
    res = run_guard(repo, "Write", {"file_path": str(repo / "reliability/new.py"), "content": "x"})
    assert res.returncode == 2
    assert "coord.py board" in res.stderr and "coord.py claim" in res.stderr
    assert res.stderr.index("coord.py board") < res.stderr.index("coord.py claim")
