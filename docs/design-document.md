# PANIC technical design document

**PANIC: Predictive Anomaly Notification for Interposer Components**

BYU CS 401R, Engineering the AI Enterprise, Fall 2026. December 16, 2026.
RJ Gammoh (lead and ML), Tom Esplin (data and platform), Caden Annison (MLOps and reliability), Joe Gerard (app and
business).

## Executive summary

PANIC predicts which high-bandwidth memory (HBM) in an AI training cluster is about to fail, and takes the cheapest
action that removes the risk before the failure stops a training job.

- **The customer** is a company that trains large models on its own GPU cluster. During 54 days of Meta's Llama 3 405B
  training, 72 of 419 unexpected interruptions came from HBM [1]. At 16,384 GPUs and $4 per GPU-hour, each hour lost
  costs $65,536.
- **The system** runs on AWS today, against a simulated fleet. Every hour it checks incoming memory telemetry, scores
  each reporting row, column and bank, and acts: rows and columns automatically, banks only after a person approves.
- **The results.** On failures the models never saw, they catch about 60% of row and column failures and 35% of bank
  failures, and at least 1 alert in 5 is real. A fourth model, for whole servers, did not pass our quality gate and is
  blocked.
- **The value** is modeled at $1.2M to $2.0M per Llama-scale training run, if a crash costs one hour of cluster time.
  The system costs about $20 a month at demo size and an estimated $125 to $640 a month at fleet size.
- **The recommendation** is to run PANIC in shadow mode on a real fleet, acting on nothing, before it touches hardware.
  The training data is HBM2 from one operator. Nothing here proves the models transfer to another fleet.

Each of the eight design layers below opens with a status line:

- **Running:** deployed in AWS, with evidence that it did its job.
- **Built:** code or infrastructure exists, but nothing shows it working end to end yet.
- **Design only:** documented, not implemented.

Some older files in `docs/design/` were written on December 14 and list items as open that have since run. Where they
disagree with this document, this one is newer.

## The decision that ties the layers together

Not every warning deserves the same response. Retiring one memory row costs almost nothing. Isolating a bank costs real
capacity. Draining a server interrupts work. So each warning goes to the cheapest fix for its level, and that choice
sets the requirements for every other layer.

| | Row | Column | Bank | Server |
|---|---|---|---|---|
| **Action** | Retire the row | Take its pages offline | Isolate the bank | Drain the server |
| **Who decides** | Automatic | Automatic | A person, within 24 hours | Not offered: model blocked |
| **Precision the model must keep** | 1 alert in 10 is real | 1 in 10 | 1 in 5 | 1 in 5 (not reached) |
| **Alert threshold in use** | 0.96 | 0.95 | 0.98 | None |

How that one table reaches the rest of the design:

- **Models:** thresholds are picked to keep these precision promises, not to maximize F1.
- **XOps and deployment:** a version that misses its level's promise cannot be approved or promoted.
- **Operations:** the same floors are the model-quality objective, and falling below one freezes promotions.
- **Economics:** 1 in 10 is the breakeven point. Below it, acting costs more than it saves.
- **Governance:** the more an action costs, the more human control it gets.

PANIC records actions and does not control physical hardware. Connecting it to real memory-repair and scheduling tools
is part of a production rollout.

## Layer 1: Platform architecture

**Status: Running.** Evidence: [verify output](evidence/final-verify-running.txt), [architecture](architecture.md).

![PANIC architecture](architecture.png)

Everything runs in one AWS account in us-east-1, and Terraform builds it from an empty account.

| Job | Service |
|---|---|
| Schedule and coordinate | EventBridge Scheduler, Step Functions |
| Check and load data | Glue, S3 |
| Store features | SageMaker Feature Store |
| Train and track | SageMaker Pipelines, Model Registry, MLflow App |
| Score | SageMaker serverless endpoints, Lambda |
| Ask a person and record the answer | Step Functions task tokens, SNS, DynamoDB |
| Serve people and the demo app | API Gateway, Lambda |
| Watch | CloudWatch, Evidently on SageMaker Processing, AWS Budgets |
| Ship changes | CodePipeline, CodeBuild, GitHub Actions |

