# PANIC architecture

**Bottom line.** Every hour, PANIC takes the error snapshot of every HBM row, column and bank that reported, checks
it against a data contract and scores it with that level's XGBoost model on a serverless SageMaker endpoint. Then it
acts on the risky parts: rows and columns are retired automatically, and a bank waits for a person to approve.
Everything runs serverless in one AWS account (`701145280839`, us-east-1), Terraform builds all of it from an empty
account, and it costs about **$21 a month** at demo scale.

![PANIC architecture, as built](architecture.png)

The picture's source is [`architecture.svg`](architecture.svg), which you can edit in any SVG editor.
`architecture.png` is the same picture, for slides.

## From an error to an action: one hourly run

At minute 5 of every hour, EventBridge Scheduler starts the Step Functions workflow `panic-hourly`, which runs four
steps:

1. **Simulate the fleet** (Lambda `panic-sim-tick`). There is no live data center, so the fleet replays real Calchas
   component histories that the models never trained on, one hour of each per real hour. Each hour, 150 rows, 150
   columns and 75 banks report.
   - A part's error counts build up before a failure the way the real part's did, so failures arrive at the real rate.
   - It writes `landing/telemetry/`, plus the truth to `simulation/truth/`, which scoring never reads.
   - A few rows are corrupted on purpose, so the data contract has something to catch.
2. **Check and load** (Glue job `panic-validate-ingest`). This step enforces the data contract: the schema, finite
   numbers, whole-number counts, value ranges, and one record per part per hour.
   - Valid rows go to `features/` and to the Feature Store groups' online and offline stores.
   - Bad rows go to `quarantine/` with the reason.
   - The job fails if too many rows are bad, so bad data is never silent.
3. **Score** (Lambda `panic-score-hour`). It reads each part's latest features from the online store and sends each
   level's parts to that level's endpoint in one call: `panic-row`, `panic-col` or `panic-bank`.
   - Every score is written to `scores/`.
   - Every part at or above its level's alert threshold starts one `panic-actions` run, unless the part was already
     actioned in the last 24 hours.
   - A challenger model in shadow scores the same hour on `panic-<level>-shadow` and never acts.
4. **Monitor** (Lambda `panic-monitor`). It publishes `PANIC/Monitoring` metrics for the alarms.
   - **Drift:** the PSI of the watched features against the held-out test data.
   - **Live quality:** two hours later, once the truth is known, the true positives, false positives and misses at the
     threshold, and how many hours of warning each failure got.

The Step Functions workflow `panic-actions` then routes each risky part by level:

| Level | Action | Who decides |
|---|---|---|
| Row | Retire the row | Automatic |
| Column | Take its pages offline | Automatic |
| Bank | `panic-request-approval` records the request and emails on-call through SNS `panic-alerts`. The workflow waits up to 24 hours on a task token. | A person, through `POST /decisions` |

If the person approves, the bank is isolated. If they reject it, or nobody answers within 24 hours, the bank is kept.

- **Audit:** every outcome is written to the DynamoDB table `panic-audit`, with who decided and why.
- **Approver identity:** the approver is recorded as the IAM identity that signed the request, so nobody can approve
  under someone else's name.
- **Unique service:** this human-in-the-loop wait, a Step Functions task token, is PANIC's unique service.

## From code to a live model

1. **Training data:** the Calchas tables in `s3://panic-dev-data-701145280839/processed/calchas/`.
2. **Training pipeline:** `panic-training` (SageMaker Pipelines) runs the same steps for each level:
   - **Train:** XGBoost on a spot instance, with monotone constraints, so more errors never lower a part's risk score.
   - **Evaluate:** on held-out failure episodes.
   - **Check:** lift of at least 10 and recall of at least 0.30.
   - **Register:** as `PendingManualApproval`, in the groups `panic-row`, `panic-col`, `panic-bank` and `panic-server`.
   - Every training run logs to the MLflow App `panic-mlflow`.
3. **Starting a run.** Two ways:
   - `infra\train.ps1` from a laptop.
   - A push to `main` that changes model code. That runs CodePipeline `panic-cicd`: CodeBuild `panic-ci` runs the
     tests, starts `panic-training`, and runs the pytest model gates (`tests/gates/`) on what was trained. If anything
     fails, it rejects what it registered. Otherwise the pipeline waits at a ManualApproval stage.
