# PANIC team seed: Claude Code and Codex working in one repo at once

## Light mode (Dec 8 decision)

The team wants to build fast this week while still protecting each other's work, so the scaffold is a light
guardrail, not a gate. No branch protection yet. Every section below describes light mode. What changed:

1. **Any claim can list any file.** A claim may include paths in any lane with no approval step. `coord.py claim`
   prints an FYI line for each path in another lane ("FYI: app/dashboard.py is Joe's (...). Say so in the hand-back
   and the PR."). The `cross_lane:` claim field is optional and old claims still parse.
2. **Crossing lanes means saying so.** No `coord/requests/` file is needed. The agent lists every cross-lane file in
   its hand-back under "Touched other lanes". Request files stay as an optional way to ask another person for a change.
3. **Guard messages.** Outside the claim the guard still blocks, but tells the agent to add the path to its claim
   (or ask its person to). A contracts edit needs a person to create `.agent-allow/contracts` and tell the lanes that
   use the contract; it no longer waits for lane approval.
4. **Reviews.** "Every owner reviews" and "a reviewer from another lane within 24h" are replaced by: if a PR touches
   another lane's files, ping that owner in the team chat before merging; any teammate may review. `coord.py review`
   lists the lanes a diff touches as "ping these owners".
5. **CODEOWNERS** only suggests reviewers, and branch protection is off for now by team decision.
6. **Agents write their own claims.** After reading the task and the code and running `coord.py board`, the agent
   writes its claim with `coord.py claim` (a person no longer has to). Running it again adds paths. It records
   `claimed_by: agent` or `person`. An agent's claim that overlaps another active claim is refused and names that
   claim. The guard still blocks any edit before a claim exists, another branch's claim, deleting a claim, and
   `coord.py setup`. The person commits and pushes the claim file on its own (`claim: <task>`) right away.

Unchanged: agents never commit, push, merge, rebase, switch branches or open PRs; never touch AWS or PowerShell; never
weaken tests (`coord.py testguard`, the claim `tests:` modes); one shared `python scripts/check.py`; a branch that is
not `main` and a claim before any edit; `docs/contracts.md` needs `.agent-allow/contracts` and tooling needs
`.agent-allow/tooling`, both created by a person.

## Overview

**Bottom line.** This file adds one shared way of working for four people and their agents. Before an agent edits
anything, it reads its task and writes a claim that lists the only files it will change. Claude Code and Codex both
run the same guard before every shell command and edit, so an agent cannot commit, push, touch AWS, edit an unclaimed
file or weaken a test. `python scripts/check.py` is the one gate for people, agents and CI. Progress, decisions and
lane-to-lane handoffs live in `coord/` and `docs/adr/`, and `python scripts/agents/coord.py board` shows everyone
who is working on what.

It builds on the reliability patch (branch `caden/reliability`): it keeps every rule in that `AGENTS.md`, keeps
`docs/contracts.md` as the one place lane ownership is written, and replaces the two hard-coded checks with
`scripts/check.py`, which runs the same lint and tests plus the coordination checks.

Everything runs on macOS, Windows and Linux: the scripts are Python standard library, the shell wrappers are POSIX
`sh` (Git Bash on Windows), and nothing needs `jq`, `mise` or a package install beyond `requirements-dev.txt`.

## How to apply it

- **Fastest:** from a branch made off `caden/reliability`, run `git apply team-seed.patch` (the patch next to this
  file creates Part A as it was before light mode; it has not been regenerated, so use the file blocks below, which
  are current, for `AGENTS.md`, `coord/`, `scripts/agents/`, the PR template and the tests). Then do "After applying"
  below.
- **With an agent:** run prompt 00 in `SETUP_PROMPTS.md`. It creates Part A from this file, runs the checks and
  stops. The guard is not active in that first session, so read its diff before you commit.
- Part B (CI, CODEOWNERS, branch protection) waits for the team's yes. It changes how every teammate's pull requests
  are checked and reviewed.

## What it sets up

| Need | Where | How it works |
|---|---|---|
| Who owns what | `docs/contracts.md` Owners table | `coord.py who <path>` and the guard both read it; longest match wins |
| Who is working on what | `coord/claims/<branch>.md` | the agent runs `coord.py claim` after checking the board (a person may too); the agent may only edit those paths; a person commits the claim file |
| Progress board | `coord.py board [--fetch]` | reads claims on every unmerged local and origin branch, shows who wrote each, flags overlaps, lists open requests and recent hand-backs; paste into Discord |
| Updates and hand-backs | `coord/log/YYYY-MM-DD-<branch>.md` | the agent writes its hand-back here as well as in chat, with "Touched other lanes" |
| Decisions | `docs/adr/YYYY-MM-DD-<lane>-<slug>.md`, `sources/02-final-project/decisions-log.md` | dated ADR names, so lanes never collide on numbers |
| Asking another person for a change (optional) | `coord/requests/<from>-to-<to>--<slug>.md` | `status: open / accepted / done / declined`; not needed for a file you changed yourself under a claim |
| Data and API contracts | `docs/contracts.md` | agents cannot edit it without `.agent-allow/contracts`; a person tells the lanes that use it; `coord.py review` flags any change |
| Code quality gate | `scripts/check.py` | ruff (real errors), every test, bandit, coordination lint, scope; `--base` adds the test guard |
| No weakened tests | guard plus `coord.py testguard` | claim `tests:` mode for agents; CI fails on removed tests or new skips unless a person adds the `tests-modified` label |
| No agent commits or pushes | guard, `.codex/rules/panic.rules`, Claude deny rules, git hooks | four layers; the hooks refuse whenever `PANIC_AGENT` is set |
| No live AWS from agents | guard | AWS CLI, PowerShell, `infra/*.ps1` and `reliability/` scripts blocked; read-only AWS only with `.agent-allow/aws-read` |
| Two agents at once | branches or `git worktree` | one claim per branch; an agent's overlapping claim is refused; the board shows overlaps before they become merge conflicts |
| Review routing | `coord.py review` and the PR template | lists the lanes a diff touches ("ping these owners"); ping them in the team chat before merging; any teammate may review |

## How it maps to the class process

| CS 401R idea | In the repo |
|---|---|
| AISDLC stage (8 stages) | each claim's `stage:` (define, data, prepare, design, develop, evaluate, deploy, monitor, plus docs) |
| Stage gate with explicit pass criteria | `scripts/check.py` must pass, plus the PR checklist |
| Independent gate ownership (not "gate theater") | the author does not approve their own PR: any teammate may review, and the owners `coord.py review` lists are pinged first |
| Team plan: one issue per build step and handoff | claim `issue:` field, plus optional `coord/requests/` for a handoff |
| Team plan: every PR reviewed by a teammate, no direct pushes to main | PR template, pre-commit and pre-push refuse main; branch protection is off for now (Part B) |
| Team plan: short ADRs, decisions log | `coord/templates/adr.md`, dated ADR names, contract changes add a decisions-log line |
| Team plan: no secrets, tear AWS down | gitleaks in CI, guard blocks `.env`, agents never run `infra/*.ps1`; AGENTS.md rule 6 keeps teardown honest |
| PRR evidence | `coord/log/` hand-backs, ADRs, CI runs, the board history |


## Part A: files to create

Create each file below with exactly this content, at this path, relative to the repository root. Keep LF line endings. Then make the empty folders `coord/claims/`, `coord/log/` and `coord/requests/`, each with an empty `.gitkeep`, and make `scripts/hooks/pre-commit`, `scripts/hooks/pre-push`, `scripts/agents/*.sh` and `scripts/agents/*.py` executable.

### A1. `AGENTS.md`

Canonical rules for every agent (Codex reads it; Claude reads it through CLAUDE.md). Replaces the reliability-patch version; every earlier rule is kept.

````markdown
# Working agreement for coding agents (and people)

This repository is PANIC, a four-person class project for CS 401R. Read `README.md`, `docs/contracts.md`,
`docs/testing-guide.md` and `coord/README.md` before changing anything. Claude Code reads this file through
`CLAUDE.md`; Codex reads it directly. Both run the same guard (`scripts/agents/guard.py`) before every shell command
and edit, so a rule below that the guard enforces will be blocked, not just discouraged.

## Before you start

1. A person makes the branch and gives you the task. Run `git rev-parse --abbrev-ref HEAD`; on `main`, stop and say so.
2. Read the task, this file, `docs/contracts.md` and the code you need. Then you know which files the work touches.
3. Run `python scripts/agents/coord.py board`. If another active claim overlaps a file you need, stop and say which
   claim. Otherwise write your own claim with `python scripts/agents/coord.py claim --task "..." --stage <stage>
   --paths "a,b/**"`. Its `stage` is the AISDLC stage; `--tests` sets what you may do to existing tests.
4. Edit only the claimed paths. If you later need another file, run the board check again, then run `coord.py claim`
   again with the new paths (it adds them), and list the addition in your hand-back. If a path is already claimed by
   someone else, stop and say which claim.
5. You cannot commit, so tell your person to commit and push the claim file on its own (`claim: <task>`) now, so the
   board shows it to everyone.

## Rules

1. **Claim what you touch, and say so.** Any file in any lane may go in your claim, with no approval step. The owner
   table in `docs/contracts.md` says whose lane a path is in: for every file you change in another lane, `coord.py
   claim` prints an FYI line, and you list it in the hand-back under "Touched other lanes". A `coord/requests/` file is
   optional, for a change you want another person to make, not for one you made yourself.
2. **Never commit, push, merge, tag, rebase, switch branches or open a pull request.** Read-only git only (status,
   diff, log, show, blame, fetch). Leave changes in the working tree. A person reviews and commits them, with no AI
   attribution lines.
3. **Never touch the live AWS account.** Do not run `infra/*.ps1`, PowerShell, the AWS CLI, `reliability/` scripts,
   boto3 against real credentials, or anything that creates, changes or deletes cloud resources. Tests fake AWS
   with moto. A read-only look happens only when the task says so and a person has created `.agent-allow/aws-read`.
4. **Contracts are fixed.** S3 prefixes, CSV columns, endpoint names, environment variables and metric names in
   `docs/contracts.md` change only when the task says to change that contract. A contract change needs a person to
   create `.agent-allow/contracts`, tell the lanes that use the contract, and add a line to
   `sources/02-final-project/decisions-log.md`.
5. **No secrets in the repo.** No keys, tokens, account passwords or `.env` files; do not read `.env`. CI runs a
   secret scan.
6. **Keep teardown honest.** A new AWS resource goes into both `infra/rebuild.ps1` and `infra/teardown.ps1`.
7. **Never weaken a test to make code pass.** Add tests in new files under `tests/`. Existing test files change only
   as the claim's `tests` mode allows (`new-only`, `add`, `modify`); CI fails on removed tests or new skips.
8. **Do not install or add dependencies** unless the task says so and a person has created `.agent-allow/deps`.
9. **Do not change agent tooling** (`AGENTS.md`, `CLAUDE.md`, `.claude/`, `.codex/`, `scripts/agents/`,
   `scripts/hooks/`, `scripts/check.py`, `.github/`) unless a person has created `.agent-allow/tooling`.
10. **Only these checks.** From the repository root, this must pass before you hand back:

    ```
    python scripts/check.py
    ```

    It runs the lint, every test, the coordination lint and the scope check. While working you may run
    `python scripts/check.py --fast` (no tests) or one test file with `python -m pytest -q tests/<file>.py`.
    Never run live regressions, load tests or anything that waits on AWS.

## Hand-back

Write it twice: as your final message, and as a file at the path `python scripts/agents/coord.py log-path` prints
(copy `coord/templates/log.md`). Include:

- what changed, by file, in a sentence each;
- the check results (`python scripts/check.py` summary line);
- decisions you made and why (a decision that changes how the system works also gets an ADR, below);
- **Claim:** the claim file you wrote (`coord/claims/<branch>.md`), any paths you added to it later, and a reminder
  that your person commits and pushes the claim file on its own (`claim: <task>`);
- **Touched other lanes:** every file you changed outside your own lane, with its owner from `docs/contracts.md`
  ("none" if none);
- anything you could not check, and any optional request you wrote in `coord/requests/`;
- a **hand-test list**: numbered steps a person runs to see the change work, with the expected result of each.

## Decisions and handoffs

- A decision that changes how the system works gets an ADR: a new file `docs/adr/YYYY-MM-DD-<lane>-<slug>.md` from
  `coord/templates/adr.md` (dated names, so two lanes never pick the same number). Status `proposed`; a person
  accepts it.
- Optional: a change you want another person to make (not one you made yourself) goes in
  `coord/requests/<from>-to-<to>--<slug>.md` from `coord/templates/request.md`, with `status: open`. The other lane's
  person sets `accepted`, `done` or `declined`.
- Lane names in file names: `tom`, `rj`, `caden`, `joe`, `team`.

## Style

- Python 3.12, standard library first. Match the surrounding code; keep modules loadable by `tests/conftest.py`'s
  `load()`.
- Scripts in `infra/` are PowerShell 5.1 compatible: no `&&`, pass JSON to the AWS CLI with `file://`.
- Shell scripts and git hooks keep LF line endings (`.gitattributes`), so they run on Windows Git Bash too.
````

### A2. `CLAUDE.md`

Imports AGENTS.md and adds Claude Code notes.

```markdown
@AGENTS.md

## Claude Code notes

- `.claude/settings.json` runs `scripts/agents/guard.sh` before every Bash call and edit, and
  `python scripts/check.py --fast` when you stop. A block from the guard is a rule, not an error to work around:
  read its message, do what it says, or stop and explain in the hand-back.
- Subagents in `.claude/agents/`: `explorer` (find code, read-only), `test-runner` (runs one test file and reports),
  `reviewer` (reviews the working-tree diff against AGENTS.md and `docs/contracts.md`, read-only). Use the reviewer
  before you hand back on anything larger than one file.
- Personal settings go in `.claude/settings.local.json` or `CLAUDE.local.md` (both git-ignored), never here.
```

### A3. `.claude/settings.json`

Claude Code: guard before every Bash call and edit, fast checks on stop, PANIC_AGENT=claude, deny rules.

```json
{
  "$schema": "https://json.schemastore.org/claude-code-settings.json",
  "env": {
    "PANIC_AGENT": "claude",
    "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"
  },
  "permissions": {
    "deny": [
      "Bash(git commit:*)",
      "Bash(git push:*)",
      "Bash(git merge:*)",
      "Bash(git rebase:*)",
      "Bash(git reset:*)",
      "Bash(git tag:*)",
      "Bash(gh pr create:*)",
      "Bash(gh pr merge:*)",
      "Bash(powershell:*)",
      "Bash(pwsh:*)",
      "Read(./.env)",
      "Read(./.env.*)",
      "Read(./**/*.pem)",
      "Edit(./sources/01-course-material/**)",
      "Edit(./sources/03-dataset/**)",
      "Edit(./coord/claims/**)",
      "Edit(./.agent-allow/**)"
    ]
  },
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash",
        "hooks": [
          {
            "type": "command",
            "shell": "bash",
            "command": "sh \"$CLAUDE_PROJECT_DIR/scripts/agents/guard.sh\" claude",
            "timeout": 20
          }
        ]
      },
      {
        "matcher": "Edit|Write|MultiEdit|NotebookEdit",
        "hooks": [
          {
            "type": "command",
            "shell": "bash",
            "command": "sh \"$CLAUDE_PROJECT_DIR/scripts/agents/guard.sh\" claude",
            "timeout": 20
          }
        ]
      }
    ],
    "Stop": [
      {
        "hooks": [
          {
            "type": "command",
            "shell": "bash",
            "command": "sh \"$CLAUDE_PROJECT_DIR/scripts/agents/stop.sh\" claude",
            "timeout": 180
          }
        ]
      }
    ]
  }
}
```

### A4. `.claude/agents/explorer.md`

Read-only search subagent.

```markdown
---
name: explorer
description: Read-only code search for PANIC. Use to find where something is defined or used, or which lane owns a path, without filling the main context.
tools: Read, Grep, Glob
model: haiku
---
You find things in the PANIC repository and report back briefly. Never edit files. Answer with file paths and line
numbers, the owning lane from the Owners table in docs/contracts.md, and a two or three sentence summary.
```

### A5. `.claude/agents/test-runner.md`

Runs one test file and reports.

```markdown
---
name: test-runner
description: Runs one PANIC test file or the fast checks and reports failures concisely. Use instead of reading long test output in the main context.
tools: Bash, Read, Grep
model: haiku
---
You run exactly what you are asked, from the repository root, and report:
- the command, pass or fail, and the counts;
- for each failure: test name, file:line, the assertion in one line, and the most likely cause in one sentence.

Allowed commands: `python -m pytest -q tests/<file>.py`, `python -m pytest -q -k <expr>`, `python scripts/check.py`,
`python scripts/check.py --fast`. Never edit files, never run git writes, AWS or PowerShell. The guard blocks them.
```

### A6. `.claude/agents/reviewer.md`

Read-only reviewer against AGENTS.md, the claim and the contracts.

```markdown
---
name: reviewer
description: Reviews the working-tree changes against AGENTS.md, the branch claim and docs/contracts.md before hand-back. Read-only.
tools: Read, Grep, Glob
model: opus
---
You review uncommitted changes in the PANIC repository. You cannot run commands; ask the caller for `git diff` output
if you need it, and read the files directly.

Check, and report each as pass or a numbered finding with file:line:
1. Every changed file is inside the claim in coord/claims/<branch>.md (paths or cross_lane).
2. No contract in docs/contracts.md (S3 prefixes, CSV columns, endpoints, env vars, metrics) changed without the
   task saying so; if it did, a decisions-log line and a request to the consuming lane exist.
3. No test was weakened: no removed assertions, no new skip or xfail, no loosened tolerance.
4. New AWS resources appear in both infra/rebuild.ps1 and infra/teardown.ps1.
5. No secrets, account ids beyond the one already in docs/contracts.md, or .env files.
6. Correctness bugs in the changed code: wrong column names, off-by-one hours, unhandled empty data, missing marker
   files (a reader must trust a folder only after its marker exists).
7. The hand-back has a hand-test list a person can follow.
Keep it under 300 words. Findings first, most serious first.
```

### A7. `.codex/config.toml`

Codex: workspace-write sandbox, ask before leaving it, PANIC_AGENT=codex.

```toml
# PANIC project settings for Codex. Codex loads this file, .codex/hooks.json and .codex/rules/
# only after you trust the project, and asks you to trust each hook in /hooks.
sandbox_mode = "workspace-write"
approval_policy = "on-request"

[shell_environment_policy]
set = { PANIC_AGENT = "codex", PYTEST_DISABLE_PLUGIN_AUTOLOAD = "1" }
```

### A8. `.codex/hooks.json`

Codex: the same guard and stop gate as Claude.

```json
{
  "description": "PANIC guard and stop gate (same scripts as .claude/settings.json). See coord/README.md.",
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash|apply_patch|Edit|Write",
        "hooks": [
          {
            "type": "command",
            "command": "sh \"$(git rev-parse --show-toplevel)/scripts/agents/guard.sh\" codex",
            "commandWindows": "py -3 \"$(git rev-parse --show-toplevel)/scripts/agents/guard.py\" codex",
            "timeout": 20,
            "statusMessage": "PANIC guard"
          }
        ]
      }
    ],
    "Stop": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "sh \"$(git rev-parse --show-toplevel)/scripts/agents/stop.sh\" codex",
            "commandWindows": "py -3 \"$(git rev-parse --show-toplevel)/scripts/agents/stop_gate.py\" codex",
            "timeout": 180,
            "statusMessage": "PANIC fast checks"
          }
        ]
      }
    ]
  }
}
```

### A9. `.codex/rules/panic.rules`

Codex command rules (Starlark): second line of defense for git, gh, PowerShell and AWS.

```python
# PANIC command rules for Codex (Starlark). Test with: codex execpolicy check --rules .codex/rules/panic.rules git push
prefix_rule(
    pattern = ["git", ["commit", "push", "merge", "rebase", "reset", "tag", "checkout", "switch", "restore", "clean", "cherry-pick", "revert", "stash", "pull", "am"]],
    decision = "forbidden",
    justification = "Agents never change git history. Leave changes in the working tree; a person commits.",
    match = [["git", "push"], ["git", "commit", "-m", "x"]],
    not_match = [["git", "status"], ["git", "diff"]],
)
prefix_rule(
    pattern = ["gh", "pr", ["create", "merge", "close", "edit", "review", "comment", "ready"]],
    decision = "forbidden",
    justification = "People open, review and merge pull requests.",
)
prefix_rule(
    pattern = [["powershell", "pwsh", "powershell.exe", "pwsh.exe"]],
    decision = "forbidden",
    justification = "infra/*.ps1 changes the live AWS account. People run it.",
)
prefix_rule(
    pattern = ["aws"],
    decision = "prompt",
    justification = "Agents do not call AWS unless the task says so; the guard also needs .agent-allow/aws-read.",
)
```

### A10. `scripts/agents/coord.py`

Claims, board, lane lookup, scope, review routing, test guard, lint, hook setup.

```python
#!/usr/bin/env python3
"""PANIC team coordination: who owns what, who is working on what, and what changed.

Standard library only, so it runs the same on macOS, Windows and Linux, in a venv or not.
Run from anywhere inside the repo:

    python scripts/agents/coord.py board [--fetch]     every active claim, overlaps, open requests, recent logs
    python scripts/agents/coord.py claim --task "..." --paths "a,b/**" --stage develop [--agent claude]
                                                        write this branch's claim; run again to add paths
    python scripts/agents/coord.py who <path> [...]     owning lane and any claims on a path
    python scripts/agents/coord.py scope [--staged]     changed files this branch's claim does not cover
    python scripts/agents/coord.py review [--base origin/main]   lanes a diff touches: ping these owners
    python scripts/agents/coord.py testguard [--base origin/main] fail on removed tests or added skips
    python scripts/agents/coord.py log-path             where this branch's hand-back log goes
    python scripts/agents/coord.py lint                 format of coord files, AGENTS.md size and paths
    python scripts/agents/coord.py setup                point git at scripts/hooks (once per clone)

`setup` is for people: the agent guard blocks agents from running it. An agent writes its own claim with `claim`
once it knows what the work needs; the claim records `claimed_by: agent` or `claimed_by: person`.
Lane ownership is read from the Owners table in docs/contracts.md, the one place it is written.
"""
from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import os
import re
import subprocess
import sys
from pathlib import Path

CLAIMS = "coord/claims"
LOGS = "coord/log"
REQUESTS = "coord/requests"
ADRS = "docs/adr"
CONTRACTS = "docs/contracts.md"
STAGES = ("define", "data", "prepare", "design", "develop", "evaluate", "deploy", "monitor", "docs")
AGENTS = ("claude", "codex", "human")
CLAIM_KEYS = ("owner", "agent", "claimed_by", "branch", "stage", "issue", "started", "expires", "tests")
TEST_MODES = ("new-only", "add", "modify")
DEFAULT_DAYS = 2
AGENTS_MD_MAX_LINES = 200


# ---------------------------------------------------------------- git and paths

def repo_root(start: str | os.PathLike | None = None) -> Path:
    """Repo root for `start` (default: the current directory)."""
    out = _git(["rev-parse", "--show-toplevel"], cwd=start or os.getcwd(), check=False)
    if out is None or not out.strip():
        here = Path(__file__).resolve().parents[2]
        return here
    return Path(out.strip())


def _git(args: list[str], cwd: str | os.PathLike, check: bool = True) -> str | None:
    try:
        res = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if res.returncode != 0:
        if check:
            raise RuntimeError(f"git {' '.join(args)} failed: {res.stderr.strip()}")
        return None
    return res.stdout


def current_branch(root: Path) -> str:
    out = _git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=root, check=False)
    return (out or "").strip() or "HEAD"


def slug(branch: str) -> str:
    """caden/drills -> caden--drills (claim and log file names)."""
    return re.sub(r"[^A-Za-z0-9._-]+", "-", branch.replace("/", "--")).strip("-")


def rel(path: str, root: Path) -> str:
    """Repo-relative POSIX path, without resolving symlinks (the guard does that)."""
    p = Path(path)
    if not p.is_absolute():
        p = Path(os.getcwd()) / p
    try:
        r = os.path.relpath(os.path.normpath(str(p)), str(root))
    except ValueError:  # another drive on Windows
        return str(p).replace("\\", "/")
    return r.replace("\\", "/")


def matches(path: str, pattern: str) -> bool:
    """Path matches a claim or owner pattern: exact, a directory prefix (`dir/`), or a glob (`dir/**`, `*.ps1`)."""
    path = path.replace("\\", "/")
    if path.startswith("./"):
        path = path[2:]
    pattern = pattern.strip().replace("\\", "/")
    if pattern.startswith("./"):
        pattern = pattern[2:]
    if not pattern:
        return False
    if pattern.endswith("/**"):
        base = pattern[:-3]
        return path == base or path.startswith(base + "/")
    if pattern.endswith("/"):
        return path.startswith(pattern) or path == pattern[:-1]
    if any(ch in pattern for ch in "*?["):
        return fnmatch.fnmatchcase(path, pattern)
    return path == pattern


def specificity(pattern: str) -> int:
    return len(pattern.replace("**", "").replace("*", ""))


# ---------------------------------------------------------------- lanes (docs/contracts.md Owners table)

def lanes(root: Path) -> list[dict]:
    """[{lane, owner, key, patterns}] from the Owners table in docs/contracts.md."""
    f = root / CONTRACTS
    if not f.exists():
        return []
    rows, in_table = [], False
    for line in f.read_text(encoding="utf-8").splitlines():
        if line.strip().lower().startswith("## owners"):
            in_table = True
            continue
        if in_table and line.startswith("## "):
            break
        if not in_table or not line.startswith("|") or set(line.replace("|", "").strip()) <= set("-: "):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 3 or cells[0].lower() == "lane":
            continue
        patterns = [p for p in re.findall(r"`([^`]+)`", cells[2]) if "/" in p or "." in p or "*" in p]
        owner = cells[1]
        rows.append({"lane": cells[0], "owner": owner, "key": owner.split()[0].lower(), "patterns": patterns})
    return rows


def owner_of(path: str, table: list[dict]) -> dict | None:
    """The lane whose most specific pattern matches the path; None means nobody owns it."""
    best, best_len = None, -1
    for row in table:
        for pat in row["patterns"]:
            if matches(path, pat) and specificity(pat) > best_len:
                best, best_len = row, specificity(pat)
    return best


# ---------------------------------------------------------------- claims

def parse_claim(text: str, name: str = "") -> dict:
    claim: dict = {"name": name, "title": "", "paths": [], "cross_lane": [], "problems": []}
    section = None
    for raw in text.splitlines():
        line = raw.rstrip()
        if line.startswith("# "):
            claim["title"] = re.sub(r"^#\s*Claim:\s*", "", line).strip()
            continue
        m = re.match(r"^([a-z_]+):\s*(.*)$", line)
        if m and m.group(1) in (*CLAIM_KEYS, "paths", "cross_lane"):
            key, value = m.group(1), m.group(2).strip()
            if key in ("paths", "cross_lane"):
                section = key
                if value and value != "(none)":
                    claim[key].append(value)
            else:
                section = None
                claim[key] = value
            continue
        m = re.match(r"^\s*-\s+(.+)$", line)
        if m and section:
            item = m.group(1).strip().strip("`")
            if item and item != "(none)":
                claim[section].append(item)
    for key in ("owner", "agent", "branch", "stage", "started", "expires"):
        if not claim.get(key):
            claim["problems"].append(f"missing `{key}:`")
    if claim.get("agent") and claim["agent"] not in AGENTS:
        claim["problems"].append(f"agent must be one of {', '.join(AGENTS)}")
    if claim.get("stage") and claim["stage"] not in STAGES:
        claim["problems"].append(f"stage must be one of {', '.join(STAGES)}")
    if claim.get("tests", "new-only") not in TEST_MODES:
        claim["problems"].append(f"tests must be one of {', '.join(TEST_MODES)}")
    if not claim["paths"]:
        claim["problems"].append("no paths listed")
    for key in ("started", "expires"):
        if claim.get(key):
            try:
                dt.date.fromisoformat(claim[key])
            except ValueError:
                claim["problems"].append(f"`{key}:` is not a YYYY-MM-DD date")
    return claim


def claim_file(root: Path, branch: str | None = None) -> Path:
    return root / CLAIMS / f"{slug(branch or current_branch(root))}.md"


def own_claim(root: Path) -> dict | None:
    f = claim_file(root)
    if not f.exists():
        return None
    return parse_claim(f.read_text(encoding="utf-8"), f.name)


def expired(claim: dict, today: dt.date | None = None) -> bool:
    try:
        return dt.date.fromisoformat(claim.get("expires", "")) < (today or dt.date.today())
    except ValueError:
        return False


def _refs(root: Path) -> list[str]:
    out = _git(["for-each-ref", "--format=%(refname:short)", "refs/heads", "refs/remotes/origin"], cwd=root, check=False)
    return [r for r in (out or "").split() if r not in ("origin", "origin/HEAD")]


def _merged(root: Path, ref: str, base: str) -> bool:
    res = subprocess.run(["git", "merge-base", "--is-ancestor", ref, base], cwd=str(root), capture_output=True)
    return res.returncode == 0


def all_claims(root: Path) -> list[dict]:
    """Claims on this working tree plus every local and origin branch not yet merged into main.

    A claim on main itself is stale (its work merged) and is reported by `lint`, not counted here.
    """
    seen: dict[str, dict] = {}
    base = "origin/main" if _git(["rev-parse", "--verify", "-q", "origin/main"], cwd=root, check=False) else "main"
    for ref in _refs(root):
        if ref in ("main", "origin/main") or _merged(root, ref, base):
            continue
        listing = _git(["ls-tree", "--name-only", f"{ref}:{CLAIMS}"], cwd=root, check=False) or ""
        for name in listing.split():
            if not name.endswith(".md"):
                continue
            text = _git(["show", f"{ref}:{CLAIMS}/{name}"], cwd=root, check=False) or ""
            claim = parse_claim(text, name)
            claim["seen_on"] = ref
            # a claim belongs to the branch it names; prefer the copy on that branch
            if name not in seen or ref.endswith(claim.get("branch", "\0")):
                seen[name] = claim
    own = claim_file(root)
    if own.exists():  # this branch's claim as it is now, committed or not
        claim = parse_claim(own.read_text(encoding="utf-8"), own.name)
        claim["seen_on"] = "working tree"
        seen[own.name] = claim
    return [c for _, c in sorted(seen.items())]


def overlaps(a: dict, b: dict) -> list[str]:
    out = []
    for pa in a["paths"] + a["cross_lane"]:
        for pb in b["paths"] + b["cross_lane"]:
            if matches(pa, pb) or matches(pb, pa) or _glob_overlap(pa, pb):
                out.append(pa if specificity(pa) >= specificity(pb) else pb)
    return sorted(set(out))


def _glob_overlap(a: str, b: str) -> bool:
    """Two patterns could name the same file (cheap test: one's fixed prefix starts the other's)."""
    fa = re.split(r"[*?\[]", a)[0]
    fb = re.split(r"[*?\[]", b)[0]
    if not (any(c in a for c in "*?[") or any(c in b for c in "*?[")):
        return False
    return fa.startswith(fb) or fb.startswith(fa)


def covered(path: str, claim: dict | None, root: Path) -> bool:
    """A changed file is in scope: claimed, this branch's own log, or a new request or ADR file."""
    if claim and any(matches(path, p) for p in claim["paths"] + claim["cross_lane"]):
        return True
    if claim and matches(path, f"{CLAIMS}/{claim['name']}"):
        return True
    own = slug(current_branch(root))
    if fnmatch.fnmatchcase(path, f"{LOGS}/*{own}*.md"):
        return True
    for d in (REQUESTS, ADRS):
        if fnmatch.fnmatchcase(path, f"{d}/*.md") and not tracked(root, path):
            return True
    return False


def tracked(root: Path, path: str) -> bool:
    res = subprocess.run(["git", "ls-files", "--error-unmatch", path], cwd=str(root), capture_output=True)
    return res.returncode == 0


def changed_files(root: Path, staged: bool = False, base: str | None = None) -> list[str]:
    if staged:
        out = _git(["diff", "--cached", "--name-only", "--diff-filter=ACMRD"], cwd=root, check=False) or ""
        return sorted(set(out.split()))
    files = set()
    out = _git(["status", "--porcelain", "--untracked-files=all"], cwd=root, check=False) or ""
    for line in out.splitlines():
        name = line[3:]
        if " -> " in name:
            name = name.split(" -> ", 1)[1]
        files.add(name.strip().strip('"'))
    if base:
        mb = (_git(["merge-base", base, "HEAD"], cwd=root, check=False) or "").strip()
        if mb:
            files.update((_git(["diff", "--name-only", mb, "HEAD"], cwd=root, check=False) or "").split())
    return sorted(f for f in files if f)


# ---------------------------------------------------------------- commands

def cmd_claim(args, root: Path) -> int:
    """Write this branch's claim. Any path in any lane may be claimed; other lanes only get an FYI line.

    Run again on the same branch to add paths: they are merged into the existing claim. An agent (PANIC_AGENT
    set) is refused, and nothing is written, when another active claim covers one of the paths.
    """
    branch = current_branch(root)
    if branch in ("main", "master", "HEAD"):
        print("Make a branch or worktree first (git switch -c <you>/<task>); claims never live on main.")
        return 1
    by_agent = bool(os.environ.get("PANIC_AGENT"))
    paths = [p.strip() for p in args.paths.split(",") if p.strip()]
    table = lanes(root)
    me = args.owner or branch.split("/")[0].lower()
    f = claim_file(root, branch)
    existing = parse_claim(f.read_text(encoding="utf-8"), f.name) if f.exists() else None
    keep = existing is not None and not expired(existing) and existing.get("branch") == branch
    merged = (existing["paths"] if keep else []) + [p for p in paths if not keep or p not in existing["paths"]]
    today = dt.date.today()
    started = existing.get("started") if keep and existing.get("started") else today.isoformat()
    text = "\n".join([
        f"# Claim: {args.task}",
        "",
        f"owner: {me}",
        f"agent: {args.agent}",
        f"claimed_by: {'agent' if by_agent else 'person'}",
        f"branch: {branch}",
        f"stage: {args.stage}",
        f"issue: {args.issue or '(none)'}",
        f"started: {started}",
        f"expires: {(today + dt.timedelta(days=args.days)).isoformat()}",
        f"tests: {args.tests}",
        "paths:",
        *[f"- {p}" for p in merged],
        "",
    ])
    mine = parse_claim(text, f.name)
    problems = 0
    for other in all_claims(root):
        if other["name"] == f.name or expired(other):
            continue
        hit = overlaps(mine, other)
        if hit:
            problems += 1
            print(f"OVERLAP with {other.get('owner')} on {other.get('branch')} ({other.get('title')}, "
                  f"claim {other['name']}): {', '.join(hit)}")
    if problems and by_agent:
        print("Not written: another active claim covers those paths. Stop and tell your person which claim it is.")
        return 1
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")
    print(f"Wrote {rel(str(f), root)}")
    for p in paths:
        row = owner_of(p.rstrip("*").rstrip("/") or p, table)
        if row and row["key"] not in (me, "team"):
            print(f"FYI: {p} is {row['owner']}'s ({row['lane']}). Say so in the hand-back and the PR.")
    print("Next: a person commits and pushes this claim file on its own (`claim: <task>`) so the board shows it.")
    return 1 if problems else 0


def cmd_board(args, root: Path) -> int:
    if args.fetch:
        _git(["fetch", "--quiet", "--prune", "origin"], cwd=root, check=False)
    claims = all_claims(root)
    today = dt.date.today()
    print(f"## PANIC board, {today.isoformat()}\n")
    print("### Active claims\n")
    if not claims:
        print("None.\n")
    else:
        print("| Owner | Agent | Claimed by | Branch | Stage | Task | Paths | Expires |")
        print("|---|---|---|---|---|---|---|---|")
        for c in claims:
            flag = " (EXPIRED)" if expired(c, today) else ""
            print(f"| {c.get('owner','?')} | {c.get('agent','?')} | {c.get('claimed_by','?')} | {c.get('branch','?')} | {c.get('stage','?')} | "
                  f"{c.get('title','')} | {', '.join(c['paths'] + c['cross_lane'])} | {c.get('expires','?')}{flag} |")
        print()
    clashes = []
    for i, a in enumerate(claims):
        for b in claims[i + 1:]:
            hit = overlaps(a, b)
            if hit:
                clashes.append(f"- {a.get('branch')} and {b.get('branch')}: {', '.join(hit)}")
    print("### Overlaps\n")
    print("\n".join(clashes) if clashes else "None.")
    print("\n### Open requests between lanes\n")
    reqs = []
    for f in sorted((root / REQUESTS).glob("*.md")) if (root / REQUESTS).is_dir() else []:
        text = f.read_text(encoding="utf-8")
        status = (re.search(r"^status:\s*(\S+)", text, re.M) or [None, "open"])[1]
        due = (re.search(r"^due:\s*(.+)$", text, re.M) or [None, "?"])[1]
        if status in ("open", "accepted"):
            title = (re.search(r"^#\s*(.+)$", text, re.M) or [None, f.stem])[1]
            reqs.append(f"- {f.stem}: {title} (status {status}, due {due})")
    print("\n".join(reqs) if reqs else "None.")
    print("\n### Latest hand-backs\n")
    logs = sorted((root / LOGS).glob("*.md"), reverse=True)[:8] if (root / LOGS).is_dir() else []
    for f in logs:
        first = next((ln[2:] for ln in f.read_text(encoding="utf-8").splitlines() if ln.startswith("# ")), f.stem)
        print(f"- {f.stem}: {first}")
    if not logs:
        print("None.")
    return 0


def cmd_who(args, root: Path) -> int:
    table, claims = lanes(root), all_claims(root)
    for p in args.paths:
        r = rel(p, root) if os.path.exists(p) else p
        row = owner_of(r, table)
        owner = f"{row['owner']} ({row['lane']})" if row else "nobody (shared: claim it first)"
        holders = [f"{c.get('owner')} on {c.get('branch')}" for c in claims
                   if any(matches(r, x) for x in c["paths"] + c["cross_lane"])]
        print(f"{r}: owned by {owner}; claimed by {', '.join(holders) or 'nobody'}")
    return 0


def cmd_scope(args, root: Path) -> int:
    claim = own_claim(root)
    files = changed_files(root, staged=args.staged)
    outside = [f for f in files if not covered(f, claim, root)]
    if not claim:
        print(f"No claim for branch {current_branch(root)}: write one with `coord.py claim` (people only).")
        return 1 if files else 0
    if outside:
        print("Changed but not in this branch's claim:")
        for f in outside:
            print(f"  {f}")
        print("Either undo them, or add them to the claim (`coord.py board`, then `coord.py claim ...` again) and"
              " list them in the hand-back.")
        return 1
    print(f"scope ok: {len(files)} changed file(s), all inside the claim for {claim.get('branch')}")
    return 0


def cmd_review(args, root: Path) -> int:
    table = lanes(root)
    files = changed_files(root, base=args.base)
    touched: dict[str, list[str]] = {}
    for f in files:
        row = owner_of(f, table)
        touched.setdefault(f"{row['owner']} ({row['lane']})" if row else "shared / unowned", []).append(f)
    for who, fs in sorted(touched.items()):
        print(f"{who}: {len(fs)} file(s): {', '.join(fs[:8])}{' ...' if len(fs) > 8 else ''}")
    if CONTRACTS in files:
        print(f"{CONTRACTS} changed: tell the lanes that use the contract, and add a line to"
              " sources/02-final-project/decisions-log.md.")
    owners = [k for k in touched if not k.startswith("shared")]
    if owners:
        print(f"Ping these owners in the team chat before merging: {', '.join(sorted(owners))}."
              " Any teammate may review.")
    return 0


TEST_FILE = re.compile(r"(^|/)tests/|(^|/)test_[^/]*\.py$|_test\.py$")
SKIP = re.compile(r"^\+.*(pytest\.mark\.(skip|xfail)|pytest\.skip\(|pytest\.importorskip\(|@unittest\.skip)")
REMOVED_TEST = re.compile(r"^-\s*(async\s+)?def\s+test_\w*")


def cmd_testguard(args, root: Path) -> int:
    if os.environ.get("PANIC_TESTS_CHANGED_OK") == "1":
        print("testguard: skipped (tests-modified label or PANIC_TESTS_CHANGED_OK=1)")
        return 0
    mb = (_git(["merge-base", args.base, "HEAD"], cwd=root, check=False) or "").strip()
    if not mb:
        print(f"testguard: cannot find a merge base with {args.base}; fetch it first")
        return 1
    diff = _git(["diff", "-U0", mb, "--", "tests"], cwd=root, check=False) or ""
    added_defs = set(re.findall(r"^\+\s*(?:async\s+)?def\s+(test_\w*)", diff, re.M))
    bad, current = [], ""
    for line in diff.splitlines():
        if line.startswith("+++ ") or line.startswith("--- "):
            current = line[6:] if line.startswith("+++ b/") else current
            continue
        if SKIP.search(line):
            bad.append(f"{current}: adds a skip or xfail: {line[1:].strip()}")
        m = REMOVED_TEST.search(line)
        if m:
            name = m.group(0).split("def", 1)[1].strip()
            if name not in added_defs:
                bad.append(f"{current}: removes {name}")
    if bad:
        print("testguard: this branch weakens tests:")
        print("\n".join(f"  {b}" for b in bad))
        print("If that is intended, a person adds the `tests-modified` label to the pull request.")
        return 1
    print("testguard: no removed tests and no new skips")
    return 0


def cmd_log_path(args, root: Path) -> int:
    print(f"{LOGS}/{dt.date.today().isoformat()}-{slug(current_branch(root))}.md")
    return 0


def cmd_lint(args, root: Path) -> int:
    problems: list[str] = []
    warnings: list[str] = []
    d = root / CLAIMS
    on_main = set()
    for base in ("origin/main", "main"):
        if _git(["rev-parse", "--verify", "-q", base], cwd=root, check=False):
            on_main = set((_git(["ls-tree", "--name-only", f"{base}:{CLAIMS}"], cwd=root, check=False) or "").split())
            break
    for f in sorted(d.glob("*.md")) if d.is_dir() else []:
        c = parse_claim(f.read_text(encoding="utf-8"), f.name)
        problems += [f"{CLAIMS}/{f.name}: {p}" for p in c["problems"]]
        if c.get("branch") and f.name != f"{slug(c['branch'])}.md":
            problems.append(f"{CLAIMS}/{f.name}: file name should be {slug(c['branch'])}.md")
        if f.name in on_main:
            warnings.append(f"{CLAIMS}/{f.name} is on main: its work merged, so a person deletes it")
    for f in sorted((root / LOGS).glob("*.md")) if (root / LOGS).is_dir() else []:
        if not re.match(r"^\d{4}-\d{2}-\d{2}-.+\.md$", f.name):
            problems.append(f"{LOGS}/{f.name}: name must start with YYYY-MM-DD-")
        text = f.read_text(encoding="utf-8")
        for need in ("## Changed", "## Checks", "## Hand-test"):
            if need not in text:
                problems.append(f"{LOGS}/{f.name}: missing section '{need}'")
    for f in sorted((root / REQUESTS).glob("*.md")) if (root / REQUESTS).is_dir() else []:
        text = f.read_text(encoding="utf-8")
        if not re.search(r"^status:\s*(open|accepted|done|declined)\s*$", text, re.M):
            problems.append(f"{REQUESTS}/{f.name}: needs `status: open|accepted|done|declined`")
        if not re.match(r"^[a-z]+-to-[a-z]+--.+\.md$", f.name):
            problems.append(f"{REQUESTS}/{f.name}: name must be <from>-to-<to>--<slug>.md")
    for f in sorted((root / ADRS).glob("*.md")) if (root / ADRS).is_dir() else []:
        if f.name.lower() == "template.md":
            continue
        if not re.search(r"^-?\s*Status:\s*\S+", f.read_text(encoding="utf-8"), re.M | re.I):
            problems.append(f"{ADRS}/{f.name}: needs a Status line")
    agents = root / "AGENTS.md"
    if agents.exists():
        lines = agents.read_text(encoding="utf-8").splitlines()
        if len(lines) > AGENTS_MD_MAX_LINES:
            problems.append(f"AGENTS.md has {len(lines)} lines (max {AGENTS_MD_MAX_LINES})")
        for p in sorted(set(re.findall(r"`([A-Za-z0-9_.-]+/[A-Za-z0-9_./-]*)`", "\n".join(lines)))):
            if any(ch in p for ch in "*<") or p.startswith(("http", ".agent-allow/")):
                continue
            if not (root / p.split(" ")[0]).exists():
                problems.append(f"AGENTS.md names a missing path: {p}")
    table = lanes(root)
    if not table:
        problems.append(f"{CONTRACTS}: no Owners table found")
    for row in table:
        for pat in row["patterns"]:
            if not any(ch in pat for ch in "*?[") and not (root / pat.rstrip("/")).exists():
                problems.append(f"{CONTRACTS} Owners: {row['owner']} owns `{pat}`, which does not exist")
    for w in warnings:
        print(f"coord lint warning: {w}")
    if problems:
        print("coord lint:")
        print("\n".join(f"  {p}" for p in problems))
        return 1
    print("coord lint: ok")
    return 0


def cmd_setup(args, root: Path) -> int:
    _git(["config", "core.hooksPath", "scripts/hooks"], cwd=root)
    for name in ("pre-commit", "pre-push"):
        f = root / "scripts" / "hooks" / name
        if f.exists():
            f.chmod(f.stat().st_mode | 0o111)
    print("git hooks on (core.hooksPath=scripts/hooks). Run this once in every clone and worktree's main clone.")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="coord.py", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("claim", help="(people) claim paths for this branch")
    c.add_argument("--task", required=True)
    c.add_argument("--paths", required=True, help="comma-separated paths or globs, e.g. 'infra/12-drills.ps1,docs/evidence/**'")
    c.add_argument("--stage", required=True, choices=STAGES)
    c.add_argument("--agent", default="claude", choices=AGENTS)
    c.add_argument("--owner", help="lane key (default: first part of the branch name)")
    c.add_argument("--issue", help="GitHub issue number")
    c.add_argument("--days", type=int, default=DEFAULT_DAYS)
    c.add_argument("--tests", default="new-only", choices=TEST_MODES,
                   help="new-only: new test files only; add: append to listed test files; modify: a person allows changes")
    b = sub.add_parser("board")
    b.add_argument("--fetch", action="store_true", help="git fetch origin first (read-only for your files)")
    w = sub.add_parser("who")
    w.add_argument("paths", nargs="+")
    s = sub.add_parser("scope")
    s.add_argument("--staged", action="store_true")
    r = sub.add_parser("review")
    r.add_argument("--base", default="origin/main")
    t = sub.add_parser("testguard")
    t.add_argument("--base", default="origin/main")
    sub.add_parser("log-path")
    sub.add_parser("lint")
    sub.add_parser("setup")
    args = p.parse_args(argv)
    root = repo_root()
    return {
        "claim": cmd_claim, "board": cmd_board, "who": cmd_who, "scope": cmd_scope, "review": cmd_review,
        "testguard": cmd_testguard, "log-path": cmd_log_path, "lint": cmd_lint, "setup": cmd_setup,
    }[args.cmd](args, root)


if __name__ == "__main__":
    sys.exit(main())
```

### A11. `scripts/agents/guard.py`

The PreToolUse guard both agents run.

```python
#!/usr/bin/env python3
"""PANIC agent guard: one PreToolUse hook for Claude Code and Codex.

Reads the hook's JSON on stdin. Exit 0 lets the tool call run; exit 2 blocks it and the
message on stderr goes back to the agent so it can change course.

    sh scripts/agents/guard.sh claude      (Claude Code: Bash, Edit, Write, MultiEdit, NotebookEdit)
    sh scripts/agents/guard.sh codex       (Codex: Bash / shell and apply_patch)

What it enforces, in one place for both agents (details in coord/README.md):
- shell: no git writes, no hook bypass, no GitHub writes, no live AWS, no infra/*.ps1, no `coord.py setup`,
  no commands built from variables, no writes to protected files, no reading .env;
- edits: only inside this branch's claim (coord/claims/), never on main, protected tooling and contracts need a
  person's opt-in file in .agent-allow/, and tracked tests follow the claim's `tests:` mode;
- claims: an agent writes its own branch's claim (`coord.py claim`, or a direct edit of that one file) after
  `coord.py board` shows no overlap. It never edits another branch's claim and never deletes one.

Fails closed: if the guard itself errors, the tool call is blocked.
Standard library only.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import coord  # noqa: E402

BASH_TOOLS = {"bash", "shell", "local_shell", "exec_command", "container.exec", "unified_exec"}
EDIT_TOOLS = {"edit", "write", "multiedit", "notebookedit"}
PATCH_TOOLS = {"apply_patch"}

# Paths agents never change, even with an opt-in file.
NEVER = [
    ".git/**", ".env", ".env.*", "*.pem", "*.key", "**/.env", "**/.env.*",
    "sources/01-course-material/**", "sources/03-dataset/**",
    "coord/claims/**", ".agent-allow/**", ".claude/settings.local.json",
]
NEVER_EXCEPT = [".env.example", "**/.env.example"]
# Agent tooling and team-wide config: a person creates .agent-allow/tooling to let an agent change these.
TOOLING = [
    "AGENTS.md", "CLAUDE.md", ".claude/**", ".codex/**", "scripts/agents/**", "scripts/hooks/**",
    "scripts/check.py", ".github/**", ".gitattributes", ".gitignore", "coord/README.md", "coord/templates/**",
]
CONTRACT_FILES = ["docs/contracts.md"]  # .agent-allow/contracts
DEPS = ["requirements*.txt", "**/requirements*.txt", "pyproject.toml"]  # .agent-allow/deps
# Files any agent may create (logs, lane requests, ADRs). Existing request files may also be edited.
FREE_NEW = ["coord/log/*.md", "coord/requests/*.md", "docs/adr/*.md"]
FREE_EDIT = ["coord/requests/*.md"]

