# ADR 0002: Training reads the Calchas tables, checked by a Prep step, not the Feature Store offline store

- Date: 2026-12-10
- Owner: Caden (MLOps and reliability)
- Status: proposed
- Stage: prepare

## Context

The architecture picture and the team plan say the training pipeline reads the Feature Store. The offline store holds
what the hourly simulator wrote (`sim/`, `glue/validate_and_ingest.py`, `infra/featurestore/`): telemetry replayed
from a pool for a simulated fleet. Training uses the four real Calchas tables in
`s3://panic-dev-data-701145280839/processed/calchas/`, which Terraform uploads from the repository
(`infra/terraform/modules/data/main.tf`). Until now nothing in the pipeline checked a table before training on it.

## Decision

Keep training on the Calchas tables. Each level gets a `Prep{Level}` Processing step (`ml/prep.py`) before
`Train{Level}`. It fails the run unless the columns are the expected ones in order, every feature value is a number,
every label is 0 or 1 and there is at least one failure. Train reads Prep's byte-for-byte copy, and `prep.json` (row
count, failure count, columns, SHA-256 of the input) is attached to the registered version as `ModelDataQuality`.

## Why

- The offline store has no new evidence about failures: its rows are replays of a pool, so training on it would learn
  the simulator, and held-out scores on it would not say how the model does on real hardware.
- The v4 split (`ml/train.py`) relies on the order of rows in the Calchas files to keep a failure episode on one side.
  An offline store query would need an explicit component and time order to keep that guarantee.
- A check inside the pipeline covers the data preparation stage without changing what is trained on, so versions stay
  comparable with the champion and the baseline (`ml/baseline_metrics.json`).

## What would make us switch

All of these, together:

1. The offline store holds telemetry from real hardware, not the simulator.
2. Each row can be joined to a confirmed failure label that arrived after the row's event time (point-in-time
   correct, so no leak).
3. It holds enough failure episodes per level for the held-out test to be stable, at least as many as Calchas.
4. The training query orders rows by component and time, so the episode-safe split still holds.

Prep would then read the query result instead of the CSV and run the same checks.

## Consequences

- A bad upload to `processed/calchas/` stops the run at Prep instead of producing a model.
- `prep.json` shows which exact file a version was trained from; the registry's `training_data` stays the S3 folder.
- The expected columns are written in `ml/prep.py`. A deliberate schema change updates them there (`tests/test_prep.py`
  fails if they stop matching the committed tables).
- Each run adds four short processing jobs.
- The Feature Store still serves the hourly pipeline; it is not a training source.