4. **Going live.** A person approves the version with `reliability/approve.py`, then sets `live_model_version` and
   its thresholds in `terraform.tfvars` and applies.
   - **Shadow:** to try a challenger first, set `shadow_model_version`.
   - **Roll back:** put the old version number back. Its endpoint config is kept, so this is a one-line change.

## How people use it

- **Operators** use the Streamlit dashboard (`app/dashboard.py`) through the API.
  - `GET /summary`, `/alerts` and `/scores` show the fleet.
  - `POST /decisions` approves or rejects a waiting bank.
- **The demo app** (`app/app.py`, the Flask fleet simulator) scores one bank snapshot with `POST /predict`.
  - It runs on its own endpoint, `panic-bank-demo`, which serves the live bank model even while the hourly fleet is
    paused.
  - It creates no actions and no audit records.
- **Signing:** every API route needs an IAM SigV4-signed request. Unsigned callers get 403.

## How we watch it

| Signal | Service | Fires when |
|---|---|---|
| `panic-hourly-failed`, `panic-hourly-missed`, `panic-hourly-slow` | CloudWatch alarms on Step Functions | A run fails, no run succeeds for two hours, or a run takes over 15 minutes (normal is about 90 s) |
| `panic-data-quality` | CloudWatch alarm on `PANIC/DataQuality` | Over 5% of an hour's rows break the data contract |
| `panic-drift` | CloudWatch alarm on `PANIC/Monitoring` | Feature PSI is over 0.25 for three hours in a row |
| `panic-live-recall` | CloudWatch alarm on `PANIC/Monitoring` | The models catch fewer than half of the real failures over a day |
| `panic-alert-storm` | CloudWatch alarm on `PANIC/Scoring` | Over 10% of the parts scored in an hour raise an alert |
| `panic-actions-failed` | CloudWatch alarm on Step Functions | An action workflow fails |
| `panic-ci-build-failure` | CloudWatch alarm on CodeBuild | A `panic-ci` build fails |
| Evidently report | EventBridge Scheduler and a SageMaker Processing job, daily at 06:30 UTC | It runs daily, comparing every feature against the test data and saving an HTML report to S3 |
| `panic-monthly` | AWS Budgets | Actual spend passes 80% of $25 in a month, or the forecast passes $25 |

- **Notifications:** every alarm emails through `panic-alerts`.
- **Dashboard:** the CloudWatch dashboard `PANIC` charts all of it.
- **Response:** what to do when each alarm fires is in [runbook.md](runbook.md). The targets behind the alarms are in
  [slo.md](slo.md).
- **Verification:** `python scripts/verify.py --expect running` checks that every piece exists and is healthy, and
  saves PASS/FAIL evidence ([evidence/](evidence/)).

## Security

- **IAM:** one role per component, each with one least-privilege policy. The policies are the JSON files in
  `infra/iam/`, so Terraform and the tests read the same source.
- **Storage:** the data bucket is versioned, encrypted, and has public access blocked. Terraform state lives in its
  own bucket.
- **No VPC, on purpose:** every component is a managed serverless service reached over AWS's network with IAM, so
  nothing would run inside a VPC, and a NAT gateway alone costs about $32 a month. With real fleet data, the next step
  is a VPC with PrivateLink endpoints.
- **More detail:** threats (STRIDE), data classification and privacy are in
  [security-assessment.md](security-assessment.md).

## Why it is built this way

- **Serverless endpoints, not always-on.** An hourly batch needs under a minute of model compute. The 6.2 s cold start
  per endpoint is small against a 15-minute deadline. At a Calchas-sized fleet, serverless costs about $2 a month,
  against about $450 a month for three always-on ml.c5.xlarge instances ([cost.md](cost.md)).
- **Hourly batches, not streaming.** The labels are "fails within the next hour", so with these features per-event
  scoring would not give more warning.
- **Automatic for cheap actions, a person for expensive ones.** Retiring a row or a column's pages costs almost
  nothing, so it is automatic when at least 1 alert in 10 is real. Isolating a bank costs real capacity, so the bank
  threshold promises at least 1 real alert in 5, and a person approves each one.
