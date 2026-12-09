# Light mode for the lane rules, agents write their own claims

Branch: caden/team-seed · Agent: claude · Stage: develop · Issue: #0

## Changed

- `scripts/agents/coord.py`: `claim` accepts any path, prints an FYI per other-lane path, merges paths on a repeat run, records `claimed_by`, refuses an overlapping claim for agents (nothing written, other claim named); `board` shows who claimed; `review` says "ping these owners"; scope message updated.
- `scripts/agents/guard.py`: agents may run `coord.py claim` and `board` (still not `setup`, and not setting `PANIC_AGENT`); an agent may write only its own branch's claim file, never another's, never delete one; new outside-claim, no-claim and contracts messages.
- `AGENTS.md`, `coord/README.md`: new order of work (read, board, claim, edit, add paths later), rule 1 and rule 4, hand-back with "Claim" and "Touched other lanes", person commits the claim file as `claim: <task>`.
- `coord/templates/claim.md`, `log.md`, `request.md`: `claimed_by`, no `cross_lane`; "Touched other lanes"; request marked optional.
- `.github/pull_request_template.md`, `.github/CODEOWNERS`: ping-the-owner wording; CODEOWNERS only suggests reviewers and branch protection is off.
- `docs/lanes/TEAM_SEED.md`: "Light mode (Dec 8 decision)" note at the top; tables, Part B, hand-test and known limits updated; embedded copies of every changed file regenerated (A1, A10, A11, A19-A22, A24, A26) and `tests/test_light_mode.py` added as A26b.
- `sources/02-final-project/decisions-log.md`: the Dec 8 light-mode row.
- `tests/test_agent_guards.py`: one assertion moved (below). `tests/test_light_mode.py`: 19 new tests.

## Claim

- `coord/claims/caden--team-seed.md`, written by a person. Person: commit and push it on its own (`claim: light mode`).

## Touched other lanes

- None outside Caden's lane (all files are agent tooling, docs or tests). `docs/contracts.md` was not changed.

## Checks

`python scripts/check.py`: lint ok, coord lint ok, scope ok, tests ok (200 passed: 181 plus 19 new). Bandit is not installed here (CI runs it).

## Decisions

- An agent's overlapping claim is refused and not written; a person's is written with a warning, as before.
- Agents are blocked from setting or clearing `PANIC_AGENT` in a command, so an agent cannot pose as a person to skip the overlap refusal.
- A repeat `coord.py claim` on the same branch adds paths to the existing unexpired claim.

## Not checked

- `.claude/settings.json` still denies `Edit(./coord/claims/**)`. Removing it was refused by the permission classifier, so a direct Edit of a claim file is stopped by Claude Code even though the guard allows it. `coord.py claim` is unaffected. A person removes that line if direct edits are wanted.
- `docs/contracts.md` line 4 and `docs/lanes/mlops-reliability-plan.md` line 141 still carry the old wording (not in the claim).
- `docs/lanes/team-seed.patch` was not regenerated, so it holds the pre-light-mode seed. TEAM_SEED.md says so.
- The `reviewer` subagent was not run.

## Optional requests

- none

## Hand-test

1. `python scripts/agents/coord.py claim --task "light mode probe" --stage develop --issue 0 --paths "app/dashboard.py"` on a scratch branch → an `FYI: app/dashboard.py is Joe's` line, exit 0. Delete the claim file.
2. In Claude Code on a scratch branch, ask for a one-line change to `reliability/slo_report.py` → it runs the board, writes its own claim (`claimed_by: agent`), then edits. Delete the claim and the change.
3. `echo '{"tool_name":"Bash","tool_input":{"command":"git push"}}' | sh scripts/agents/guard.sh claude; echo $?` → blocked message, then `2`.
4. `python scripts/agents/coord.py review` → "Ping these owners in the team chat before merging".
5. Read the top note in `docs/lanes/TEAM_SEED.md` and confirm it matches what the team agreed.
