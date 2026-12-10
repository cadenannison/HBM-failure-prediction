# ADR 0001: Drift is a PSI check in the monitor Lambda, not an Evidently job

- Date: 2026-12-08 (recording a choice made Dec 1)
- Owner: Caden (MLOps and reliability)
- Status: accepted

## Context

The build plan named an Evidently drift job, as in Lab 6. The hourly workflow already ends in a monitor Lambda that
joins scores with the truth for live precision and recall.

## Decision

Compute drift in `lambdas/monitor/app.py` as the Population Stability Index of the three watched telemetry features
(temp, peak_power, aver_power) per level and hour, against the held-out stretches the models were tested on, with 10
quantile bins. Publish the worst PSI to CloudWatch (`PANIC/Monitoring` DriftPSI) and alarm when it is over 0.25 for
three hours in a row.

## Why

- One small Lambda, no extra job or container: it runs in seconds inside the same hourly workflow, so drift is
  measured on exactly the hour that was scored.
- PSI is the standard credit-risk and ML drift statistic, easy to explain, with accepted cut-offs (0.1, 0.25).
- Evidently adds a dependency and a separate schedule for the same number on three features.

## Consequences

- We do not get Evidently's HTML reports; the PANIC dashboard and `monitoring/drift/` CSVs replace them.
- Prediction drift (the alert mix) is watched through alerts per hour on the dashboard, not a statistic.
- At fleet scale (`docs/scaling.md`) the monitor moves to Athena over the scores; the PSI method stays.