**Main choices**

- **Serverless endpoints, not always-on.** Scoring needs under a minute of model time an hour. Three always-on
  instances would cost about $450 a month, against about $2 serverless for a fleet the size of Calchas's.
- **Hourly batches, not streaming.** The labels mean "fails within the next hour", so scoring every event would not
  buy more warning with these features.
- **No VPC.** Every component is a managed service reached through IAM, so nothing would run inside one. With real
  fleet data, the next step is a VPC with PrivateLink endpoints.
- **Beyond the labs:** a Step Functions workflow that pauses on a task token until a person answers, for up to 24
  hours.

**Security.** Each component has its own least-privilege role, every API call must be signed with an AWS identity, and
the data bucket is private, encrypted and versioned. The STRIDE threat model, data classification and privacy review
are in [security-assessment.md](security-assessment.md).

**Scaling.** The demo scores 375 snapshots an hour. This is what changes as the fleet grows:

| | Today | Calchas-sized fleet | Next-generation cluster |
|---|---|---|---|
| Snapshots an hour | 375 | About 240,000 | About 2.4 million |
| What breaks first | Nothing | Glue writes one feature row at a time, so an hour of data takes about 3.7 hours | The same, plus Lambda's 15-minute limit |
| Bank approvals an hour | 0 to 2 | About 100 | About 1,000 |
| AWS cost a month | About $20 | About $125 | About $640 |

Model capacity is not the limit: one call scored 10,000 snapshots in 2.2 seconds. Per-row writes and human approvals
are. The fleet-scale design uses Kinesis for ingest, Spark for the data checks, batch feature loading, parallel
scoring, a queue for alerts, and approvals grouped by server. It is **design only**, in [scaling.md](scaling.md).

## Layer 2: Data and feature pipeline

**Status: Running.** Evidence: [quarantine](../screenshots/07b-s3-quarantine-rejected.png),
[feature record](../screenshots/08-feature-store-row.png), [contracts](contracts.md).

**Source.** The public Calchas dataset [2]: 20,391 real HBM error events from 50 servers in 8 data centers, April 2022
to February 2024. It has 10,470 correctable errors (CE), 9,587 uncorrectable errors found by background scrubbing
(UEO), and 334 uncorrectable errors that need action (UER). We train on its four prepared tables:

| Level | Rows | Failures | Failure rate | Model features |
|---|---|---|---|---|
| Row | 62,930 | 193 | 0.31% | 22 |
| Column | 62,930 | 248 | 0.39% | 22 |
| Bank | 62,930 | 427 | 0.68% | 17 |
| Server | 105,826 | 543 | 0.51% | 39 |

Features are temperature, peak and average power, and counts of each error type by row, column and cell.

**What the raw data says.** The usual story is that small errors build up before a big one. Here that is mostly not
true. Of the 59 banks that logged a UER, 48 never logged a correctable error at all, while 49 logged another UER at a
later time. The strong signal is that memory which has already failed tends to fail again.

**The hourly flow**

1. **Simulate.** There is no live data center, so a Lambda replays real component histories that the models never
   trained on, and corrupts about 1% of rows on purpose.
2. **Check.** A Glue job enforces the data contract: the right columns, finite numbers, whole-number counts, allowed
   ranges, and one record per part per hour.
3. **Split.** Good rows go to the Feature Store. Bad rows go to quarantine with the reason. If more than 20% of an
   hour is bad, the job fails instead of scoring it.
4. **Alarm.** Over 5% bad rows in an hour raises `panic-data-quality`.

Training gets the same care: the pipeline cleans and validates the tables and records a hash of them before any model
trains. That step removes one server row with an impossible temperature.