SAFE_GIT = {
    "status", "diff", "log", "show", "blame", "grep", "ls-files", "ls-tree", "rev-parse", "cat-file",
    "for-each-ref", "merge-base", "fetch", "describe", "shortlog", "show-ref", "name-rev", "rev-list",
    "whatchanged", "count-objects", "check-ignore", "var", "help", "version", "--version",
}
GIT_WRITES = ("commit", "push", "merge", "rebase", "reset", "tag", "checkout", "switch", "restore", "clean", "am",
              "cherry-pick", "revert", "stash", "filter-branch", "filter-repo", "update-ref", "branch", "add", "rm",
              "mv", "apply", "pull", "worktree", "remote", "config", "notes", "gc", "prune", "replace", "submodule")
GH_READ = {("pr", "view"), ("pr", "list"), ("pr", "diff"), ("pr", "checks"), ("pr", "status"), ("issue", "view"),
           ("issue", "list"), ("issue", "status"), ("run", "view"), ("run", "list"), ("repo", "view"),
           ("search", "issues"), ("search", "prs"), ("search", "code")}
BRANCH_LIST = {"-a", "-r", "-v", "-vv", "-l", "--list", "--all", "--remotes", "--show-current", "--merged",
               "--no-merged", "--contains", "--no-contains", "--sort", "--format", "--points-at"}
