# XOps plan

Owner: Caden Annison (MLOps and reliability). Draft for the design document, Dec 14. Every claim names the file that proves it.

**Bottom line.** A model reaches production only by passing three checks in order: the pipeline's lift and recall gate, Caden's approval after a champion comparison, and a 24-hour shadow gate before promotion. Nothing is approved by a machine, and rollback is a recorded `terraform.tfvars` change. The training pipeline with both gate thresholds, the registry, the endpoints and the MLflow App are deployed (`docs/evidence/`). CodePipeline has never run, the Prep step and the retraining triggers are not applied, and no evidence shows a promotion or rollback.

**Status words.** **Built and verified:** a file in `docs/evidence/` shows it deployed; notes say where that does not prove it has done its job. **Built, not yet applied:** code on `main` or a branch with no deploy or run evidence. **Open:** not done. Below, "running" is `docs/evidence/final-verify-running.txt` and "apply" is `docs/evidence/final-apply-output.txt`.

```mermaid
flowchart LR
  PR[Pull request] --> CI[CI: secret scan, lint, security lint, tests]
  CI --> DEF[make_pipeline.py builds definition]
  DEF --> TR[Train] --> EV[Evaluate] --> CK{Lift >= 10 and recall >= 0.30}
  CK -- no --> STOP[Blocked, nothing registered]
  CK -- yes --> REG[Register: PendingManualApproval]
  REG --> AP[approve.py check, then Caden approves]
  AP --> SH[Shadow: scored beside live, never acted on]
  SH --> PG{promote.py check: 24 h, 5 failures, floor, recall 0.30, 0 errors}
  PG -- pass --> PL[promote.py plan, then tfvars and apply]
  PL --> RB[[Rollback change recorded first]]
```

## 1. Pipeline stages and services

| Stage | Service | Status | Proof |
|---|---|---|---|
| CI on every pull request: secret scan, lint, security lint, tests | GitHub Actions | Built, not yet applied: no CI run saved as evidence | `.github/workflows/ci.yml` |
| CD stack: CodePipeline `panic-cicd`, CodeBuild `panic-ci` | CloudFormation | Built and verified (stack created) | running; `pipeline.yaml` |
| CD first run: a push to `main` that changes model code runs tests, trains, runs the pytest model gates, auto-rejects a red build, stops at ManualApproval | CodePipeline | Open: the GitHub connection is `PENDING` and there are no builds | running; `buildspec.yml`, `tests/gates/` |
| Train, Evaluate, Check, Register per level | SageMaker Pipelines `panic-training` | Built and verified (last run succeeded) | running; `ml/make_pipeline.py` |
| Prep step: check each level's table and record its SHA-256 before training | SageMaker Processing | Built, not yet applied: on branch `caden/prep`, not on `main` | `ml/prep.py` (that branch) |
| Gate: lift at least 10 (`MinLift`) and recall at least 0.30 (`MinRecall`) | Condition step | Built and verified as deployed definition | apply (pipeline created from `ml/pipeline.json`) |
| Register as `PendingManualApproval`; groups `panic-row`, `panic-col`, `panic-bank`, `panic-server` | Model Registry | Built and verified: one Approved version each for row, col, bank; none for server | running |
| Approval check | `reliability/approve.py`, run by hand | Built, not yet applied: no saved check output | `reliability/approve.py` |
| Live serverless endpoints `panic-row`, `panic-col`, `panic-bank` | SageMaker | Built and verified (`InService`) | running |
| Shadow, promote, rollback | `terraform.tfvars`, `reliability/promote.py` | Built, not yet applied: no shadow version has been set | `infra/terraform/modules/ml/main.tf` |
| Hourly batch scoring (`panic-hourly`, minute 5) | EventBridge, Step Functions | Built and verified (schedule `ENABLED`; no saved execution) | running; `docs/contracts.md` |
| MLflow App `panic-mlflow` | SageMaker | Built and verified (created; no evidence file shows a logged run) | running; `ml/tracking.py` |
| Daily Evidently drift report | EventBridge Scheduler, SageMaker Processing | Built and verified for the schedule only; no evidence a report was delivered | running; `monitoring/evidently_report.py` |
| Evidence folder | Files in the repo | Built and verified | `docs/evidence/README.md` |

## 2. Champion-challenger rule

`reliability/approve.py check` must pass before Caden approves:

- lift at least 10, recall at least 0.30, precision floor met (row and column 0.10, bank 0.20);
- average precision no more than 0.02 below the champion, the newest Approved version below the challenger. With no champion the version passes this line. If the champion used another recipe the line is advisory and prints a warning;
- lineage recorded from a clean tree.