**Limitation.** Training reads the Calchas tables, not the Feature Store, so a retrain does not learn from new
telemetry yet.

## Layer 3: Model development

**Status: Running.** Evidence: [evaluation.md](evaluation.md), [leak audit](evidence/final-leak-audit.txt),
[all versions](previous-model-data/summary.md).

**Approach.** One XGBoost classifier per level, kept shallow (depth 3) and regularized because failures are rare. We
add one domain rule, a monotone constraint: more errors can never lower a part's risk score.

**Testing without fooling ourselves.** Two things make HBM models look better than they are, and we hit both:

- **Leaked failures.** One failure spans several neighboring hours. A random split puts some of those hours in
  training and the rest in the test. It inflated our own third version, so we now hold out whole stretches of data.
- **Thinned tests.** The Calchas paper tests on 20 healthy parts per failure. A real fleet has far more, so the same
  method raises many more false alarms. We reproduced the paper's method, then scored it at the real ratio:

| F1 score | Paper reports | Same method, real ratio |
|---|---|---|
| Row | 0.78 | 0.23 |
| Column | 0.79 | 0.26 |
| Bank | 0.70 | 0.27 |
| Server | 0.42 | 0.09 |

**Results on held-out failures (version 1, live now)**

| Level | Lift over chance | Precision | Recall | Lift across 5 other splits | Outcome |
|---|---|---|---|---|---|
| Row | 167x | 26% | 64% | 28x to 173x | Approved |
| Column | 126x | 14% | 70% | 38x to 94x | Approved |
| Bank | 78x | 33% | 39% | 17x to 38x | Approved |
| Server | About 5x | 4% | 43% | Not run | Blocked: the gate needs 10x |

The single split above is favorable for columns and banks. Averaged over five random splits, precision and recall are
20% and 59% for rows, 24% and 61% for columns, and 26% and 35% for banks. The business case starts from those averages
and rounds them down.

**Results in the running system.** The hourly fleet replays held-out failures, and each hour is graded two hours later.
Across 61 graded hours:

| Level | Snapshots scored | Failing snapshots flagged | Real alerts | Precision | Recall |
|---|---|---|---|---|---|
| Row | 9,040 | 8 of 12 | 8 of 19 | 42% | 67% |
| Column | 9,041 | 15 of 18 | 15 of 73 | 21% | 83% |
| Bank | 4,522 | 6 of 15 | 6 of 12 | 50% | 40% |

A failing snapshot is one part in one hour, so a failure that lasts several hours counts several times. Counted once
each, there were 23 new failures, and 16 were flagged in the hour they began or in the 24 hours before. Every level
kept its precision promise. These counts are small and the fleet is simulated, so they show the system working, not how
it would perform on a real one.

**What the models are good at.** Mostly, catching memory that has already failed once. Failures with a pattern the
model has not seen are mostly missed: on test rows with no identical row in training, recall falls to between 5% and
25%.

## Layer 4: XOps plan

**Status: Running**, except MLflow tracking, which is **Built**. Evidence:
[pipeline run](../screenshots/12b-codepipeline-executions.png),
[build log](evidence/final-cicd-run.txt), [training steps](../screenshots/09-panic-training-steps.png).

**Path to production.** A model passes three automated checks and one person:

1. **Tests.** Every push and pull request runs linting, security checks, a secret scan and the test suite (696 tests
   pass today).
2. **Training gate.** The pipeline cleans, validates, trains and evaluates. A version is registered only with a lift
   of at least 10 and a recall of at least 30%.
3. **Model gate.** 22 more checks run on the trained model: promotion rules, no regression against the live version,
   valid probabilities, and the monotone rule. If the build fails, everything it registered is rejected.
4. **Approval.** Caden reviews the evidence that `reliability/approve.py` prints, and approves or declines.

The full path ran on December 14 in 20 minutes.

**Retraining.** It starts in four ways: a push that changes model code, a manual run, a weekly schedule (off), or an
alarm for drift or low live recall. The alarm path worked unattended on December 16:

