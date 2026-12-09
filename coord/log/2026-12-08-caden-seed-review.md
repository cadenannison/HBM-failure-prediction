# Review of the reliability and team-seed commits (read only)

Branch: caden/team-seed · Agent: claude · Stage: docs · Issue: none

Scope: `git log --oneline main..HEAD` shows two commits: `91f6dde` (caden/reliability) and `7300d46` (caden/team-seed).
Nothing was fixed in this part. `7300d46` is the current seed commit; `1aad1fb`, the hash named in the brief, is an
earlier version of it that is on no branch any more (see issue 2).

## Summary of each commit

**91f6dde, reliability foundation.** Adds the MLOps and reliability lane's work: a service-level and runbook layer
(`docs/slo.md`, `docs/runbook.md`), a contracts page that lists who owns what and every S3 prefix, endpoint and metric
(`docs/contracts.md`), the XOps plan and operating model sections for the design document, three reliability tools
(`approve.py` for model approval, `promote.py` for shadow gate and rollout, `slo_report.py`) with their tests, a pipeline
change that adds a recall gate and lineage metadata (`ml/make_pipeline.py`), eight tiered CloudWatch alarms plus a
dashboard change in the repo, an ADR on PSI drift, a first `AGENTS.md`/`CLAUDE.md`, CODEOWNERS and a PR template, and a CI
change (secret scan, security lint, `reliability/` in lint). It also carries the lane plan and the team-seed spec and
patch.

**7300d46, team seed.** Adds the machinery that lets Claude Code and Codex work in the repo at the same time: a claim
file per branch that lists the only files an agent may change, one guard script both agents run before every shell
command and edit, a `coord.py` tool (board, claim, who, scope, review, testguard, lint), one shared `scripts/check.py`,
git hooks that refuse agent commits and pushes, templates for claims, logs, requests and ADRs, subagent definitions, and
tests for the guard. It rewrites `AGENTS.md`, `CLAUDE.md` and the PR template to match, and fixes one path in
`docs/contracts.md`. The seed commit changes no application code.

## Every changed or added file

Commit key: **R** = 91f6dde (reliability), **S** = 7300d46 (team seed). 58 paths in all. `.gitkeep` files are empty.

| Path | Commit | Purpose |
|---|---|---|
| `.github/CODEOWNERS` | R | Suggests reviewers per path; every line is `@cadenannison` |
| `.github/pull_request_template.md` | R, S | PR checklist; the seed rewrites it for claims, hand-backs and lane review |
| `.github/workflows/ci.yml` | R | Adds secret scan, security lint, `reliability/` in lint and full-history checkout |
| `AGENTS.md` | R, S | Agent working agreement; seed adds claims, guard, hand-back and ADR rules |
| `CLAUDE.md` | R, S | Points Claude Code at `AGENTS.md`; seed adds hook and subagent notes |
| `.claude/settings.json` | S | Runs the guard before Bash and edits, the fast check on stop, denies risky tools |
| `.claude/agents/explorer.md` | S | Read-only code-search subagent |
| `.claude/agents/reviewer.md` | S | Read-only diff reviewer subagent |
| `.claude/agents/test-runner.md` | S | Runs one test file and reports |
| `.codex/config.toml` | S | Codex project settings |
| `.codex/hooks.json` | S | Runs the same guard for Codex |
| `.codex/rules/panic.rules` | S | Codex command rules: no git writes, no PowerShell |
| `.gitattributes` | S | Keeps LF endings on shell scripts and hooks |
| `.gitignore` | S | Ignores `.agent-allow/`, local settings, worktrees |
| `coord/README.md` | S | How people and agents work in one repo |
| `coord/claims/.gitkeep`, `coord/log/.gitkeep`, `coord/requests/.gitkeep` | S | Empty folders for claims, hand-backs, requests |
| `coord/templates/adr.md`, `claim.md`, `log.md`, `request.md` | S | Templates for each coordination file |
| `scripts/agents/coord.py` | S | Board, claim, who, scope, review, testguard, lint, setup |
| `scripts/agents/guard.py` | S | The one guard for both agents |
| `scripts/agents/guard.sh` | S | Finds Python and runs the guard; blocks if none |
| `scripts/agents/stop.sh`, `stop_gate.py` | S | Stop hook that runs the fast checks |
| `scripts/check.py` | S | The one check command for people, agents and CI |
| `scripts/hooks/_py.sh` | S | Python lookup for the git hooks |
| `scripts/hooks/pre-commit` | S | Refuses agent commits and commits on main; scope warning |
| `scripts/hooks/pre-push` | S | Refuses agent pushes and pushes to main; runs the check |
| `tests/test_agent_guards.py` | S | 12 test functions for the guard and `coord.py` |
| `docs/contracts.md` | R, S | Owners table and all cross-lane names; seed adds agent tooling to Caden's row, a Team row, fixes the decisions-log path |
| `docs/adr/0001-psi-drift-in-the-monitor-lambda.md` | R | Records the PSI drift choice |
| `docs/design/operating-model.md` | R | Operating model section for the design document |
| `docs/design/xops-plan.md` | R | XOps plan section for the design document |
| `docs/lanes/TEAM_SEED.md` | R | The seed spec: every seed file written out in full |
| `docs/lanes/team-seed.patch` | R | The same seed as one `git apply` patch |
| `docs/lanes/mlops-reliability-plan.md` | R | Caden's lane plan and agent prompts |
| `docs/runbook.md` | R | Alarm tiers, six-section runbook entries, on-call |
| `docs/slo.md` | R | Four SLOs and error budgets |
| `infra/10-monitoring.ps1` | R | Monitoring deploy script (eight alarms) |
| `infra/monitoring/alarms/panic-alert-storm.json` | R | New P1 alarm |
| `infra/monitoring/alarms/panic-hourly-slow.json` | R | New P4 alarm |
| `infra/monitoring/alarms/panic-actions-failed.json`, `panic-data-quality.json`, `panic-drift.json`, `panic-hourly-failed.json`, `panic-hourly-missed.json`, `panic-live-recall.json` | R | Existing alarms retiered (one-line change each) |
| `infra/monitoring/dashboard.json` | R | Two dashboard additions |
| `ml/make_pipeline.py` | R | Adds the recall gate (`MinRecall`) and lineage metadata |
| `reliability/approve.py` | R | Champion-challenger check and approve command |
| `reliability/promote.py` | R | Shadow gate, rollout plan, saved rollback |
| `reliability/slo_report.py` | R | Reports the four SLOs |
| `tests/test_approve.py`, `tests/test_pipeline_contract.py`, `tests/test_reliability.py` | R | Tests for the three tools and the pipeline contract |