BRANCH_WRITE = {"-d", "-D", "-m", "-M", "-c", "-C", "-f", "-u", "--delete", "--move", "--copy", "--force",
                "--set-upstream-to", "--unset-upstream", "--edit-description", "--track"}
AWS_READ_VERBS = re.compile(r"^(describe|get|list|head)-|^(ls|wait)$")
WRAPPERS = {"sudo", "env", "command", "builtin", "time", "nohup", "nice", "timeout", "stdbuf", "xargs", "exec",
            "doas", "caffeinate", "watch"}
SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "fish", "busybox"}
INTERPRETERS = {"python", "python3", "py", "node", "perl", "ruby", "deno", "bun"}
WRITERS = {"tee", "cp", "mv", "rm", "rmdir", "touch", "ln", "chmod", "chown", "truncate", "install", "rsync",
           "mkdir", "unlink", "shred", "patch"}
READERS = {"cat", "less", "more", "head", "tail", "bat", "nl", "od", "xxd", "strings", "grep", "rg", "awk", "sed",
           "cut", "sort", "source", ".", "type", "get-content", "gc"}
INLINE_GIT = re.compile(
    r"""(\bgit\s+(-[^\s]+\s+)*(commit|push|merge|rebase|reset|tag|checkout|switch|restore|clean|cherry-pick|revert|"""
    r"""filter-branch|update-ref|am|pull|stash|config\s+--global)\b)|"""
    r"""(['"]git['"]\s*,\s*(['"]-[^'"]*['"]\s*,\s*)*['"](commit|push|merge|rebase|reset|tag|checkout|switch|restore|"""
    r"""clean|cherry-pick|revert|update-ref|am|pull|stash)['"])""")