| Time (Mountain) | Event |
|---|---|
| 8:08:31 am | `panic-live-recall` goes into alarm |
| 8:08:32 am | The training pipeline starts |
| 8:27 am | Version 4 of the row, column and bank models is registered, waiting for approval |

No machine can finish that loop alone: versions 2, 3 and 4 are still waiting for a person, and version 1 is still live.

**Lineage.** Each version stores its code commit and training data location. The approval check fails a version built
from uncommitted code.

**Open**

- **MLflow.** The AWS tracking server exists and the training code logs to it, but no pipeline runs have appeared in
  it. The same code logs all four models when run locally ([screenshot](../screenshots/11-mlflow-runs-local.png)). We
  suspect a missing permission and have not confirmed it.
- **CI.** The most recent AWS build, on December 15, failed. It needs a green rerun.

## Layer 5: Deployment strategy

**Status: Running** for live endpoints. **Built** for shadow, promotion and rollback. **Design only** for the canary.
Evidence: [endpoints](../screenshots/14-sagemaker-endpoints.png), [runbook](runbook.md).

**What is live.** Version 1 of the row, column and bank models, each on its own serverless endpoint, scored in hourly
batches. A fourth endpoint handles bank scoring for the demo app.

**How a new version rolls out**

| Stage | What happens | Moves on when |
|---|---|---|
| Shadow | Scores the same hours as the live model and never acts | 24 graded hours, 5 real failures, precision at its floor, recall of 30%, no errors |
| Advisory | Operators see its warnings, with no automatic action | Operators agree with the warnings for an agreed period |
| Canary | Acts on 1% of the fleet, then 10%, then all of it | Live precision stays above the floor at each step |
| Full | Connects to the job scheduler | Standing operation |

`reliability/promote.py` enforces the shadow gate, and writes the rollback steps before anything changes. Advisory and
canary need a real fleet, and their exit rules are proposals.

**Rollback.** Put the previous version number back in `terraform.tfvars` and apply. The target is under 10 minutes. An
alert storm, where over 10% of parts alert in an hour, is the trigger. We have not practiced a rollback in this account.

**The demo app.** A Flask app on Vercel calls the PANIC API on AWS. `POST /predict` scores a memory part on the live
model. `POST /demo/actions` starts the real approval workflow. The operator dashboard reads `/summary`, `/alerts` and
`/scores`, and approves or rejects through `/decisions`.

**Open.** The demo action route is on in AWS, but the committed `terraform.tfvars` has it off. After grading, turn the
route off so the file and the account match again.

## Layer 6: Operating model, monitoring and reliability

**Status: Running** for monitoring and alarms. **Built** for failure drills. Evidence:
[dashboard](../screenshots/15-cloudwatch-dashboard.png), [alarms](../screenshots/16-cloudwatch-alarms.png),
[drift report](../screenshots/19-evidently-report.png), [slo.md](slo.md).

| Objective | Target | Measured so far |
|---|---|---|
| Freshness | 99% of hours scored within 15 minutes | All 57 hourly runs since December 14 succeeded. Median 93 seconds, slowest 184 |
| Data quality | 99% of hours with at most 5% bad rows | The alarm has not fired |
| Action reliability | 99.5% of action workflows finish | 59 of 61 finished, 2 still in progress, none failed |
| Model quality | Precision at its floor, recall of at least 50% | Precision holds on all levels. Bank recall is 40%, below target |

The targets cover 30 days and we have measured just over two, so this is an early reading. The bank miss still counts:
under our own rule, it freezes promotions. Bank recall averaged only 35% in offline tests, so either that model has to
improve or the team has to set banks a lower target.

**What we watch.** Nine alarms cover missed, failed and slow runs, bad data, drift, low recall, alert storms, failed
actions and failed builds. Each one emails the team and has a runbook entry. Drift is checked two ways: every hour on
key features, and daily on all of them with Evidently. The saved daily report found no drift in any of 22 features.

