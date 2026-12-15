# Retraining starts on a schedule and on drift

- Date: 2026-12-12
- Owner: MLOps and reliability / Caden
- Status: proposed
- Stage: monitor

## Context

The XOps plan (section 3) promises retraining on a schedule and on drift. Neither existed.

## Decision

`infra/terraform/modules/retraining` adds an EventBridge Scheduler schedule (Sundays 06:00 America/Denver, off by
default) and an EventBridge rule (`panic-drift` or `panic-live-recall` enters ALARM, on by default). Each only starts
`panic-training`, through a role that can do nothing else. Both are disabled while paused.

## Why

The pipeline registers `PendingManualApproval` only, so automating the start leaves approval and deployment with a
person. A rule on the alarm state change needs no Lambda and fires once per entry into ALARM.

## Consequences

- The pipeline trains on the fixed `processed/calchas/` data. A drift-triggered run does not learn from the drifted
  telemetry until the training data changes.
- A drill that raises `panic-drift` also starts a run.
- An alarm that is already in ALARM when the rule is enabled starts nothing.
- Nothing limits the number of runs: two alarms can start two, and an alarm that flaps between OK and ALARM starts
  one on every entry.
- A failed trigger raises no PANIC alarm.