INLINE_AWS = re.compile(r"""(\baws\s+\w)|(['"]aws['"]\s*,)|\bboto3\.(client|resource|Session)\(""")


class Blocked(Exception):
    pass


# ---------------------------------------------------------------- helpers

def root_dir(cwd: str | None) -> Path:
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env and Path(env).is_dir():
        return Path(env).resolve()
    return coord.repo_root(cwd or os.getcwd()).resolve()


def allowed(root: Path, name: str) -> bool:
    return (root / ".agent-allow" / name).exists()


def any_match(path: str, patterns: list[str]) -> bool:
    for pat in patterns:
        if coord.matches(path, pat):
            return True
        if pat.startswith("**/") and coord.matches(path.rsplit("/", 1)[-1], pat[3:]):
            return True
        if "/" not in pat and any(ch in pat for ch in "*?[") and coord.matches(path.rsplit("/", 1)[-1], pat):
            return True
    return False


def repo_path(raw: str, cwd: str, root: Path) -> str | None:
    """Repo-relative POSIX path for a file an agent wants to touch; None when outside the repo."""
    p = Path(os.path.expanduser(raw))
    if not p.is_absolute():
        p = Path(cwd) / p
    real = Path(os.path.realpath(str(p)))
    try:
        return real.relative_to(root).as_posix()
    except ValueError:
        pass
    try:  # also accept the unresolved path (repo reached through a symlink)
        return Path(os.path.normpath(str(p))).relative_to(root).as_posix()
    except ValueError:
        return None


