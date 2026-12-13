# Correctable-error drift in the hourly monitor (prediction mix not built)

Branch: caden/monitor-drift · Agent: claude · Stage: monitor · Issue: none

**Status: partly done.** Correctable-error drift is built, tested and documented. Prediction-mix drift is not built
(no held-out scores in S3).

## Changed

- `lambdas/monitor/app.py`: the default watched list now adds each level's correctable-error count
  (`ce_row_cell_number` for row, `ce_col_cell_number` for col, `ce_cell` for bank); `WATCHED_FEATURES`, when set,
  still replaces the whole list. `drift.csv` columns, metric names and the `panic-drift` alarm are unchanged.
- `tests/test_monitor.py`: tests for unshifted counts (under 0.1) and shifted counts (over 0.25) at all three
  levels, and for the override, plus `import pytest`. Lines were only added; none changed or removed.

## Not built: prediction-mix drift

`ml/train.py` computes the held-out scores (`p_test`) and keeps only summary metrics. `evaluation.json`,
`metadata.json` and `simulation/pool/<level>/sequence.csv` hold no score distribution, so there is no stable key to
compare against. No `prediction_mix` row, and no tests for it.

To unblock (RJ's lane, plus a contract line): publish the held-out scores of each **live** model version to a stable
key. The monitor role can already read `simulation/pool/*` (`infra/iam/lambda-monitor-policy.json`), so a file there
needs no IAM change. It has to be refreshed on every promotion or rollback, or the reference belongs to the wrong
model.

## Docs

- `docs/contracts.md`: the `monitoring/drift/` row now names the features (PM created `.agent-allow/contracts`).
- `sources/02-final-project/decisions-log.md`: one table row for the new drift feature.
- `docs/runbook.md`, drift detection plan (applied 2026-12-12): the correctable-error row is "Built (hourly, monitor
  Lambda)"; the weekly Evidently row now reads daily PSI, "Built (daily Evidently job, RJ)", to match
  `monitoring/evidently_report.py`; the prediction-mix row stays "Owed"; one line under the table says an alarm driven
  only by bank's `ce_cell` is weak evidence. The "Concept drift proxy" bullet below it still speaks of the
  prediction-mix PSI, which is not built.
- `docs/runbook.md` is also edited on the unmerged `caden/drills` branch (the PM's own), in "Run the failure drills",
  a different section. The `caden/light-mode` claim on it was stale (merged).

## Claim

- Claim file: `coord/claims/caden--monitor-drift.md`, written by agent with `coord.py claim` (tests mode `add`).
  Paths added later: `docs/contracts.md`, `sources/02-final-project/decisions-log.md` (agent);
  `docs/runbook.md` (the PM, so the file now says `claimed_by: person`).
- Person: commit and push the claim file on its own (`claim: correctable-error drift`) so the board shows it.

## Touched other lanes

- none (`docs/contracts.md` and `docs/runbook.md` are Caden's lane; the decisions log is in no lane)

## Checks

`PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv/bin/python scripts/check.py`: lint ok, coord lint ok, scope ok, tests ok
(265 passed). Bandit is not installed locally; CI runs it.

## Decisions

- One count per level, the part's own: row and col rows also carry the bank-wide `ce_cell`, which is not watched
  there. (ADR: none)
- Measured on 14 simulated days with no shift (not part of the test suite): no level-hour of any count went over
  0.25 (worst: bank, 0.23). Row and col catch +1 every hour. Bank (75 parts, counts up to 3167) catches x3 every hour,
  x2 in 90% of hours, and does not see +1 or +2.

## Not checked

- Nothing ran against AWS or Terraform.
- Stale "three features" comments remain in `monitoring/evidently_report.py` and `infra/10-monitoring.ps1`.

## Optional requests

- none

## Hand-test

1. After merge, RJ runs `powershell -ExecutionPolicy Bypass -File infra\terraform\tf.ps1 plan` → one in-place update,
   `module.workflows.aws_lambda_function.this["panic-monitor"]` (`source_code_hash`, `last_modified`), 0 to add,
   0 to destroy. Anything else means the account differs from main: stop and look.
2. RJ runs `tf.ps1 apply` → 1 changed.
3. `terraform.tfvars` says `paused = true`, so no new hours arrive until the first model is trained and the stack is
   unpaused (`infra\rebuild.ps1`). After that, wait for the next hourly run (minute 5, done by minute 20).
4. With `<dt>` and `<hh>` of that run (UTC):
   `aws s3 cp s3://panic-dev-data-701145280839/monitoring/drift/level=row/dt=<dt>/hour=<hh>/drift.csv -` → four rows:
   `temp`, `peak_power`, `aver_power`, `ce_row_cell_number`, PSI normally under 0.1.
5. Same for `level=col` (`ce_col_cell_number`) and `level=bank` (`ce_cell`, which can reach about 0.2 on a normal
   hour). No `prediction_mix` row is expected.
6. CloudWatch alarm `panic-drift` → stays OK on unshifted data.
