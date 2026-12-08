# How four people and their agents work in one repo at once

**Bottom line.** Before an agent starts, its person makes a branch and a claim. The claim lists the only files the
agent may change. A guard that both Claude Code and Codex run blocks everything else, and `python scripts/check.py`
is the one gate for people, agents and CI. Progress, decisions and handoffs live in this folder, so anyone can see
who is doing what with `python scripts/agents/coord.py board`.

## The loop for one task

1. **Issue.** One GitHub issue per build step or handoff (team plan). Note its number.
2. **Branch.** `git switch -c <lane>/<task>` (lanes: `tom`, `rj`, `caden`, `joe`, `team`), or a worktree
   (`git worktree add ../panic-<task> -b <lane>/<task>`) to run two agents side by side.
3. **Claim (person).**
   `python scripts/agents/coord.py claim --task "Drill scripts" --stage develop --issue 12 --paths "reliability/drills.py,tests/test_drills.py"`
   It warns about overlaps and about paths in another lane. A cross-lane path needs that owner's ok first.
   Commit and push the claim file on its own (`claim: <task>`), so the board on every machine shows it.
4. **Agent works.** It reads `AGENTS.md`, its claim and `docs/contracts.md`; edits only claimed paths; runs
   `python scripts/check.py`; writes its hand-back to `coord/log/` and any request to `coord/requests/`.
5. **Person reviews and commits** (no AI attribution), then opens a pull request from the template.
   `python scripts/agents/coord.py review` names every lane the diff touches; each of those owners reviews.
6. **Gate.** CI runs `python scripts/check.py --base origin/main`. One teammate from another lane reviews within 24h.
7. **Merge, then clean up.** Delete the claim file in the last commit before merging (or right after on main).

## Files here

| Folder | What goes in it | Who writes it |
|---|---|---|
| `claims/<branch>.md` | who, which agent, branch, AISDLC stage, issue, dates, paths, tests mode | people only (`coord.py claim`) |
| `log/YYYY-MM-DD-<branch>.md` | the agent's hand-back: changes, checks, decisions, hand-test list | the agent, from `templates/log.md` |
| `requests/<from>-to-<to>--<slug>.md` | a change one lane needs from another, with `status:` | anyone; the receiving person updates status |
| `templates/` | claim, log, request and ADR templates | people (tooling) |

ADRs live in `docs/adr/` as `YYYY-MM-DD-<lane>-<slug>.md`. Contract changes also get a line in
`sources/02-final-project/decisions-log.md`.

## What the guard blocks (agents only)

- git writes (commit, push, merge, rebase, reset, checkout, switch, stash, tag...), `--no-verify`, `git -c`;
- `gh` anything but viewing pull requests, issues and runs;
- AWS, PowerShell, `infra/*.ps1`, `reliability/` scripts (read-only AWS only with `.agent-allow/aws-read`);
- `coord.py claim` and `coord.py setup`;
- edits outside the claim, any edit on `main`, edits to `.git/`, `.env`, course material, the dataset, claims;
- edits to tooling (`AGENTS.md`, `.claude/`, `.codex/`, `scripts/`, `.github/`) without `.agent-allow/tooling`;
- edits to `docs/contracts.md` without `.agent-allow/contracts`; dependency changes without `.agent-allow/deps`;
- changes to existing tests beyond the claim's `tests` mode.

Git hooks back this up: `pre-commit` and `pre-push` refuse when `PANIC_AGENT` is set, and nobody commits or pushes
straight to `main`. Turn them on once per clone: `python scripts/agents/coord.py setup`.

## Opt-in files (people only, never committed)

`.agent-allow/` is git-ignored. Create a file there for one session and delete it after:
`tooling`, `contracts`, `deps`, `tests`, `aws-read`. Example: `mkdir -p .agent-allow && touch .agent-allow/aws-read`.

## Mapping to the class process

| Class idea | Here |
|---|---|
| AISDLC stage | the claim's `stage:` (define, data, prepare, design, develop, evaluate, deploy, monitor, docs) |
| Stage gate with explicit pass criteria | `python scripts/check.py` plus the pull request checklist |
| Independent gate owner | a reviewer from another lane; `coord.py review` names who |
| Build steps and handoffs (team plan) | GitHub issues, plus `coord/requests/` for lane-to-lane changes |
| Decisions log and ADRs | `sources/02-final-project/decisions-log.md` and `docs/adr/` |
| PRR evidence | `coord/log/` hand-backs, ADRs and CI runs |
