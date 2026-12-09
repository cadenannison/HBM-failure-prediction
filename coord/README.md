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
