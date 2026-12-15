# PANIC interface contracts

**Bottom line.** These are the names and shapes that one lane hands to another. Changing anything on this page breaks
someone else's code, so an agent needs a person to create `.agent-allow/contracts` first, the person tells the lanes
that use the contract (ping those owners in the team chat before merging; any teammate may review), and the change adds a
line in `sources/02-final-project/decisions-log.md`. Tests in `tests/` already pin most of these; the column
"Pinned by" says which.

## Owners

| Lane | Owner | Paths |
|---|---|---|
| Data and feature pipeline | Tom | `sim/`, `glue/`, `lambdas/sim_tick/`, `infra/featurestore/`, `infra/glue/`, IAM (Terraform on `iam-setup`) |
| Models and evaluation | RJ | `ml/train.py`, `ml/evaluate.py`, `ml/evaluation_study.py`, `ml/baseline_metrics.json`, `docs/evaluation.md` |
| MLOps and reliability | Caden | `ml/make_pipeline.py`, `infra/monitoring/`, `lambdas/monitor/`, `reliability/`, `.github/`, `docs/slo.md`, `docs/runbook.md`, `docs/contracts.md`, `docs/adr/`, agent tooling (`AGENTS.md`, `CLAUDE.md`, `.claude/`, `.codex/`, `scripts/`, `coord/README.md`, `coord/templates/`) |
| Actions, API and app | Joe | `lambdas/score_hour/`, `lambdas/decide/`, `lambdas/request_approval/`, `lambdas/api/`, `lambdas/predict/`, `statemachine/`, `app/`, `infra/dynamodb/`, `infra/terraform/modules/predict/` |
| Shared (rebuild and teardown) | Team | `infra/*.ps1`, `infra/rebuild.ps1`, `infra/teardown.ps1`, `README.md`, `requirements-dev.txt` |

`infra/*.ps1`, `infra/rebuild.ps1` and `infra/teardown.ps1` are shared: the person who adds a resource adds it to
both rebuild and teardown in the same pull request (`tests/test_ops_scripts.py` checks this).

## Data in S3 (`s3://panic-dev-data-701145280839/`)

Host account `701145280839` since Dec 10 (was `278634873542`; same layout, `decisions-log.md`, Dec 10).

Every hourly folder is `level={row|col|bank}/dt=YYYY-MM-DD/hour=HH/`. A writer finishes the data file first and the
marker last; a reader trusts a folder only once its marker exists.

| Prefix | Writer | Readers | Files and marker | Pinned by |
|---|---|---|---|---|
| `landing/telemetry/` | sim_tick (Tom) | Glue validate | `telemetry.csv` | test_sim_tick, test_data_contract |
| `simulation/truth/` | sim_tick (Tom) | monitor | `truth.csv` (ground truth, never read by scoring) | test_monitor |
| `features/` | Glue validate (Tom) | score_hour, monitor | `validated.csv`, marker `_SUCCESS` (JSON counts) | test_data_contract |
| `quarantine/` | Glue validate (Tom) | people | `rejected.csv` with a reason column | test_data_contract |
| `scores/` | score_hour (Joe) | monitor, API | `scores.csv`, marker `_SCORED` | test_scorer, test_monitor |
| `monitoring/drift/` | monitor (Caden) | dashboard, people | `drift.csv` (feature, psi, rows; features `temp`, `peak_power`, `aver_power`, and the correctable-error count `ce_row_cell_number` (row), `ce_col_cell_number` (col) or `ce_cell` (bank)), marker `_DONE` | test_monitor |
| `monitoring/live_quality/` | monitor (Caden) | `reliability/`, dashboard | `quality.csv`, marker `_DONE` | test_monitor, test_reliability |
| `ops/paused-state.json` | retired Dec 9 | none | pause state is now `paused` in `infra/terraform/environments/dev/terraform.tfvars` | test_ops_scripts |

`scores.csv` columns: `entity_id, event_time, server_id, score, threshold, alert, model_version`.

`quality.csv` columns: `level, hour, scored, tp, fp, fn, tn, failures_not_scored, onsets, warned, warning_hours,
early_warnings, shadow_version, shadow_tp, shadow_fp, shadow_fn, shadow_tn`. Hour H is graded at H+2. Shadow columns
are empty when no challenger ran that hour.