- **Thresholds come from that action policy, not from F1.** See [evaluation.md](evaluation.md), section 4.
- **Everything is Terraform.** One command rebuilds the system from an empty account, and pausing keeps all the data
  ([infra/terraform/README.md](../infra/terraform/README.md)).

## Scaling projection

The full projection, the at-scale design and its diagram are in [scaling.md](scaling.md). Costs are in
[cost.md](cost.md).

| | Today | Calchas-sized fleet (19 data centers) | Next-generation cluster |
|---|---|---|---|
| Part snapshots an hour | 375 | About 240,000 (650x) | About 2.4 million (6,500x) |
| Model compute an hour | 12 ms per call | About 20 s | About 3 min |
| What breaks first | Nothing | The Glue job's one `PutRecord` per row: about 3.7 hours of work for every hour of data | The same, plus the 15-minute Lambda limit on online-store reads |
| What breaks on people | Nothing | About 100 bank approvals an hour | About 1,000 an hour |
| Cost a month | About $21 | About $125 | About $640 |

The at-scale design changes six things:

1. Ingest through Kinesis, with Firehose landing partitioned Parquet.
2. Run the data contract as Glue Data Quality rules on Spark.
3. Batch-load the Feature Store.
4. Shard scoring with a Step Functions Distributed Map.
5. Send alerts through SQS, with a conditional-write dedup.
6. Group bank approvals by server.

The models, the registry gate, the precision promises, shadow and rollback, the alarms and the audit log stay the
same.

## Where each piece lives

| Piece | AWS service | Name | Code | Terraform module |
|---|---|---|---|---|
| Data and audit log | S3, DynamoDB | `panic-dev-data-701145280839`, `panic-audit` | | `storage` |
| Roles | IAM | one `panic-*` role per component | `infra/iam/*.json` | `iam` |
| Data contract | Glue (Python shell) | `panic-validate-ingest` | `glue/validate_and_ingest.py` | `data` |
| Features | SageMaker Feature Store | `panic-row-features`, `panic-col-features`, `panic-bank-features` | `infra/featurestore/` | `data` |
| Training | SageMaker Pipelines | `panic-training` | `ml/train.py`, `ml/evaluate.py`, `ml/make_pipeline.py` | `ml` |
| Experiment tracking | SageMaker MLflow App | `panic-mlflow` | `ml/tracking.py` | `ml` |
| Registry | SageMaker Model Registry | `panic-row`, `panic-col`, `panic-bank`, `panic-server` | `reliability/approve.py` | `ml` |
| Serving | SageMaker serverless endpoints | `panic-row`, `panic-col`, `panic-bank`, `panic-<level>-shadow`, `panic-bank-demo` | | `ml` |
| Hourly run | EventBridge Scheduler, Step Functions, Lambda | `panic-hourly`, `panic-sim-tick`, `panic-score-hour`, `panic-monitor` | `statemachine/panic-hourly.asl.json`, `lambdas/` | `workflows` |
| Actions | Step Functions, Lambda, SNS | `panic-actions`, `panic-request-approval`, `panic-decide`, `panic-alerts` | `statemachine/panic-actions.asl.json`, `lambdas/` | `workflows`, `monitoring` |
| API | API Gateway (HTTP), Lambda | `panic-api`, `panic-predict` | `lambdas/api/`, `lambdas/decide/`, `lambdas/predict/` | `api`, `workflows`, `predict` |
| Monitoring | CloudWatch, Evidently on SageMaker Processing, Budgets | dashboard `PANIC`, 8 alarms, `panic-drift-report`, `panic-monthly` | `infra/monitoring/`, `monitoring/evidently_report.py` | `monitoring` |
| CI/CD | CodePipeline, CodeBuild, CodeConnections (and GitHub Actions for CI) | `panic-cicd`, `panic-ci`, `panic-github` | `pipeline.yaml`, `buildspec.yml`, `tests/gates/`, `.github/workflows/ci.yml` | `cicd` |
| Apps | Run locally (the demo app can deploy to Vercel) | operator dashboard, fleet demo | `app/` | |