**When PANIC is wrong or down.** The hardware's own error correction and sparing keep working exactly as they did
before. PANIC only adds warning, so the safe response is to stop acting and keep recording.

**Open**

- No failure drill, rollback drill or load test has been run.
- Actions cannot be switched off without also stopping scoring.
- The team has no pager. Email stands in for one.

## Layer 7: Economic justification

**Status:** demo costs are **estimated** from measured usage and list prices, fleet costs are **projected**, and value
is **modeled**. Evidence:
[cost.md](cost.md), [cost-model.csv](cost-model.csv), [value-scorecard.md](value-scorecard.md).

**What it costs**

| | Per month |
|---|---|
| Demo, AWS | About $20, mostly monitoring metrics |
| Demo, AWS plus two staff hours | About $180 |
| Calchas-sized fleet, AWS | About $125 expected, $710 as a cautious budget |
| Next-generation cluster, AWS | About $640 expected, $4,380 as a cautious budget |

Building and running the project has used about $1 of AWS so far, before credits.

**What it is worth.** Meta's run had 72 HBM interruptions. We assume each costs one hour on 16,384 GPUs at $4 per
GPU-hour, or $65,536, and that acting on an alert costs at most six minutes of cluster time, or $6,554.

> Net savings = crashes caught × (crash cost − action cost) − false alerts × action cost

| Case | Recall | Precision | Net savings per run |
|---|---|---|---|
| Every alert costs six minutes | 50% | 20% | $1.18M |
| Only bank alerts cost six minutes | 50% | 20% | $1.97M |
| Pessimistic | 35% | 15% | $0.55M |

**What could break the case.** The hour lost per crash matters most. Meta reported over 90% effective training time
across those 54 days [1]. If all the lost time came from the 419 unexpected interruptions, each cost at most about 19
minutes on average. At 19 minutes, the second case falls to about $0.3M, and the first loses about $0.45M. Two
conclusions follow:

- Row and column fixes must cost no cluster time. The case depends on it.
- A customer should measure its own time lost per crash before buying.

**The decision.** One avoided hour-long crash covers more than eight years of the $640 a month AWS bill. The real
investment is the shadow trial and the work to connect PANIC to real hardware, which we have not priced.

## Layer 8: Governance framework

**Status: Running** for approvals and the audit log. **Draft** for the model cards and readiness review below, which
the team has not signed off. Evidence: [audit log](../screenshots/05-dynamodb-panic-audit.png),
[waiting approval](../screenshots/03-approval-waiting.png), [versions](../screenshots/10-registry-panic-row.png),
[decisions log](../sources/01-final-project/decisions-log.md).

**Risk level.** Internal, with a person in the loop. PANIC makes decisions about hardware, not people, and its
telemetry holds no personal data. The main harms are retiring healthy memory, missing a failure, and operators losing
trust after false alarms.

**Who decides what**

| Decision | Who | Control |
|---|---|---|
| Retire a row or column | Automatic | Precision floor, alert-storm alarm, audit record |
| Isolate a bank | An operator | Signed AWS identity recorded. No answer in 24 hours means the bank stays in service |
| Drain a server | Nobody yet | Model blocked by the gate |
| Approve a model version | Caden | Written evidence required. The build can only reject |
| Change the live version or a threshold | A person, through Terraform | Change recorded in git |
| Change a shared interface | The owning teammate | [contracts.md](contracts.md) and a decisions-log entry |

**Audit trail.** Every action is stored in DynamoDB with the part, time, action, model version, who decided and when.
It already holds approvals, rejections and a request that expired with nobody answering. Visitors to the shared demo are
all recorded as one demo user, so those entries show the process working but not which person decided.

**Model card (row, column and bank, version 1)**