## Models and endpoints

- Registry groups: `panic-row`, `panic-col`, `panic-bank`, `panic-server`. The pipeline registers with
  `PendingManualApproval` only, after the gate (`MinLift`, default 10, and the recall floor `MinRecall`, default 0.30). Caden approves, with a reason in
  `--approval-description` (`tests/test_pipeline_contract.py`); RJ owns the evaluation report the approval reads.
- Each package's `ModelQuality` report is an `evaluation.json` with at least `lift`, `alert_threshold`,
  `average_precision`, `precision`, `precision_floor`, `meets_precision_floor`, `recall` and `recipe`.
  `reliability/promote.py` reads `alert_threshold`; `reliability/approve.py` reads the rest (`tests/test_approve.py`).
- Each package's `CustomerMetadataProperties` carry lineage: `git_commit`, `training_data`, `definition_built_utc`
  (`ml/make_pipeline.py`, `tests/test_pipeline_contract.py`).
- Live endpoints: `panic-row`, `panic-col`, `panic-bank` (serverless). Shadow: `panic-{level}-shadow`.
  Demo: `panic-bank-demo`, the live bank version for the app's `POST /predict` (`lambdas/predict/`, on with
  `demo_endpoint = true`, paused or not; request contract in `app/README.md`).
  Request: `ContentType: text/csv`, one row per line, feature columns in the order the model was trained on, no header.
  Response: one probability per row, in order, separated by commas or newlines.
- Precision floors (row and column 0.10, bank and server 0.20) live in `ml/train.py`; `reliability/` copies them and a
  test fails if the copies drift.

## Scorer settings (`panic-score-hour` environment)

`BUCKET, TABLE, STATE_MACHINE_ARN, MODEL_VERSION, ROW_THRESHOLD, COL_THRESHOLD, BANK_THRESHOLD, DEDUP_HOURS`, and
while a challenger runs `SHADOW_VERSION, SHADOW_ROW_THRESHOLD, SHADOW_COL_THRESHOLD, SHADOW_BANK_THRESHOLD`.
Lambda replaces the whole environment on every update, so change it from the full current set
(`reliability/promote.py plan` does this) and never with a partial `--environment`.

## Metrics (CloudWatch)

| Namespace | Metrics | Writer |
|---|---|---|
| `PANIC/DataQuality` | `RowsReceived, RowsValid, RowsQuarantined` (dimension `Level`) | Glue validate |
| `PANIC/Scoring` | `PartsScored, Alerts, ActionsSuppressed, OnlineStoreHits, EndpointRetries, ShadowAlerts, ShadowErrors` | score_hour (`Alerts` and `PartsScored` feed the `panic-alert-storm` alarm) |
| `PANIC/Monitoring` | `DriftPSI, TruePositives, FalsePositives, FalseNegatives, FailureOnsets, OnsetsWarned, WarningHours, EarlyWarnings, Shadow*` | monitor |

Alarms in `infra/monitoring/alarms/` read these names. Renaming a metric is a contract change: the alarm, the
dashboard and `reliability/slo_report.py` change in the same pull request.

## Workflows

- `panic-hourly` (EventBridge, `cron(5 * * * ? *)`): Simulate, CheckAndLoad, Score, Monitor. Must finish by minute 20
  (`docs/slo.md`).
- `panic-actions`: one execution per alert. Bank actions wait for a person through a task token for at most 24 hours;
  a timeout ends in `ApprovalExpired`, which is a normal outcome. Every decision is written to DynamoDB `panic-audit`
  and alerts go to SNS `panic-alerts`.

## Open requests between lanes

- Caden to Joe: an `ACTIONS_ENABLED` switch on `panic-score-hour` (default `true`; `false` scores and logs but starts
  no `panic-actions` executions), so actions can be stopped without stopping scoring. Until then the runbook stops
  actions by disabling the schedule.
- Caden to Joe: `usedforsecurity=False` on the SHA-1 call in `lambdas/score_hour/app.py`, so the CI security lint can
  drop its one skip.
