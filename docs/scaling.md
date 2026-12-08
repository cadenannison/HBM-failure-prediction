# PANIC at fleet scale

How far today's deployment goes, where it breaks, and the architecture we would run for a real AI fleet.
The numbers under "Measured" come from the live system on Dec 2, 2026. Everything under "At scale" is a design, not
something we built; the course asks us to document it, and the measurements tell us where the changes have to go.

## Measured: the system today

Every hour at minute 5, one Step Functions run (`panic-hourly`) simulates the hour that just ended, checks and loads
it, scores it, and monitors it. Today's fleet reports **375 component snapshots an hour** (150 rows, 150 columns,
75 banks).

| Stage | Service | Time per hour | Notes |
|---|---|---|---|
| Simulate the hour | Lambda `panic-sim-tick` | 2.4 s | Replays real component histories |
| Data contract and load | Glue Python shell `panic-validate-ingest` | 17 to 28 s | One Feature Store `PutRecord` per row |
| Score and act | Lambda `panic-score-hour` | 22 s average | About 18.6 s of it is three endpoint cold starts |
| Model compute | SageMaker serverless endpoints | **12 ms per call** of 150 rows | `ModelLatency` average; the model is not the cost |
| Endpoint cold start | SageMaker serverless | **6.2 s** per endpoint per hour | `ModelSetupTime`; endpoints go idle between hours |
| Monitor | Lambda `panic-monitor` | 4.6 s | Drift, live quality, early warning |
| **End to end** | Step Functions | **about 90 s** | 12 of 12 runs succeeded in the window measured |

Batch test on the v4 endpoint, one call with **10,000** real held-out snapshots (570 KB):
**2.2 s warm, 8.7 s cold**, 10,000 scores back. A request can carry up to 4 MB, about 70,000 snapshots.

**What this says:** scoring capacity is not the problem. Per-row API calls (Feature Store writes, online-store reads,
one workflow per alert) and cold starts are.

## How big a real fleet is

| Fleet | HBM stacks | Snapshots per hour (row + column + bank) | vs today |
|---|---|---|---|
| PANIC demo | n/a | 375 | 1x |
| The Calchas fleet (19 data centers) | not published | about **240,000** | about 650x |
| Next-generation cluster (Colossus-class) | about 1.3 million | about **2.4 million** (assumed 10x Calchas) | about 6,500x |

How we got 240,000: the full Calchas collection behind the paper is about 460 million error events over two years,
about 630,000 a day. In the public sample, 20,391 events became 62,930 snapshots per level, about 3.1 snapshots per
event. 630,000 x 3.1 / 24 hours = about 81,000 snapshots per level per hour, so about 240,000 across row, column and
bank. Only components with recent errors get a snapshot, which is why this is far smaller than "every row of every
chip". The 10x for the next-generation cluster is an assumption (more stacks, denser HBM3E), not a measurement.

Data volume stays small even then: a snapshot is about 140 bytes, so 240,000 an hour is about 34 MB an hour
(under 10 KB/s), and 2.4 million is about 0.1 MB/s. A single Kinesis shard takes 1 MB/s.

## Where today's design breaks

Straight-line projection of the measured numbers, same architecture:

| Component | Today (375/h) | At 240,000/h | At 2.4 million/h | Verdict |
|---|---|---|---|---|
| Glue Python shell, one `PutRecord` per row | 21 s | about **3.7 hours** | about 37 hours | **Breaks first.** Cannot finish an hour inside the hour. |
| Scoring Lambda, online-store reads (`BatchGetRecord`, 100 IDs a call) | under 1 s | about 1 to 2 min | about 15 min | Hits the 15-minute Lambda limit |
| Model compute (batched) | 12 ms | about 20 s | about 3 min | Fine |
| Serverless cold starts | 18.6 s | 18.6 s | 18.6 s | Fixed, and small against a 15-minute scoring deadline |
| One Standard Step Functions run per action | a few | about 300 an hour after dedup | about 3,000 an hour | Works, but expensive; humans cannot approve this many banks |
| Bank approvals by email | about 0 to 2 an hour | about 100 an hour | about 1,000 an hour | **Breaks on people, not machines** |
| API `/summary` (DynamoDB scan, S3 listing) | instant | slow | unusable | Needs precomputed aggregates |
| Streamlit on a laptop, one operator | fine | n/a | n/a | Needs hosting and sign-in |

The 300 actions an hour assume an alert rate of about 0.5% and the 24-hour dedup we already run; both are estimates.

## At scale: the architecture we would run

