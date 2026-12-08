# PANIC service level objectives

**Bottom line.** PANIC promises four things: scores for every hour are out within 15 minutes of the scheduled
start, telemetry is clean, every action workflow finishes, and the live models keep the precision promise their
actions are priced on. Three are measured against an error budget; the fourth is a guardrail with a floor.
`python reliability/slo_report.py --days 7` reports all four from the live system (read-only) and exits 1 when any
is out of budget. Owner: Caden (MLOps and reliability).

## The objectives

| SLO | Promise (SLI / target) | Window and error budget | Measured from | Alarm that warns first | Deployment freeze trigger |
|---|---|---|---|---|---|
| 1. Freshness | 99% of hours have a SUCCEEDED `panic-hourly` run that started that hour and finished by minute 20 (scheduled at :05, 15-minute deadline) | 30 days = 720 hours, so 7.2 missed hours (432 minutes); 7 days allows 1.7 | Step Functions execution history | `panic-hourly-failed`, `panic-hourly-missed`, `panic-hourly-slow` | 4 or more missed hours in the last 30 days (over half the budget): no promotions or drills until `slo_report.py --days 30` shows 3 or fewer |
| 2. Data quality | 99% of hours with telemetry have at most 5% of rows quarantined by the data contract (normal is about 1%) | 30 days, 7.2 bad hours | `PANIC/DataQuality` RowsQuarantined / RowsReceived (same math as the alarm) | `panic-data-quality` | 4 or more bad hours in 30 days: no changes to the Glue job or the simulator except the fix |
| 3. Action reliability | 99.5% of `panic-actions` executions end without FAILED, TIMED_OUT or ABORTED (an expired bank approval ends normally and is not a failure) | 30 days, 1 failed execution in 200 | Step Functions execution history | `panic-actions-failed` | Any failed execution in the last 7 days that is not explained in `docs/incidents/`: no changes to the action workflow or the scorer's thresholds |
| 4. Model quality (guardrail) | Over the window, per level: live precision at or above the action-cost floor (row and column 10%, bank 20%) and live recall at or above 50% | Rolling 7 days; no budget, a floor | `monitoring/live_quality/` (graded at H+2) | `panic-live-recall`, `panic-alert-storm` | Any level under its floor in `slo_report.py --days 7`: no promotion of any level, and roll back if a promotion happened in the window |

`panic-drift` is an early warning, not an SLO: drift by itself breaks no promise to the user, but it usually shows up
before the model quality guardrail does, so it alerts (P3) and its runbook section says when to retrain.
`panic-alert-storm` guards against a model flagging healthy parts at volume and is the rollback trigger (P1).
Alarm tiers, escalation and suppression rules: [runbook.md](runbook.md#alert-tiers-and-escalation).

An SLO is not an alarm threshold. The freshness SLO is spent down over 30 days; the alarms fire on one bad hour so
someone looks before the budget goes.

Why these numbers:

- **15 minutes** is the operating promise in our answer to Dr. T ("scores out within 15 minutes of each hour").
  Measured end to end is about 90 seconds (`docs/scaling.md`), so the deadline leaves 10x headroom for cold starts
  and retries. The deadline matters because the labels mean "fails within the next hour": a score that arrives late
  has used up the warning it was meant to give.
- **99%** allows about one bad hour every four days. A missed hour is recoverable (the scorer catches up every
  unscored hour on its next run), so this is a freshness promise, not a data-loss one.
- **5% quarantine** is the existing alarm limit; above it, the scores for that hour are built on a thin, possibly
  biased sample.
- **99.5% for actions** is stricter because a failed action workflow means an alert nobody acted on.
- **Precision floors** come from `ml/train.py` (`PRECISION_FLOOR`): below 1 in 10 real alerts, a row or column
  action costs more than it saves (`docs/cost.md`). A test keeps the two files in step.

## How the report counts

- Paused time is not downtime. Between work sessions the team pauses the system (`infra/teardown.ps1`), so a stretch
  of 3 or more hours in a row with no hourly execution counts as paused and is left out (and reported). One or two
  empty hours count as missed. `--strict` counts every empty hour.
- An hour that is still before its deadline is not counted yet.
- Live recall for model v3 is inflated (v3 trained on most of the replayed stretches; `docs/evaluation.md`
  section 5), so SLO 4 is a guardrail on the live system, not the quality claim. The quality claim is offline.

## Error budget policy

| Budget left (30 days) | What we do |
|---|---|
| More than 50% | Normal work: drills, promotions and changes go ahead |
| 0 to 50% | Every change to the live system gets a second person watching the next hourly run |
| Spent | Freeze: no promotions or drills until the cause is fixed and written up in `docs/incidents/` |

## Promotion gate (new model versions)

Two checks, in order. First, approval: Caden approves a registry version only after
`python reliability/approve.py check --level <level> --version <n>` passes: lift at least 10, the precision floor
met, no regression against the champion (average precision at most 0.02 below the newest approved version; advisory
when the champion was evaluated with another recipe), and lineage recorded (git commit and training data URI).

Then the shadow gate: a model in shadow goes live only after `python reliability/promote.py check --days 3` passes
for every level:

- at least 24 graded shadow hours and at least 5 real failures seen
- shadow precision at or above the level's floor, shadow recall at or above 30%
- zero shadow scoring errors in the window

The gate does not ask the challenger to beat the live model on live numbers (v3's are inflated). Offline evaluation
decides quality; the gate checks the challenger works in operation. `promote.py plan` then writes a rollout record
with the promote commands and, before anything changes, the rollback commands. The procedure is in
[runbook.md](runbook.md#promote-a-shadow-model).

## Open decisions

- Decided Dec 8: Caden approves model versions in the registry (RJ owns training and the evaluation report each
  approval reads). Record it in `sources/02-final-project/decisions-log.md`, and note that the IAM plan on `iam-setup`
  proposed RJ.
- Thresholds above are proposals from the measured system; confirm them as a team before the PRR.