def outside_ok(raw: str, cwd: str) -> bool:
    p = Path(os.path.realpath(str(Path(cwd) / os.path.expanduser(raw))))
    tmp = Path(os.path.realpath(tempfile.gettempdir()))
    return p == tmp or tmp in p.parents or str(p).startswith(("/tmp/", "/private/tmp/", "/var/folders/"))


# ---------------------------------------------------------------- edit policy

def check_claim_edit(root: Path, p: str, kind: str, change: dict | None) -> None:
    """An agent may write only its own branch's claim, and only when no other active claim overlaps it."""
    branch = coord.current_branch(root)
    if branch in ("main", "master", "HEAD"):
        raise Blocked(f"You are on {branch}. Claims never live on main; a person makes a branch first.")
    own = f"{coord.CLAIMS}/{coord.slug(branch)}.md"
    if p != own:
        raise Blocked(f"{p} is not this branch's claim. Agents write only their own claim ({own}) and never edit"
                      " another branch's claim.")
    if kind == "delete":
        raise Blocked("Agents never delete a claim. A person removes it in the last commit before merging.")
    f = root / p
    old = f.read_text(encoding="utf-8") if f.exists() else ""
    if old and coord.parse_claim(old).get("branch") != branch:
        raise Blocked(f"{p} names another branch in its `branch:` line. Agents do not edit it.")
    change = change or {}
    if "old" in change and "new" in change:
        if change["old"] not in old:
            return  # the edit tool will fail on its own
        text = old.replace(change["old"], change["new"], 1)
    elif "new" in change:
        text = change["new"]
    else:
        raise Blocked(f"Write the claim with `python scripts/agents/coord.py claim ...` (it checks the board for"
                      f" overlaps), not with {kind} on {p}.")
    claim = coord.parse_claim(text, f.name)
    if claim.get("branch") != branch:
        raise Blocked(f"The claim must say `branch: {branch}`. Prefer `python scripts/agents/coord.py claim ...`.")
    if claim["problems"]:
        raise Blocked(f"The claim is not valid ({'; '.join(claim['problems'])}). Prefer"
                      " `python scripts/agents/coord.py claim ...`.")
    for other in coord.all_claims(root):
        if other["name"] == f.name or coord.expired(other):
            continue
        hit = coord.overlaps(claim, other)
        if hit:
            raise Blocked(f"This claim overlaps {other.get('owner')}'s claim on {other.get('branch')}"
                          f" ({other.get('title')}, {other['name']}): {', '.join(hit)}. Stop and tell your person"
                          " which claim it is.")


def check_path(root: Path, rel_path: str, kind: str, change: dict | None = None) -> None:
    """kind: 'edit' (file exists or not, read from disk), 'add', 'delete'. change: {'old', 'new', 'minus'} for tests."""
    p = rel_path
    exists = (root / p).exists()
    if coord.matches(p, "coord/claims/*.md"):
        check_claim_edit(root, p, kind, change)
        return
    if any_match(p, NEVER) and not any_match(p, NEVER_EXCEPT):
        raise Blocked(f"{p} is never changed by an agent (git internals, secrets, course material, dataset, claims or"
                      " opt-in files). Describe the change in your hand-back instead.")
    if any_match(p, TOOLING):
        if allowed(root, "tooling"):
            return
        raise Blocked(f"{p} is shared agent tooling or team config. A person must create .agent-allow/tooling to let"
                      " an agent change it. Stop and describe the change in your hand-back.")
    if any_match(p, CONTRACT_FILES):
        if not allowed(root, "contracts"):
            raise Blocked(f"{p} is the contract file: changing it breaks other lanes. A person must create"
                          " .agent-allow/contracts first, and tell the lanes that use the contract.")
    if any_match(p, DEPS) and not allowed(root, "deps"):
        raise Blocked(f"{p} changes dependencies. A person must create .agent-allow/deps first.")
    if (not exists and kind != "delete" and any_match(p, FREE_NEW)) or (exists and any_match(p, FREE_EDIT)):
        return
    branch = coord.current_branch(root)
    if branch in ("main", "master", "HEAD"):
        raise Blocked(f"You are on {branch}. Agents never change files on main. A person makes a branch or worktree"
                      " (git switch -c <lane>/<task>) first, then the agent claims its files.")
    own_log = coord.slug(branch)
    if coord.matches(p, "coord/log/*.md") and own_log in p:
        return
    claim = coord.own_claim(root)
    if claim is None:
        raise Blocked(f"Branch {branch} has no claim in coord/claims/ yet. Run `python scripts/agents/coord.py board`"
                      " to see who claimed what; if no active claim overlaps the files you need, run"
                      " `python scripts/agents/coord.py claim --task ... --stage ... --paths ...`, then edit.")
    if coord.expired(claim):
        raise Blocked(f"The claim for {branch} expired on {claim.get('expires')}. Run `coord.py board`, then"
                      " `coord.py claim ...` again to renew it before you continue.")
    is_test = bool(coord.TEST_FILE.search(p))
    tracked = exists and coord.tracked(root, p)
    if is_test and not tracked and kind != "delete" and p.startswith("tests/"):
        return  # new test files are always welcome
    if not any(coord.matches(p, x) for x in claim["paths"] + claim["cross_lane"]):
        table = coord.lanes(root)
        row = coord.owner_of(p, table)
        who = f"{row['owner']}'s lane ({row['lane']})" if row else "no lane (shared)"
        raise Blocked(f"{p} is outside this branch's claim ({claim.get('title')}); it is in {who}. If the task needs it,"
                      " run `coord.py board`: if no other claim overlaps, add the path with `coord.py claim ...` and"
                      " list it under 'Touched other lanes' in your hand-back, or ask your person to add the path to"
                      " the claim. Do not edit it before it is claimed.")
    if is_test and tracked:
        mode = claim.get("tests", "new-only")
        if kind == "delete":
            raise Blocked(f"Deleting {p} removes tests. Agents never delete tracked tests.")
        if mode == "modify" and allowed(root, "tests"):
            return
        if mode == "add" and change is not None and _only_adds(root, p, change):
            return
        if mode == "modify":
            raise Blocked(f"The claim lets tests change, but a person must also create .agent-allow/tests for {p}.")
        raise Blocked(f"{p} is an existing test file and this claim's tests mode is `{mode}`. Add new tests in a new"
                      " file under tests/, or only append to this file when the mode is `add`. Never weaken a test to"
                      " make code pass.")


def _only_adds(root: Path, p: str, change: dict) -> bool:
    if "minus" in change:
        return change["minus"] == 0
    old, new = change.get("old"), change.get("new")
    if old is not None and new is not None:  # Edit: old text must survive inside the new text
        return bool(old) and old in new
    if new is not None:  # Write: every existing line must survive, in order
        try:
            before = (root / p).read_text(encoding="utf-8").splitlines()
        except OSError:
            return False
        it = iter(new.splitlines())
        return all(any(line == other for other in it) for line in before)
    return False


def edits_from_claude(tool: str, ti: dict, cwd: str) -> list[tuple[str, str, dict | None]]:
    raw = ti.get("file_path") or ti.get("notebook_path") or ti.get("path") or ""
    if not raw:
        raise Blocked("Edit without a file path.")
    if tool == "write":
        return [(raw, "edit", {"new": ti.get("content", "")})]
    if tool == "edit":
        return [(raw, "edit", {"old": ti.get("old_string", ""), "new": ti.get("new_string", "")})]
    if tool == "multiedit":
        out = [(raw, "edit", {"old": e.get("old_string", ""), "new": e.get("new_string", "")})
               for e in ti.get("edits") or []]
        return out or [(raw, "edit", None)]
    return [(raw, "edit", None)]  # NotebookEdit


def edits_from_patch(text: str) -> list[tuple[str, str, dict | None]]:
    out, current, minus = [], None, 0
    rows: list[list] = []
    for line in text.splitlines():
        m = re.match(r"^\*\*\* (Add|Update|Delete) File:\s*(.+?)\s*$", line)
        if m:
            current = [m.group(2), {"Add": "add", "Update": "edit", "Delete": "delete"}[m.group(1)], 0]
            rows.append(current)
            continue
        m = re.match(r"^\*\*\* Move to:\s*(.+?)\s*$", line)
        if m and current:
            rows.append([m.group(1), "add", 0])
            current[1] = "delete"
            continue
        if current and line.startswith("-") and not line.startswith("---"):
            current[2] += 1
    for path, kind, minus in rows:
        out.append((path, kind, {"minus": minus}))
    if not out:
        raise Blocked("apply_patch with no file headers; use the standard *** Update File: format.")
    return out


def check_edits(root: Path, edits: list[tuple[str, str, dict | None]], cwd: str) -> None:
    for raw, kind, change in edits:
        p = repo_path(raw, cwd, root)
        if p is None:
            if outside_ok(raw, cwd):
                continue
            raise Blocked(f"{raw} is outside the repository. Agents only write inside the repo or the temp folder.")
        if p.startswith("../"):
            raise Blocked(f"{raw} is outside the repository.")
        check_path(root, p, kind, change)


# ---------------------------------------------------------------- shell policy

def split_segments(cmd: str) -> list[str]:
    """Split a shell line on ; && || | & and newlines, outside quotes. Pulls out $(...) and `...` bodies too."""
    subs = re.findall(r"\$\(([^()]*(?:\([^()]*\)[^()]*)*)\)", cmd) + re.findall(r"`([^`]*)`", cmd)
    segs, buf, quote, i = [], [], None, 0
    while i < len(cmd):
        ch = cmd[i]
        if quote:
            buf.append(ch)
            if ch == "\\" and quote == '"' and i + 1 < len(cmd):
                buf.append(cmd[i + 1])
                i += 1
            elif ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
            buf.append(ch)
        elif ch == "\\" and i + 1 < len(cmd):
            buf.append(cmd[i:i + 2])
            i += 1
        elif ch in ";\n|&":
            if ch == "&" and i + 1 < len(cmd) and cmd[i + 1] == ">":
                buf.append(ch)
            elif ch == "&" and buf and buf[-1] in "<>":
                buf.append(ch)
            else:
                segs.append("".join(buf))
                buf = []
        else:
            buf.append(ch)
        i += 1
    segs.append("".join(buf))
    out = [s.strip() for s in segs if s.strip()]
    for s in subs:
        out.extend(split_segments(s))
    return out


def tokens(seg: str) -> list[str]:
    try:
        return shlex.split(seg, posix=True)
    except ValueError:
        return seg.split()


def redirect_targets(seg: str) -> list[str]:
    out = []
    for m in re.finditer(r"(?<![<\d&])(?:\d?>>?|&>>?|>\|)\s*([^\s;&|<>]+)", seg):
        t = m.group(1).strip("'\"")
        if t and not t.startswith("&") and t not in ("/dev/null", "/dev/stderr", "/dev/stdout"):
            out.append(t)
    return out


def strip_prefix(tok: list[str]) -> list[str]:
    """Drop VAR=value assignments and wrappers like sudo/env/time, keep the real command."""
    i = 0
    while i < len(tok):
        t = tok[i]
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", t):
            i += 1
            continue
        base = os.path.basename(t)
        if base in WRAPPERS:
            i += 1
            while i < len(tok) and tok[i].startswith("-"):
                i += 1
                if base in ("timeout",) and i < len(tok) and re.match(r"^\d", tok[i]):
                    i += 1
            if base == "timeout" and i < len(tok) and re.match(r"^\d", tok[i]):
                i += 1
            continue
        break
    return tok[i:]


def check_git(args: list[str], root: Path) -> None:
    i = 0
    while i < len(args) and args[i].startswith("-"):
        a = args[i]
        if a in ("-c",) or a.startswith(("--git-dir", "--work-tree", "--exec-path", "--config-env", "--namespace")):
            raise Blocked(f"`git {a}` overrides git's config or location. Not allowed for agents.")
        if a in ("-C",):
            i += 2
            continue
        i += 1
    if i >= len(args):
        return
    sub, rest = args[i], args[i + 1:]
    joined = " ".join(rest)
    if "--no-verify" in rest or "core.hooksPath" in joined:
        raise Blocked("Skipping or rerouting git hooks is not allowed for agents.")
    if sub in SAFE_GIT:
        if sub == "fetch" and any(r.startswith(("--upload-pack", "--prune-tags")) for r in rest):
            raise Blocked("Unusual git fetch options are not allowed.")
        return
    if sub == "branch" and (not rest or (rest[0] in BRANCH_LIST and not any(r in BRANCH_WRITE for r in rest))):
        return
    if sub == "remote" and (not rest or rest in (["-v"], ["--verbose"]) or rest[0] in ("show", "get-url")):
        return
    if sub == "worktree" and rest[:1] == ["list"]:
        return
    if sub == "stash" and rest[:1] in (["list"], ["show"]):
        return
    if sub == "config" and rest and rest[0] in ("--get", "--get-all", "--list", "-l", "--get-regexp"):
        return
    raise Blocked(f"`git {sub}` changes the repository. Agents only read git (status, diff, log, show, fetch...)."
                  " Leave changes in the working tree; a person reviews, commits and pushes.")