## Known issues

1. **Lane docs in the reliability commit: present.** `docs/lanes/TEAM_SEED.md` and `docs/lanes/team-seed.patch` are in
   `91f6dde`, and `git diff --stat caden/reliability..caden/team-seed` does not list them. The reliability commit
   therefore ships a spec for tooling it does not contain. Both files will also be stale once light mode lands.
2. **`docs/lanes/team-seed.txt` duplicate: not present.** It was in the earlier seed commit `1aad1fb`; the amended
   `7300d46` deletes it (`git diff 1aad1fb 7300d46` shows `D docs/lanes/team-seed.txt`). Nothing to `rm`. `1aad1fb` is
   on no branch, only in the object store.
3. **CI change: present, needs the team's yes.** `.github/workflows/ci.yml` (R) adds a gitleaks step, `fetch-depth: 0`,
   a bandit step and `reliability` in the ruff paths. Two follow-ons: CI does not call `scripts/check.py` or
   `coord.py testguard`, so `coord/README.md` step 6 ("CI runs `python scripts/check.py --base origin/main`") is not true
   yet; and `scripts/check.py` lints `scripts/` while CI does not.
4. **CODEOWNERS handles: partly.** There are no placeholder strings. Every path maps to `@cadenannison` and the header says
   to add each teammate's handle. It does not cover `CLAUDE.md`, `.claude/`, `.codex/`, `scripts/` or `coord/`, which the
   contracts table now puts in Caden's lane. It does nothing without branch protection.
5. **Monitoring changes not deployed: present.** Eight alarm files, `infra/10-monitoring.ps1` and `dashboard.json` are in
   the repo only. `docs/design/operating-model.md` and `xops-plan.md` say so. Deploying changes the live account and waits
   on RJ.

Other things found:

- `docs/lanes/mlops-reliability-plan.md` (line 141) lists "branch protection on `main`, teammates in CODEOWNERS" under
  "Still to do by hand". Light mode turns branch protection off for now, so that line is out of date after Part 2.
- `docs/contracts.md` line 4 says a contract change needs "the owning lane and the consuming lane both approve". Part 2
  keeps contracts behind a person's yes but drops lane approval for agents; the page needs the same wording change under
  `.agent-allow/contracts`. `AGENTS.md` rule 4 says the same.
- No `coord/claims/` file exists for `caden/team-seed`, so the claim rule in `AGENTS.md` stops an agent from editing
  anything here except new `coord/log/` files.
- `sources/02-final-project/decisions-log.md` has no Dec 8 line yet, although `xops-plan.md` (Governance row) says
  "Add the Dec 8 line (Caden)".
- `docs/lanes/TEAM_SEED.md` embeds every seed file in full, so each change to a seed file must be copied there as well.

## Docs the lighter rules make out of date

`docs/design/xops-plan.md` and `docs/design/operating-model.md` say nothing about claims, lane review or CODEOWNERS, so
the new rules do not contradict them. Two small items:

- `xops-plan.md` section 1 says "tests (134 pass)"; the suite is now 181 (before any new tests). That is not a light-mode
  change, but it is stale.
- Both say deploying the alarms and the recall gate "changes the live account, so RJ agrees first". That stays true: it is
  a team agreement about AWS, not a lane-review rule. No edit needed.

## Changed

- `coord/log/2026-12-08-caden-seed-review.md`: this review. No other file was changed.

## Checks

`python scripts/check.py` (run before writing this file, clean tree): `lint ok, coord lint ok, scope ok, tests ok`, 181
tests passed. Bandit is not installed here and was skipped. After this log was added `scope` fails for an agent, because
there is no claim and the file name does not contain the branch slug `caden--team-seed`. A person can rename it or add a
claim.

## Not checked

- Part 2 (light mode) was not started. See the hand-back message for what blocks it.
- Nothing was run against AWS, and CI was not run.

## Hand-test

1. `git log --oneline main..HEAD` → two commits, `7300d46` and `91f6dde`.
2. `git ls-files docs/lanes` → `TEAM_SEED.md`, `mlops-reliability-plan.md`, `team-seed.patch`, and no `team-seed.txt`.
3. `git diff --stat caden/reliability..caden/team-seed -- docs/lanes` → empty (issue 1).