| | |
|---|---|
| Intended use | Rank HBM rows, columns and banks by their risk of failing in the next hour, to support the actions above |
| Not for | Server-level prediction, other memory types, or acting on a new fleet without retraining and a shadow period |
| Method | XGBoost, one model per level, depth 3, monotone on error counts, seed 0 |
| Training data | Calchas, HBM2. The repository states no license, so we use it for coursework only |
| Performance | See Layer 3 |
| Known weaknesses | Few failures to learn from, misses new failure patterns, untested on HBM3 |
| Oversight | Human approval for banks and for every model version |

**Production readiness review (draft)**

This follows the sections of the course's review template.

| Area | Status | Basis, or what is missing |
|---|---|---|
| Business case | Partly met | Costs and value are modeled. Time lost per crash is not measured |
| Model card | Draft | Above. Needs sign-off and a data license answer |
| Data readiness | Met for the demo | Contract, quarantine, alarm, leak audit |
| Evaluation | Met for the demo | Baseline reproduced, gates in CI. No HBM3 data |
| Responsible AI | Met | No personal data in telemetry. Human approval for costly actions |
| Security and privacy | Partly met | Threat model done. At the December 13 check, three admin users had no MFA and an old lab user had an active key |
| Serving | Partly met | Infrastructure as code, capacity estimated. No load test at twice the load |
| Monitoring | Met for the demo | Objectives, alarms, drift, live grading |
| Rollout and rollback | Partly met | Shadow gate and rollback are written. Neither has been exercised in this account |
| Operations | Partly met | Runbook and owners exist. No drills, no pager |
| Compliance | Open | No legal review. We expect low regulatory risk because it makes no decisions about people |

**Proposed decision:** go for the simulated demo, and **no-go for a production fleet** until these are done:

1. Retrain on the target fleet's own logs, and run in shadow for one full training run.
2. Practice a rollback, the failure drills and a load test.
3. Turn on MFA for every user, and remove old access keys.
4. Add a switch that stops actions without stopping scoring.
5. Limit how often each caller can use the API.

**Review schedule.** Review again for each new model version, each new memory generation, and at least once a year.

## What changed from our proposal

| We proposed | We built | Why |
|---|---|---|
| Match the paper's F1 within 0.05 | Precision promises per action | The paper's score depends on a thinned test set |
| Four levels of prediction | Three. Servers are blocked | No method we tried could predict server failures (F1 under 0.10) |
| Live ingest through Kinesis | Hourly files. Kinesis is in the scaling design | 375 snapshots an hour do not need a stream |
| A private VPC | No VPC | Nothing would run inside it |
| $2.9M saved per run | $1.2M to $2.0M | We replaced the paper's accuracy with our own |

## Sources

1. Meta, *The Llama 3 Herd of Models*, 2024. https://arxiv.org/pdf/2407.21783
2. Wu et al., *Removing Obstacles before Breaking Through the Memory Wall: A Close Look at HBM Errors in the Field*,
   USENIX ATC 2024. https://usenix.org/system/files/atc24-wu-ronglong.pdf. Dataset:
   https://github.com/wrl297/Calchas

AWS prices are list prices for us-east-1, checked in December 2026. [cost.md](cost.md) lists each source.

## Appendix: where the live numbers come from

The live results in Layer 3 and the "measured so far" column in Layer 6 were read from account 701145280839 on
December 16, 2026, at about 8:50 pm Mountain, without changing anything.

| Numbers | Read from |
|---|---|
| 57 hourly runs, with durations | Step Functions executions of `panic-hourly`, December 14 12:10 pm to December 16 8:05 pm |
| 61 action workflows | Step Functions executions of `panic-actions`, over the same period |
| Live precision, recall and early warnings | Every `quality.csv` under `monitoring/live_quality/` in the data bucket: 61 hours in a row per level, including a few before the first run that the scorer caught up on |
| Model versions and their approval status | SageMaker Model Registry |

The CE and UER counts in Layer 2 were computed from `sources/02-dataset/calchas-data/raw_data/dataset(opensource).csv`.