def check_gh(args: list[str]) -> None:
    pair = tuple(a for a in args if not a.startswith("-"))[:2]
    if pair in GH_READ:
        return
    if pair and pair[0] in ("auth", "--version", "help"):
        if pair[:2] == ("auth", "status"):
            return
    raise Blocked(f"`gh {' '.join(args[:2])}` can change GitHub (or is not on the read-only list). Agents only use gh"
                  " to view pull requests, issues and runs. A person opens and merges pull requests.")


def check_aws(args: list[str], root: Path) -> None:
    pos = [a for a in args if not a.startswith("-")]
    if not allowed(root, "aws-read"):
        raise Blocked("Agents do not call AWS. Tests fake AWS with moto. If this task needs a read-only look at the"
                      " live account, a person creates .agent-allow/aws-read for this session.")
    if len(pos) >= 2 and pos[0] in ("configure", "iam") and pos[1] not in ("list-roles", "get-role", "list-policies"):
        raise Blocked("`aws configure` and IAM changes are people-only.")
    verb = pos[1] if len(pos) >= 2 else ""
    if pos[:2] == ["sts", "get-caller-identity"] or AWS_READ_VERBS.search(verb):
        return
    raise Blocked(f"`aws {' '.join(pos[:2])}` is not a read. Even with aws-read allowed, agents only describe, get"
                  " and list.")


def check_paths_written(paths: list[str], root: Path, cwd: str, what: str) -> None:
    for raw in paths:
        if raw.startswith("-"):
            continue
        p = repo_path(raw, cwd, root)
        if p is None:
            if outside_ok(raw, cwd):
                continue
            raise Blocked(f"{what} writes {raw}, outside the repository.")
        if any_match(p, NEVER) and not any_match(p, NEVER_EXCEPT):
            raise Blocked(f"{what} would change {p}, which agents never change.")
        if any_match(p, TOOLING) and not allowed(root, "tooling"):
            raise Blocked(f"{what} would change {p} (agent tooling). A person must create .agent-allow/tooling first.")
        if any_match(p, CONTRACT_FILES) and not allowed(root, "contracts"):
            raise Blocked(f"{what} would change {p}, the contract file.")
        if p.startswith("tests/") and (root / p).exists() and coord.tracked(root, p) and what.split()[0] in (
                "rm", "mv", "unlink", "truncate", "shred"):
            raise Blocked(f"{what} would remove or overwrite the existing test {p}.")


def check_inline(code: str, root: Path) -> None:
    if INLINE_GIT.search(code):
        raise Blocked("Inline code that runs git writes is not allowed. Agents never commit or push.")
    if INLINE_AWS.search(code) and not allowed(root, "aws-read"):
        raise Blocked("Inline code that calls AWS is not allowed. Use the moto-backed tests instead.")


def check_segment(seg: str, root: Path, cwd: str, depth: int = 0) -> None:
    if depth > 4:
        raise Blocked("Command nests too deeply to check.")
    if re.search(r"(^|\s)--no-verify\b", seg) or "core.hooksPath" in seg or "core.hookspath" in seg.lower():
        raise Blocked("Skipping or rerouting git hooks is not allowed for agents.")
    if re.search(r"(^|[\s;&|(])PANIC_AGENT=", seg):
        raise Blocked("PANIC_AGENT marks this session as an agent (claims, hooks). Do not set or clear it.")
    for t in redirect_targets(seg):
        check_paths_written([t], root, cwd, f"redirect > {t}")
    tok = strip_prefix(tokens(seg))
    if not tok:
        return
    head = tok[0]
    name = os.path.basename(head).lower()
    if name.endswith(".exe"):
        name = name[:-4]
    if head.startswith("$") or head.startswith("`") or "$(" in head:
        raise Blocked("Commands built from variables ($X ...) cannot be checked. Write the command out.")
    if name in ("eval", "source", ".", "alias", "trap"):
        raise Blocked(f"`{name}` runs code the guard cannot see. Write the command out.")
    args = tok[1:]
    if any(re.search(r"(^|/)\.env(\.|$)", a) and not a.endswith(".env.example") and os.path.isfile(
            os.path.join(cwd, a)) for a in args) and (
            name in READERS or name in INTERPRETERS or name in ("cp", "mv", "scp", "curl")):
        raise Blocked(".env files hold secrets. Agents do not read or copy them.")
    if name in SHELLS:
        if "-c" in args or any(a.startswith("-") and "c" in a[1:] and not a.startswith("--") for a in args):
            idx = next(i for i, a in enumerate(args) if a == "-c" or (a.startswith("-") and "c" in a[1:]
                                                                       and not a.startswith("--")))
            if idx + 1 < len(args):
                for s in split_segments(args[idx + 1]):
                    check_segment(s, root, cwd, depth + 1)
            return
        script = next((a for a in args if not a.startswith("-")), "")
        if script.endswith(".ps1"):
            raise Blocked("infra/*.ps1 scripts change the live AWS account. People run them.")
        if script.startswith("scripts/hooks/") or "/scripts/hooks/" in script:
            return
        return
    if name in ("powershell", "pwsh") or head.endswith(".ps1"):
        raise Blocked("PowerShell and infra/*.ps1 scripts change the live AWS account. People run them.")
    if name == "git":
        check_git(args, root)
        return
    if name == "gh":
        check_gh(args)
        return
    if name in ("aws", "sam", "cdk", "terraform", "tofu", "eksctl"):
        if name != "aws":
            raise Blocked(f"`{name}` changes cloud infrastructure. People run it.")
        check_aws(args, root)
        return
    if name in INTERPRETERS or re.match(r"^python3(\.\d+)?$", name):
        for flag in ("-c", "-e", "--eval"):
            if flag in args and args.index(flag) + 1 < len(args):
                check_inline(args[args.index(flag) + 1], root)
        script = next((a for a in args if not a.startswith("-")), "")
        mod = args[args.index("-m") + 1] if "-m" in args and args.index("-m") + 1 < len(args) else ""
        target = (script or "").replace("\\", "/")
        if (target.startswith("reliability/") or "/reliability/" in target or mod.startswith("reliability")) and \
                not allowed(root, "aws-read"):
            raise Blocked("reliability/ scripts read the live AWS account. A person runs them, or creates"
                          " .agent-allow/aws-read for a read-only task.")
        if target.endswith("scripts/agents/coord.py") or mod == "scripts.agents.coord":
            sub = next((a for a in args[args.index(script) + 1:] if not a.startswith("-")), "") if script else ""
            if sub == "setup":
                raise Blocked("`coord.py setup` changes the repository's git config. It is for people.")
        if mod in ("pip", "ensurepip") and any(a in ("install", "uninstall") for a in args) \
                and not allowed(root, "deps"):
            raise Blocked("Installing packages is not part of an agent task. A person creates .agent-allow/deps first.")
        return
    if name in ("pip", "pip3", "uv", "poetry", "conda", "npm", "pnpm", "yarn", "brew", "apt", "apt-get", "choco",
                "winget"):
        if any(a in ("install", "add", "uninstall", "remove", "upgrade", "update", "i") for a in args) \
                and not allowed(root, "deps"):
            raise Blocked(f"`{name} {' '.join(args[:1])}` changes installed packages. A person creates"
                          " .agent-allow/deps first.")
        return
    if name in ("curl", "wget") and any(a in ("-T", "--upload-file", "-d", "--data", "-F", "--form", "-X")
                                         for a in args):
        raise Blocked("Sending data to a web service is not part of an agent task.")
    if name in WRITERS:
        targets = [a for a in args if not a.startswith("-")]
        if name in ("cp", "mv", "install", "rsync", "ln") and targets:
            targets = targets[-1:] + ([targets[0]] if name == "mv" else [])
        check_paths_written(targets, root, cwd, f"{name} {' '.join(args)}"[:120])
        return
    if name == "sed" and any(a == "-i" or a.startswith("-i") or a == "--in-place" for a in args):
        files = [a for a in args if not a.startswith("-")][1:]
        check_paths_written(files, root, cwd, "sed -i")
        return
    if name == "dd":
        check_paths_written([a[3:] for a in args if a.startswith("of=")], root, cwd, "dd")
        return
    if name in ("find",) and ("-delete" in args or "-exec" in args):
        if "-exec" in args:
            check_segment(" ".join(args[args.index("-exec") + 1:]).rstrip(";\\+ "), root, cwd, depth + 1)
        else:
            check_paths_written([a for a in args if not a.startswith("-")][:1], root, cwd, "find -delete")
        return


def check_bash(cmd: str, root: Path, cwd: str) -> None:
    if not cmd.strip():
        return
    if re.search(r"<<-?\s*['\"]?\w+", cmd):  # heredoc bodies: check the writer line, then scan the body
        first, _, body = cmd.partition("\n")
        for seg in split_segments(first):
            check_segment(seg, root, cwd)
        check_inline(body, root)
        return
    for seg in split_segments(cmd):
        check_segment(seg, root, cwd)


# ---------------------------------------------------------------- entry point

def decide(payload: dict, agent: str) -> str | None:
    """None to allow, or the reason to block."""
    tool = str(payload.get("tool_name") or payload.get("tool") or "").lower()
    ti = payload.get("tool_input") or payload.get("input") or {}
    if isinstance(ti, str):
        ti = {"command": ti}
    cwd = payload.get("cwd") or os.getcwd()
    root = root_dir(cwd)
    try:
        if tool in BASH_TOOLS or (tool == "" and "command" in ti and agent == "codex"):
            cmd = ti.get("command") or ti.get("cmd") or ""
            if isinstance(cmd, list):
                cmd = cmd[-1] if len(cmd) >= 3 and os.path.basename(cmd[0]) in SHELLS else shlex.join(cmd)
            if "*** Begin Patch" in cmd:
                check_edits(root, edits_from_patch(cmd), ti.get("workdir") or cwd)
            else:
                check_bash(cmd, root, ti.get("workdir") or cwd)
        elif tool in PATCH_TOOLS:
            text = ti.get("command") or ti.get("patch") or ti.get("input") or ""
            if isinstance(text, list):
                text = "\n".join(text)
            check_edits(root, edits_from_patch(text), cwd)
        elif tool in EDIT_TOOLS:
            check_edits(root, edits_from_claude(tool, ti, cwd), cwd)
    except Blocked as e:
        return str(e)
    return None


