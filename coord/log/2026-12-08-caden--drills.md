# Failure drills script, evidence table, drill tests

Branch: caden/drills · Agent: claude · Stage: monitor · Issue: none

## Changed

- `infra/12-drills.ps1`: new. `-Drill drift|data-quality|refused-hour|missed-hour|rollback-plan` and `-Restore`. Env drills write the whole `panic-sim-tick` environment from `BUCKET=panic-dev-data-278634873542` plus the drill variable; `missed-hour` disables the schedule with the full `teardown.ps1` line. Polls every 5 min (limits 270, 120, 90, 180), restores in `finally`, saves alarm history to `docs/evidence/drill-<name>-<yyyyMMdd-HHmm>.txt`. `rollback-plan` runs `promote.py plan --force-plan` and saves the output with the promote and rollback commands.
- `docs/evidence/README.md`: new. Table to fill (drill, date, alarm, minutes to alarm, minutes to recover, runbook section, what we would change).
- `docs/runbook.md`: "Run the failure drills" now points at the script.
- `tests/test_ops_scripts.py`: 9 tests added (existing tests untouched): BUCKET in the only env writer, restore in `finally`, `-Restore`, schedule lines equal teardown/rebuild, rollback-plan writes nothing, evidence table.

## Claim

- Claim file: `coord/claims/caden--drills.md`, written by a person. Paths added later: none.
- Person: commit and push the claim file on its own (`claim: <task>`) so the board shows it.
- The board also lists an identical claim for `caden/light-mode`, which shows as an overlap. Same task and person; delete whichever is stale.

## Touched other lanes

- none (`docs/runbook.md`, `infra/`, `docs/evidence/` and the ops tests are Caden's lane)

## Checks

`.venv/bin/python scripts/check.py`: lint ok, coord lint ok, scope ok, tests ok (209 passed). Bandit not installed locally, skipped (CI runs it). The default `python` here lacks numpy, so I used the repo `.venv`.

## Decisions

- Alarm waits are limits, not fixed holds: the drill stops waiting when the alarm hits ALARM, then restores. For `missed-hour` that can be before 2 full hours; the alarm needs two empty hourly periods, so expect 2 to 3 hours. (ADR: none)
- The script refuses to start if the system is paused (`panic-row` not InService), the schedule is not ENABLED, the alarm's email is muted, the alarm is already in ALARM, or another drill's variables are still on the Lambda.
- `-Restore` re-enables the schedule only when `panic-row` is InService, so it never turns on a schedule for a paused system.
- `rollback-plan` uses `--force-plan` so the rollback commands are saved even while the promotion gate has not passed; the evidence file records the exit code. It writes `build/rollout-v<n>.json` locally only.
- Environment is passed with `--environment file://build/drill-env.json` (house style for JSON), not inline.

## Not checked

- The PowerShell script was not run (no PowerShell here, no AWS by instruction). Tests check its text only; a person should run `-Drill rollback-plan` first as the safe smoke test.
- `promote.py plan` refuses a version that is not Approved; if the shadow version is not approved, `rollback-plan` will report that.

## Optional requests

- none

## Hand-test

Say in the team chat before each live drill, and check `python reliability/slo_report.py --days 30`: a spent freeze budget means no drills. Run from the repo root, `AWS_PROFILE=panic` signed in, system running.

1. `powershell -ExecutionPolicy Bypass -File infra\12-drills.ps1 -Drill rollback-plan` (about 1 min, no email) → prints the promote and rollback commands and saves `docs/evidence/rollback-plan-<stamp>.txt`. Nothing in AWS changes.
2. `... -Drill refused-hour` (about 70 to 90 min) → BAD_SHARE=0.30 on `panic-sim-tick`; the next :05 run fails; email: `panic-hourly-failed` (P2) from `panic-alerts`. Script restores and saves `drill-refused-hour-<stamp>.txt`.
3. `... -Drill data-quality` (up to 120 min, usually 60 to 90) → BAD_SHARE=0.10; email: `panic-data-quality` (P3).
4. `... -Drill drift` (about 3 to 4.5 h, limit 270 min) → TEMP_SHIFT=1.05; email: `panic-drift` (P3) after 3 drifted hours.
5. `... -Drill missed-hour` (about 2 to 3 h, limit 180 min) → schedule disabled; email: `panic-hourly-missed` (P2). The next hourly run after restore catches up the missed hours.
6. After each: confirm `aws lambda get-function-configuration --function-name panic-sim-tick --query Environment.Variables` shows only BUCKET and `aws scheduler get-schedule --name panic-hourly --query State --output text` shows ENABLED. Ctrl+C mid-drill should restore too; `-Restore` fixes anything left over.
7. Wait for each alarm to return to OK (needs a clean hourly run), then fill that drill's row in `docs/evidence/README.md` and keep the alarm email with the history file.