```mermaid
flowchart LR
  subgraph Fleet
    A[GPU servers<br/>BMC / driver agents] -->|error snapshots| K[Kinesis Data Streams<br/>sharded by data center]
  end
  K --> F[Firehose -> S3 Parquet<br/>level/dt/hour]
  F --> G[Glue Spark job<br/>data contract as Glue Data Quality rules]
  G -->|valid| P[(S3 validated Parquet)]
  G -->|bad rows| Q[(quarantine)]
  G -->|batch ingest| FS[(Feature Store<br/>offline: all, online: latest)]
  P --> M[Step Functions Distributed Map<br/>shards of 20,000 rows]
  M --> L[Scoring Lambdas, parallel]
  L --> E[Serverless endpoints<br/>MaxConcurrency per level]
  L --> S[(scores Parquet)]
  L -->|alerts| SQS[SQS]
  SQS --> D[Dedup Lambda<br/>DynamoDB conditional write]
  D -->|rows, columns| X[Express workflows<br/>auto-actions]
  D -->|banks, grouped by server| H[Standard workflow<br/>human approval]
  S --> MON[Monitor: Athena over scores + truth]
  H --> UI[Operator app on App Runner<br/>Cognito sign-in]
```

What changes, and why:

1. **Ingest through Kinesis, land Parquet.** Real telemetry would come from agents on each server, not hourly file
   drops. One or two shards cover even 2.4 million snapshots an hour; Firehose writes partitioned Parquet for the
   batch steps. The hourly cadence stays: the Calchas labels are "fails within the next hour".
2. **Data contract on Glue Spark, as Glue Data Quality rules.** The same checks as `glue/validate_and_ingest.py`
   (schema, finite numbers, whole-number counts, ranges, duplicates), but vectorized over the hour's Parquet with
   autoscaling workers. 240,000 rows is seconds of work for a couple of workers.
3. **Batch Feature Store ingestion.** The per-row `PutRecord` loop is the first thing to break. Load the offline
   store in one Spark job; keep the online store for the latest record per component, which the API and any
   real-time lookups need, and stop reading it back for batch scoring (score straight from the validated Parquet).
4. **Shard the scoring.** A Step Functions Distributed Map fans the hour out to parallel Lambdas, about 20,000 rows
   each (well under the 4 MB request limit). Each shard is a few seconds of endpoint time, so the hour's scoring
   finishes in about a minute at either scale.
5. **Keep serverless endpoints; raise their concurrency.** We expected to need always-on endpoints at scale, but
   the prices say otherwise for hourly batches: all three levels at 240,000 snapshots an hour need under a minute of
   endpoint compute an hour, about $2 a month serverless, against about $450 a month for three always-on
   ml.c5.xlarge instances (see [cost.md](cost.md)). The 6.2 s cold start is small next to a 15-minute scoring
   deadline. Always-on (or provisioned-concurrency) endpoints only pay off if scoring moves from hourly batches to
   per-event streaming. Same model artifact, same registry version either way.
6. **Actions through a queue.** Alerts go to SQS; a dedup Lambda makes a conditional write per component in
   DynamoDB ("open action exists" fails the write) instead of a query, so duplicates cost nothing. Automatic row and
   column actions run as Express workflows (cheaper, high volume); only human approvals stay Standard, because they
   wait up to 24 hours.
7. **People are the real limit, so approvals change shape.** About 100 bank approvals an hour is not a job for
   email. Group them by server ("approve all 6 risky banks on server X", or drain the server instead), route them
   through on-call tooling, and once the shadow and live numbers show a bank model keeps its precision promise,
   move the most confident band to automatic isolation with a human audit afterwards.
8. **Monitoring on Athena.** Grading joins scores with truth per hour; at scale that is a SQL query over the
   partitioned Parquet rather than a Lambda reading CSVs. The CloudWatch metrics stay per level, so their count and
   cost do not grow with the fleet.
9. **Operator app hosted, with sign-in.** Streamlit on App Runner (or ECS Fargate) behind Cognito single sign-on;
   the API keeps IAM or moves to a Cognito authorizer; `/summary` reads aggregates kept up to date from a DynamoDB
   stream instead of scanning.
10. **One stack per region or cluster.** Infrastructure as code (the `infra/` scripts become CDK or Terraform), one
    deployment per region, models promoted from a shared registry account.

## What stays the same

- The models, the registry gate (lift of at least 10x) and the precision promises per action tier.
- The shadow-then-promote rollout, with one-step rollback to the previous endpoint config.
- The data contract's rules, the drift and live-quality measures, and the alarms.
- The audit log: every action, who approved it and why.

## Cost at scale

See [cost.md](cost.md) for today's actual spend and the projected monthly cost of each scenario.