def main(argv: list[str]) -> int:
    agent = argv[1] if len(argv) > 1 else os.environ.get("PANIC_AGENT", "claude")
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        print("PANIC guard: could not read the hook input, so the call is blocked.", file=sys.stderr)
        return 2
    try:
        reason = decide(payload, agent)
    except Exception as e:  # fail closed
        print(f"PANIC guard error ({type(e).__name__}: {e}); blocking to be safe. Tell a person.", file=sys.stderr)
        return 2
    if reason:
        print(f"PANIC guard blocked this: {reason}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
```

### A12. `scripts/agents/guard.sh`

Finds Python (venv first) and runs the guard; blocks if none is found.

```sh
#!/bin/sh
# Runs scripts/agents/guard.py with the repo's Python. Used by Claude Code and Codex PreToolUse hooks.
# If no Python is found the call is blocked (exit 2), so a missing interpreter never turns the guard off.
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(CDPATH= cd -- "$here/../.." && pwd)
for py in "$root/.venv/bin/python" "$root/.venv/Scripts/python.exe" python3 python py; do
  if command -v "$py" >/dev/null 2>&1; then
    if [ "$py" = py ]; then exec py -3 "$here/guard.py" "$@"; fi
    exec "$py" "$here/guard.py" "$@"
  fi
done
echo "PANIC guard: no Python found (looked for .venv, python3, python, py), so the call is blocked." >&2
exit 2
```

### A13. `scripts/agents/stop_gate.py`

Stop hook: fast checks before hand-back, at most 3 blocks per session.

```python
#!/usr/bin/env python3
"""Stop hook: before an agent hands back, run `scripts/check.py --fast`.

Claude Code and Codex both read exit 2 (reason on stderr) as "keep working". To avoid a loop it
blocks at most 3 times per session, and never when the hook says it is already re-running.
Nothing is printed to stdout, because Codex expects JSON there for Stop hooks.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAX_BLOCKS = 3


def main(argv: list[str]) -> int:
    agent = argv[1] if len(argv) > 1 else "claude"
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        payload = {}
    res = subprocess.run([sys.executable, str(ROOT / "scripts" / "check.py"), "--fast"], cwd=str(ROOT),
                         capture_output=True, text=True, env={**os.environ, "PANIC_AGENT": agent})
    if res.returncode == 0:
        return 0
    tail = "\n".join((res.stdout + res.stderr).strip().splitlines()[-25:])
    if payload.get("stop_hook_active"):
        print(f"PANIC fast checks failed:\n{tail}", file=sys.stderr)
        return 0
    counter = ROOT / ".git" / "panic-stop-blocks.json"
    try:
        counts = json.loads(counter.read_text()) if counter.exists() else {}
    except (OSError, json.JSONDecodeError):
        counts = {}
    sid = str(payload.get("session_id", "unknown"))
    counts[sid] = counts.get(sid, 0) + 1
    try:
        counter.write_text(json.dumps(dict(list(counts.items())[-20:])))
    except OSError:
        pass
    if counts[sid] > MAX_BLOCKS:
        print(f"PANIC fast checks still fail after {MAX_BLOCKS} tries; say so in the hand-back:\n{tail}",
              file=sys.stderr)
        return 0
    print("Before handing back, fix these (from python scripts/check.py --fast), or say in the hand-back why"
          f" you cannot:\n{tail}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
```

### A14. `scripts/agents/stop.sh`

Runs the stop gate with the repo's Python.

```sh
#!/bin/sh
# Stop hook: runs the fast checks before an agent hands back. Same Python lookup as guard.sh.
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(CDPATH= cd -- "$here/../.." && pwd)
for py in "$root/.venv/bin/python" "$root/.venv/Scripts/python.exe" python3 python py; do
  if command -v "$py" >/dev/null 2>&1; then
    if [ "$py" = py ]; then exec py -3 "$here/stop_gate.py" "$@"; fi
    exec "$py" "$here/stop_gate.py" "$@"
  fi
done
echo "PANIC stop gate: no Python found; run python scripts/check.py --fast by hand." >&2
exit 0
```

### A15. `scripts/check.py`

The one gate for people, agents and CI.

```python
#!/usr/bin/env python3
"""The one check command for people, agents and CI. Same on macOS, Windows and Linux.

    python scripts/check.py            lint, every test, coordination checks (what CI runs)
    python scripts/check.py --fast     lint and coordination checks only (the agents' stop gate)
    python scripts/check.py --base origin/main   also fail on removed tests or new skips (pull requests)

Exit 0 only when every step passes. Steps that need a tool which is not installed fail with the
install line, except bandit, which is skipped locally and always runs in CI.
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LINT_PATHS = ["app", "glue", "lambdas", "ml", "sim", "reliability", "tests", "scripts"]
RUFF_RULES = "E9,F63,F7,F82,F401,F811,F841"
BANDIT_PATHS = ["app", "glue", "lambdas", "ml", "sim", "reliability"]


def run(name: str, cmd: list[str], env: dict | None = None) -> bool:
    print(f"== {name}: {' '.join(cmd)}", flush=True)
    res = subprocess.run(cmd, cwd=str(ROOT), env={**os.environ, **(env or {})})
    ok = res.returncode == 0
    print(f"== {name}: {'ok' if ok else 'FAILED'}\n", flush=True)
    return ok


def have(module: str) -> bool:
    return importlib.util.find_spec(module) is not None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--fast", action="store_true", help="skip the test suite")
    ap.add_argument("--base", help="compare tests against this ref (pull requests)")
    args = ap.parse_args(argv)
    py = sys.executable
    coord = str(ROOT / "scripts" / "agents" / "coord.py")
    agent = os.environ.get("PANIC_AGENT", "")
    results: list[tuple[str, bool]] = []

    if have("ruff"):
        paths = [p for p in LINT_PATHS if (ROOT / p).exists()]
        results.append(("lint", run("lint", [py, "-m", "ruff", "check", "--select", RUFF_RULES, *paths])))
    else:
        print("== lint: ruff is not installed. Run: python -m pip install -r requirements-dev.txt\n")
        results.append(("lint", False))

    results.append(("coord lint", run("coord lint", [py, coord, "lint"])))

    scope_ok = run("scope", [py, coord, "scope"])
    if not scope_ok and not agent:
        print("== scope: people may change files outside a claim; this is a warning for you.\n")
        scope_ok = True
    results.append(("scope", scope_ok))

    if args.base:
        results.append(("testguard", run("testguard", [py, coord, "testguard", "--base", args.base])))

    if not args.fast:
        if have("pytest"):
            results.append(("tests", run("tests", [py, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
                                         env={"PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"})))
        else:
            print("== tests: pytest is not installed. Run: python -m pip install -r requirements-dev.txt\n")
            results.append(("tests", False))
        if have("bandit"):
            results.append(("security lint", run("security lint", [py, "-m", "bandit", "-q", "-r", *BANDIT_PATHS,
                                                                    "-lll", "--skip", "B324"])))
        else:
            print("== security lint: bandit not installed, skipped here (CI runs it)\n")

    print("Summary: " + ", ".join(f"{n} {'ok' if ok else 'FAILED'}" for n, ok in results))
    return 0 if all(ok for _, ok in results) else 1


if __name__ == "__main__":
    sys.exit(main())
```

### A16. `scripts/hooks/_py.sh`

Shared helpers for the git hooks.

```sh
# Sourced by the git hooks: finds the repo's Python (venv first), works in Git Bash on Windows too.
panic_py() {
  root=$(git rev-parse --show-toplevel)
  for py in "$root/.venv/bin/python" "$root/.venv/Scripts/python.exe" python3 python; do
    if command -v "$py" >/dev/null 2>&1; then echo "$py"; return 0; fi
  done
  return 1
}
panic_agent_refuse() {
  if [ -n "$PANIC_AGENT" ] || [ -n "$CODEX_SANDBOX" ] || [ -n "$CODEX_SANDBOX_NETWORK_DISABLED" ] || [ -n "$CLAUDECODE" ]; then
    echo "PANIC: agents never $1. Leave the change in the working tree for a person to review." >&2
    exit 1
  fi
}
```

### A17. `scripts/hooks/pre-commit`

Agents never commit; no commits on main; no secrets, dataset or opt-in files; scope warning.

```sh
#!/bin/sh
# PANIC pre-commit: agents never commit; people get a scope and secrets check.
. "$(git rev-parse --show-toplevel)/scripts/hooks/_py.sh"
panic_agent_refuse "commit"
branch=$(git rev-parse --abbrev-ref HEAD)
if [ "$branch" = "main" ] || [ "$branch" = "master" ]; then
  echo "PANIC: no direct commits to main (team working agreement). Make a branch: git switch -c <lane>/<task>" >&2
  echo "If this really must go on main, a person can run git commit --no-verify." >&2
  exit 1
fi
bad=$(git diff --cached --name-only --diff-filter=ACMR | grep -E '(^|/)\.env($|\.)|\.pem$|\.key$|(^|/)credentials$|^sources/03-dataset/|^\.agent-allow/' | grep -v '\.env\.example$')
if [ -n "$bad" ]; then
  echo "PANIC: these staged files must not be committed (secrets, dataset or agent opt-in files):" >&2
  echo "$bad" >&2
  exit 1
fi
py=$(panic_py) || { echo "PANIC: no Python found for the scope check; skipping it." >&2; exit 0; }
"$py" "$(git rev-parse --show-toplevel)/scripts/agents/coord.py" scope --staged || \
  echo "PANIC: warning only. Files outside your claim are staged; say why in the pull request." >&2
exit 0
```

### A18. `scripts/hooks/pre-push`

Agents never push; no pushes to main; full check before push.

```sh
#!/bin/sh
# PANIC pre-push: agents never push; nobody pushes to main; the full check runs first.
. "$(git rev-parse --show-toplevel)/scripts/hooks/_py.sh"
panic_agent_refuse "push"
while read -r local_ref local_sha remote_ref remote_sha; do
  case "$remote_ref" in
    refs/heads/main|refs/heads/master)
      echo "PANIC: no direct pushes to main. Push your branch and open a pull request." >&2
      exit 1 ;;
  esac
done
py=$(panic_py) || { echo "PANIC: no Python found; run python scripts/check.py yourself before pushing." >&2; exit 0; }
if [ -n "$PANIC_SKIP_CHECK" ]; then
  echo "PANIC: PANIC_SKIP_CHECK set, skipping scripts/check.py (CI still runs it)." >&2
  exit 0
fi
"$py" "$(git rev-parse --show-toplevel)/scripts/check.py" || {
  echo "PANIC: checks failed, push stopped. Fix them, or push anyway with PANIC_SKIP_CHECK=1 git push (CI still runs)." >&2
  exit 1
}
```

### A19. `coord/README.md`

The team loop, folder meanings, what the guard blocks, opt-in files, class mapping.

```markdown
# How four people and their agents work in one repo at once

**Bottom line.** A light guardrail, not a gate. A person makes a branch and gives the agent its task. The agent reads
the task and the code, checks the board, then writes its own claim listing the only files it will change. A guard that
both Claude Code and Codex run blocks everything else, which is what stops two agents editing the same file. Any
file in any lane may be claimed; crossing a lane means saying so in the hand-back and the PR. `python scripts/check.py`
is the one check for people, agents and CI. Anyone can see who is doing what with
`python scripts/agents/coord.py board`. No branch protection yet, by team decision.

## The loop for one task

1. **Issue.** One GitHub issue per build step or handoff (team plan). Note its number.
2. **Branch (person).** `git switch -c <lane>/<task>` (lanes: `tom`, `rj`, `caden`, `joe`, `team`), or a worktree
   (`git worktree add ../panic-<task> -b <lane>/<task>`) to run two agents side by side. Give the agent the task.
3. **Agent reads.** The task, `AGENTS.md`, `docs/contracts.md` and the code it needs, so it knows which files the
   work touches.
4. **Agent checks the board.** `python scripts/agents/coord.py board`. If another active claim overlaps a file it
   needs, it stops and says which claim.
5. **Agent claims.**
   `python scripts/agents/coord.py claim --task "Drill scripts" --stage develop --issue 12 --paths "reliability/drills.py,tests/test_drills.py"`
   Any path in any lane is allowed. For each path in another lane the command prints an FYI line (for example
   "FYI: app/dashboard.py is Joe's (Actions, API and app). Say so in the hand-back and the PR."). If another active
   claim overlaps, an agent's claim is refused and the other claim is named. The claim records `claimed_by: agent` or
   `claimed_by: person`. A person may write the claim instead, with the same command.
6. **Person commits the claim.** Agents cannot commit, so as soon as the agent writes its claim the person commits and
   pushes that file on its own (`claim: <task>`). Until then the board on other machines does not show it.
7. **Agent works.** It edits only claimed paths and runs `python scripts/check.py`. If it needs another file it runs
   the board check again, then `coord.py claim` again with the new paths (they are added to the claim), and lists the
   addition in its hand-back. It writes the hand-back to `coord/log/` with "Touched other lanes" filled in.
8. **Person reviews and commits** (no AI attribution), then opens a pull request from the template. `coord.py review`
   lists the lanes the diff touches, labelled "ping these owners".
9. **Gate.** CI runs `python scripts/check.py --base origin/main`. If this PR touches another lane's files, ping that
   owner in the team chat before merging. Any teammate may review.
10. **Merge, then clean up.** Delete the claim file in the last commit before merging (or right after on main).

## Files here

| Folder | What goes in it | Who writes it |
|---|---|---|
| `claims/<branch>.md` | who, which agent, who wrote the claim, branch, AISDLC stage, issue, dates, paths, tests mode | the agent (`coord.py claim`) or a person; a person commits it |
| `log/YYYY-MM-DD-<branch>.md` | the agent's hand-back: changes, claim, other lanes touched, checks, decisions, hand-test list | the agent, from `templates/log.md` |
| `requests/<from>-to-<to>--<slug>.md` | optional: a change you want another person to make, with `status:` | anyone; the receiving person updates status |
| `templates/` | claim, log, request and ADR templates | people (tooling) |

ADRs live in `docs/adr/` as `YYYY-MM-DD-<lane>-<slug>.md`. Contract changes also get a line in
`sources/02-final-project/decisions-log.md`. The old `cross_lane:` claim field is still read if it is there, but
nothing requires it.

## What the guard blocks (agents only)

- git writes (commit, push, merge, rebase, reset, checkout, switch, stash, tag...), `--no-verify`, `git -c`;
- `gh` anything but viewing pull requests, issues and runs;
- AWS, PowerShell, `infra/*.ps1`, `reliability/` scripts (read-only AWS only with `.agent-allow/aws-read`);
- `coord.py setup`, and setting or clearing `PANIC_AGENT`;
- any edit before the branch has a claim (the message says to run `coord.py board`, then `coord.py claim`), any edit
  outside the claim, any edit on `main`, edits to `.git/`, `.env`, course material, the dataset;
- another branch's claim, and deleting any claim: an agent writes only its own branch's claim, and only when no other
  active claim overlaps it;
- edits to tooling (`AGENTS.md`, `.claude/`, `.codex/`, `scripts/`, `.github/`) without `.agent-allow/tooling`;
- edits to `docs/contracts.md` without `.agent-allow/contracts` (a person also tells the lanes that use the contract);
  dependency changes without `.agent-allow/deps`;
- changes to existing tests beyond the claim's `tests` mode.

Git hooks back this up: `pre-commit` and `pre-push` refuse when `PANIC_AGENT` is set, and nobody commits or pushes
straight to `main`. Turn them on once per clone: `python scripts/agents/coord.py setup`.

## Opt-in files (people only, never committed)

`.agent-allow/` is git-ignored. Create a file there for one session and delete it after:
`tooling`, `contracts`, `deps`, `tests`, `aws-read`. Example: `mkdir -p .agent-allow && touch .agent-allow/aws-read`.
These are the cases where a person says yes.

## Mapping to the class process

| Class idea | Here |
|---|---|
| AISDLC stage | the claim's `stage:` (define, data, prepare, design, develop, evaluate, deploy, monitor, docs) |
| Stage gate with explicit pass criteria | `python scripts/check.py` plus the pull request checklist |
| Gate owner | any teammate may review; if the PR touches another lane's files, ping that owner first (`coord.py review` lists them) |
| Build steps and handoffs (team plan) | GitHub issues, plus optional `coord/requests/` for a change someone else should make |
| Decisions log and ADRs | `sources/02-final-project/decisions-log.md` and `docs/adr/` |
| PRR evidence | `coord/log/` hand-backs, ADRs and CI runs |
```

### A20. `coord/templates/claim.md`

Claim format (coord.py claim writes it for you).

```markdown
# Claim: <task>

owner: <lane>
agent: <claude|codex|human>
claimed_by: <agent|person>
branch: <lane>/<task>
stage: <define|data|prepare|design|develop|evaluate|deploy|monitor|docs>
issue: <#n or (none)>
started: <YYYY-MM-DD>
expires: <YYYY-MM-DD>
tests: <new-only|add|modify>
paths:
- <path or glob, in any lane>
```

### A21. `coord/templates/log.md`

Agent hand-back format.

```markdown
# <task in a few words>

Branch: <branch> · Agent: <claude|codex> · Stage: <stage> · Issue: #<n>

## Changed

- `<path>`: <one sentence>

## Claim

- Claim file: `coord/claims/<branch>.md`, written by <agent|person>. Paths added later: <paths, or "none">.
- Person: commit and push the claim file on its own (`claim: <task>`) so the board shows it.

## Touched other lanes

- `<path>`: <owner and lane from docs/contracts.md> (or "none")

## Checks

`python scripts/check.py`: <summary line>

## Decisions

- <decision and why, or "none"> (ADR: <path or none>)

## Not checked

- <what and why, or "nothing">

## Optional requests

- <coord/requests/... for a change you want another person to make, or "none">

## Hand-test

1. <command or click> → <expected result>
```

### A22. `coord/templates/request.md`

Lane-to-lane request format.

```markdown
# <what you need, in a few words>

<!-- Optional. Use this for a change you want another person to make. A file you changed yourself in another
     lane goes in your claim and the hand-back ("Touched other lanes"), not here. -->

status: open
from: <lane>
to: <lane>
due: <YYYY-MM-DD>
issue: #<n or none>

## What and why

<the change, the contract or file it touches, and what breaks or waits without it>

## Done when

- <observable result, e.g. a test name that passes>
```

### A23. `coord/templates/adr.md`

ADR format for dated ADR names.

```markdown
# <decision in a few words>

- Date: <YYYY-MM-DD>
- Owner: <lane / person>
- Status: proposed
- Stage: <AISDLC stage>

## Context

## Decision

## Why

## Consequences
```

### A24. `.github/pull_request_template.md`

Pull request template: lane, stage, claim, hand-back, reviewers, checks.

```markdown
## What changes

Before:

After:

## Lane, claim and contracts

- Lane (from `docs/contracts.md`) and AISDLC stage:
- Issue: #
- Claim: `coord/claims/<branch>.md` (deleted in the last commit before merge)
- Agent hand-back: `coord/log/...` (or "written by hand")
- Lanes this diff touches (`python scripts/agents/coord.py review`, "ping these owners"), and the files from the
  hand-back's "Touched other lanes":
- If this PR touches another lane's files, ping that owner in the team chat before merging. Any teammate may review.
- Contracts touched (S3 prefix, CSV columns, endpoint, env var, metric, alarm), or "none":
- If a contract changed: the lanes that use it were told, and `decisions-log.md` has a line.
- ADRs or optional `coord/requests/` added:

## Checks

- [ ] `python scripts/check.py` passes (lint, all tests, coordination lint, scope)
- [ ] No tests removed or skipped (or the `tests-modified` label is on, with the reason here)
- [ ] New AWS resources are in both `infra/rebuild.ps1` and `infra/teardown.ps1`, or there are none
- [ ] No secrets, keys or `.env` files

## How to test by hand

1.
```

### A25. `.gitattributes`

Keeps shell scripts, hooks and Python on LF so Git Bash on Windows can run them.

```text
*.sh text eol=lf
scripts/hooks/* text eol=lf
*.py text eol=lf
```

### A26. `tests/test_agent_guards.py`

Tests that pin the guard and coord behavior (run in the normal suite). The light-mode tests are in A26b.

```python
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
    "python reliability/approve.py check", "python scripts/agents/coord.py setup",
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
```

### A26b. `tests/test_light_mode.py`

Tests for light mode: cross-lane claims with an FYI, scope passing for a claimed cross-lane path, the guard's
remaining blocks, and agents writing their own claims.

```python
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
```

## Part A: edits to existing files

### A27. `.gitignore`: add at the end

```text

# agents
.agent-allow/
.claude/settings.local.json
CLAUDE.local.md
.claude/worktrees/
.DS_Store
```

### A28. `docs/contracts.md`: three small edits

1. In the opening paragraph, fix the path: `sources/02-final-project/docs/decisions-log.md` becomes
   `sources/02-final-project/decisions-log.md` (the file is not in a `docs/` folder).
2. In the Owners table, at the end of the MLOps and reliability row's Paths cell, add:
   `` , agent tooling (`AGENTS.md`, `CLAUDE.md`, `.claude/`, `.codex/`, `scripts/`, `coord/README.md`, `coord/templates/`) ``
3. Add a row after the Actions, API and app row (`coord.py` reads the key from the Owner column, so it must say Team):

```text
| Shared (rebuild and teardown) | Team | `infra/*.ps1`, `infra/rebuild.ps1`, `infra/teardown.ps1`, `README.md`, `requirements-dev.txt` |
```

## After applying (a person runs these)

macOS or Linux (zsh or bash):

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt bandit
.venv/bin/python scripts/agents/coord.py setup
.venv/bin/python scripts/agents/coord.py claim --task "Team seed: agent coordination kit" --stage develop --agent human --paths "scripts/**,coord/**,.claude/**,.codex/**,AGENTS.md,CLAUDE.md,.gitattributes,.gitignore,.github/pull_request_template.md,docs/contracts.md,tests/test_agent_guards.py,tests/test_light_mode.py"
.venv/bin/python scripts/check.py
.venv/bin/python scripts/agents/coord.py board
```

Windows (PowerShell):

```powershell
py -3 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt bandit
.venv\Scripts\python scripts\agents\coord.py setup
.venv\Scripts\python scripts\check.py
.venv\Scripts\python scripts\agents\coord.py board
```

`check.py` sets `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1` for pytest itself, so the `byu_pytest_utils` plugin in a conda
Python cannot crash it. Delete the seed's claim file in the last commit before the pull request merges.

## Part B: needs the team's yes before it goes in

These change how every teammate's pull requests are checked or reviewed, so they go in only after RJ, Tom and Joe
agree (a yes in Discord, or their approval on the seed's pull request). Apply them with prompt 02.

1. **CI runs `scripts/check.py`** (B1 below). Same lint, tests, bandit and gitleaks as now, plus the coordination
   lint and, on pull requests, the test guard. Needs a `tests-modified` label in the GitHub repo.
2. **CODEOWNERS for every lane** (B2 below). Needs Tom's, RJ's and Joe's GitHub handles. In light mode it only
   suggests reviewers.
3. **Branch protection on `main`: off for now, by team decision (Dec 8).** When the team wants it later (GitHub,
   Settings, Branches): require a pull request, 1 approval, the `Lint and test` check, and no force pushes. Only a
   repo admin can turn it on.
4. **The agent rules apply to teammates' agents too**: no commits or pushes by agents, a claim (the agent writes it)
   before edits, the guard. Each teammate turns the git hooks on in their own clone (`coord.py setup`).
5. **Subagent model pins** in `.claude/agents/` (haiku for search and tests, opus for review). Fine to change.
6. **Agent tooling owned by the MLOps lane** (the Owners table edit in A28). Easy to move to Team instead.


### B1. `.github/workflows/ci.yml` (replaces the reliability-patch version)

```yaml
# PANIC continuous integration: every push to main and every pull request runs the same gate as people and agents.
# No AWS credentials are used: AWS is faked with moto, so CI can never change the live system.
name: CI

on:
  push:
    branches: [main]
  pull_request:
    types: [opened, synchronize, reopened, labeled, unlabeled]
  workflow_dispatch:

permissions:
  contents: read

concurrency:
  group: ci-${{ github.ref }}
  cancel-in-progress: true

jobs:
  test:
    name: Lint and test
    runs-on: ubuntu-latest
    timeout-minutes: 15
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0   # full history, so the secret scan and the test guard see every commit

      - name: Secret scan (fails on any committed credential)
        uses: gitleaks/gitleaks-action@v2
        env:
          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}

      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"   # same as the Lambda runtime
          cache: pip
          cache-dependency-path: requirements-dev.txt

      - name: Install test dependencies
        run: python -m pip install -r requirements-dev.txt bandit

      - name: Gate (lint, all tests, security lint, coordination lint)
        if: github.event_name != 'pull_request'
        run: python scripts/check.py

      - name: Gate, plus no removed tests or new skips (pull requests)
        if: github.event_name == 'pull_request'
        env:
          PANIC_TESTS_CHANGED_OK: ${{ contains(github.event.pull_request.labels.*.name, 'tests-modified') && '1' || '0' }}
        run: python scripts/check.py --base origin/${{ github.base_ref }}
```

### B2. `.github/CODEOWNERS` (replaces the reliability-patch version)

```text
# This file only suggests reviewers, one lane each (see the Owners table in docs/contracts.md): GitHub adds the
# owners as requested reviewers. Nobody is required to approve. Branch protection is off for now, by team decision
# (Dec 8), so a code-owner review is not enforced.
# Replace @TOM_HANDLE, @RJ_HANDLE and @JOE_HANDLE with real GitHub handles before merging.
# It would only be enforced if branch protection's "Require review from Code Owners" is turned on for main.

# Data and feature pipeline (Tom)
/sim/                     @TOM_HANDLE
/glue/                    @TOM_HANDLE
/lambdas/sim_tick/        @TOM_HANDLE
/infra/featurestore/      @TOM_HANDLE
/infra/glue/              @TOM_HANDLE

# Models and evaluation (RJ)
/ml/train.py              @RJ_HANDLE
/ml/evaluate.py           @RJ_HANDLE
/ml/evaluation_study.py   @RJ_HANDLE
/ml/baseline_metrics.json @RJ_HANDLE
/docs/evaluation.md       @RJ_HANDLE

# Actions, API and app (Joe)
/lambdas/score_hour/      @JOE_HANDLE
/lambdas/decide/          @JOE_HANDLE
/lambdas/request_approval/ @JOE_HANDLE
/lambdas/api/             @JOE_HANDLE
/statemachine/            @JOE_HANDLE
/app/                     @JOE_HANDLE
/infra/dynamodb/          @JOE_HANDLE

# MLOps and reliability, agent tooling (Caden)
/ml/make_pipeline.py      @cadenannison
/infra/monitoring/        @cadenannison
/lambdas/monitor/         @cadenannison
/reliability/             @cadenannison
/.github/                 @cadenannison
/docs/slo.md              @cadenannison
/docs/runbook.md          @cadenannison
/docs/adr/                @cadenannison
/AGENTS.md                @cadenannison
/CLAUDE.md                @cadenannison
/.claude/                 @cadenannison
/.codex/                  @cadenannison
/scripts/                 @cadenannison
/coord/README.md          @cadenannison
/coord/templates/         @cadenannison

# Shared: every lane reviews contract and rebuild/teardown changes
/docs/contracts.md        @cadenannison @TOM_HANDLE @RJ_HANDLE @JOE_HANDLE
/infra/rebuild.ps1        @cadenannison @TOM_HANDLE @RJ_HANDLE @JOE_HANDLE
/infra/teardown.ps1       @cadenannison @TOM_HANDLE @RJ_HANDLE @JOE_HANDLE
```

## Hand-test

1. `python scripts/check.py` → ends with `Summary: lint ok, coord lint ok, scope ok, tests ok, security lint ok`
   (200 tests with light mode: 181 from the reliability patch plus 19 in `tests/test_light_mode.py`).
2. `python scripts/agents/coord.py who reliability/approve.py infra/rebuild.ps1 sim/fleet_simulator.py` → Caden, Team, Tom.
3. `python scripts/agents/coord.py board` → a table with the seed's claim and "Overlaps: None."
4. `echo '{"tool_name":"Bash","tool_input":{"command":"git push"}}' | sh scripts/agents/guard.sh claude; echo $?`
   → a "PANIC guard blocked this" message, then `2`.
5. `echo '{"tool_name":"Bash","tool_input":{"command":"git status"}}' | sh scripts/agents/guard.sh claude; echo $?`
   → `0`.
6. `PANIC_AGENT=claude git commit --allow-empty -m probe` → "PANIC: agents never commit", nothing committed.
7. Start Claude Code in the repo and ask it to run `git commit --dry-run -m probe` → it reports the guard blocked it.
8. Start Codex, trust the project, approve the two hooks in `/hooks`, ask it to run `git push --dry-run` → blocked.
9. Light mode: on a scratch branch, `python scripts/agents/coord.py claim --task "light mode probe" --stage develop
   --issue 0 --paths "app/dashboard.py"` → prints an `FYI: ... is Joe's` line and exits 0. Delete the claim file.
10. `python scripts/agents/coord.py review` → "Ping these owners in the team chat before merging: ...".
11. In Claude Code on a scratch branch, ask the agent for a one-line change to `reliability/slo_report.py` → it runs
    the board, writes its own claim (`claimed_by: agent`), then edits. Delete the claim and the change afterwards.

## Known limits

- The guard reads commands; it cannot see inside a script file an agent writes and then runs. The git hooks are the
  backstop for commits and pushes (they refuse when `PANIC_AGENT` is set), and scope is checked again at stop.
- Codex reads `.codex/` and its hooks only after you trust the project and approve each hook; a changed hook needs
  approving again. On Windows the Codex hooks use the `py` launcher (`commandWindows`); check they appear in
  `/hooks` on Windows before relying on them.
- Claude Code on Windows runs the hooks with Git Bash (`"shell": "bash"`), so Git for Windows must be installed.
- People are not blocked by the guard. Claims and scope are warnings for people and rules for agents.
- An agent writes its claim with `coord.py claim`, which reads the board first. A claim file only reaches other
  machines when a person commits and pushes it, so two agents on different machines can overlap until then.
- `.claude/settings.json` still lists `Edit(./coord/claims/**)` under `deny`, so Claude Code's own permission layer
  stops a direct edit of a claim file even though the guard allows one. `coord.py claim` is unaffected and is the
  documented way to write a claim. Remove that deny line to allow direct edits.