It prints the approve command with the evidence in the approval description. It never changes AWS. Then the shadow gate, `python reliability/promote.py check --days 3`, on the shadow model only, for every level: at least 24 graded hours, at least 5 real failures, precision at or above the floor (row and column 0.10, bank 0.20), recall at least 0.30, zero shadow scoring errors (`reliability/promote.py`). The gate does not ask the challenger to beat the live model on live numbers; offline evaluation decides quality. Server failures cannot be predicted well enough (lift about 5), so that model is blocked (`docs/evaluation.md`, section 4).

## 3. Retraining triggers

Each only starts training; versions still wait for Caden's approval.

| Trigger | Design | Status |
|---|---|---|
| Scheduled | `panic-retrain-weekly`, Sundays 06:00 Mountain, disabled by default | Built, not yet applied (`infra/terraform/modules/retraining/main.tf`) |
| Performance | `panic-retrain-on-drift`: `panic-drift` or `panic-live-recall` enters ALARM; on by default, off while paused | Built, not yet applied (same file; `infra/terraform/environments/dev/terraform.tfvars`) |
| Manual | `infra/train.ps1`, when the runbook's drift or recall section says to ask RJ | Built, not yet applied: no saved run of the script (`docs/runbook.md`) |
| Code change | A push that changes model code runs CodePipeline | Open: waits on the GitHub connection (`docs/evidence/final-verify-running.txt`) |

The pipeline trains on the fixed Calchas tables, so a drift-triggered run does not learn from the drifted telemetry (`coord/log/2026-12-12-caden--retrain-triggers.md`).

## 4. Lineage

Status: **Built, not yet applied** as a verified record: no evidence file shows a version's metadata. Every registered version carries `git_commit`, `training_data` (the S3 URI) and `definition_built_utc` in its metadata; a CodePipeline run adds `ci_commit`, `ci_build` and `pipeline_execution` (`scripts/ci_collect.py`, the class's lab4-lineage step). The execution id is in the model artifact path (`ml/make_pipeline.py`). `approve.py` fails a version with a missing or `-dirty` commit (`reliability/approve.py`). A content hash of the training data is recorded only by the Prep step on `caden/prep`.

## 5. XOps maturity (course Levels 0 to 4)

| Area | Level | Evidence | Gap | One investment |
|---|---|---|---|---|
| Data | 2 Automated | Data contract job and feature groups (running) | Training reads Calchas, not the Feature Store; Prep not applied | Merge and apply Prep (Caden) |
| Training | 2 Automated | Pipeline run succeeded, MLflow App created (running) | No saved MLflow run | Save one tracked run as evidence (RJ) |
| Deployment | 2 Automated | Endpoints `InService` (running); shadow and rollback in code (`reliability/promote.py`) | CodePipeline never run; rollback never practised; no canary stage | Authorize the connection, then a rollback drill (Caden) |
| Monitoring | 3 Governed | Eight alarms armed (running); four SLOs (`docs/slo.md`) | No drills or load test run | Run the drills |
| Governance | 3 Governed | Approved versions, audit table (running); lineage code | Approval decision not yet in the decisions log | Add the Dec 8 line (Caden) |

I rate these levels from the evidence; the team should confirm them.

## 6. DORA metrics

| Metric | Today |
|---|---|
| Deployment frequency | Not yet measured: one saved apply (`docs/evidence/final-apply-output.txt`). Git shows 10 build commits on Dec 1 to 3 |
| From CodePipeline's first run | Open: CodePipeline keeps every run (`aws codepipeline list-pipeline-executions --pipeline-name panic-cicd`), but there are none yet |
| Lead time for changes | Not yet measured: needs pull request timestamps |
| Change failure rate | Not yet measured: no incident notes exist (`docs/incidents/` is not created) |
| Mean time to restore | Not yet measured: the drills produce the first value |

## For the deployment strategy (paste for Joe)

1. Stages: shadow beside the live model, then promote. Advisory and canary wording is to be agreed with Joe and RJ.
2. Shadow gate: 24 graded hours, 5 failures, precision at the floor, recall 0.30, zero shadow errors (`reliability/promote.py`).
3. Approval gate: lift 10, recall 0.30, precision floor, average precision within 0.02 of the champion, clean lineage (`reliability/approve.py`).
4. Rollback: apply the `terraform.rollback` lines from `build/rollout-v<n>.json`, written by `promote.py plan` before anything changes. Do not run the record's CLI commands; the next apply undoes them.
5. Trigger: the P1 `panic-alert-storm` alarm (`docs/runbook.md`).
