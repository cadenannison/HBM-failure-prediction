# Drill evidence

Proof for the production readiness review that PANIC's alarms fire and that rollback is ready. Run drills with
`infra/12-drills.ps1` (see [runbook.md](../runbook.md#run-the-failure-drills)); each run saves its alarm history here as
`drill-<name>-<yyyyMMdd-HHmm>.txt`. `-Drill rollback-plan` saves `rollback-plan-<yyyyMMdd-HHmm>.txt`.

Fill one row per drill after the alarm is back to OK. Keep the alarm email (screenshot or text, no keys or account
details beyond the alarm name) next to the history file.

| Drill | Date | Alarm | Minutes to alarm | Minutes to recover | Runbook section followed | What we would change |
|---|---|---|---|---|---|---|
| drift | | panic-drift | | | | |
| data-quality | | panic-data-quality | | | | |
| refused-hour | | panic-hourly-failed | | | | |
| missed-hour | | panic-hourly-missed | | | | |
| rollback-plan | | (none: changes nothing) | n/a | n/a | Roll back a model | |

Minutes to alarm is printed by the script. Minutes to recover is from the restore time in the history file to the
alarm's return to OK (`aws cloudwatch describe-alarm-history --alarm-name <alarm> --history-item-type StateUpdate`).
