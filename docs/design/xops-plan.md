# XOps plan

Owner: Caden Annison (MLOps and reliability). Draft for the design document, Dec 8. Every claim names the file that proves it.

**Bottom line.** A model reaches production only by passing three checks in order: the pipeline's lift and recall gate, Caden's approval after a champion comparison, and a 24-hour shadow gate. Nothing is approved by a machine, and rollback is one set of saved commands. Retraining triggers, MLflow, Evidently and a Prep step are not built yet; each is listed as a gap with an owner.

```mermaid
flowchart LR
  PR[Pull request] --> CI[CI: secret scan, lint, security lint, tests]
  CI --> DEF[make_pipeline.py builds definition]
  DEF --> TR[Train] --> EV[Evaluate] --> CK{Lift >= 10 and recall >= 0.30}
  CK -- no --> STOP[Blocked, nothing registered]
  CK -- yes --> REG[Register: PendingManualApproval]
  REG --> AP[approve.py check, Caden approves]
  AP --> SH[Shadow: scored beside live, never acted on]
  SH --> PG{promote.py check}
  PG -- pass --> PL[promote.py plan, then promote]
  PL --> RB[[Rollback commands saved first]]
```

## 1. Pipeline stages and services

| Stage | Service | Proof |
|---|---|---|
| CI on every pull request: secret scan, lint, security lint, tests (134 pass) | GitHub Actions | `.github/workflows/ci.yml` |
| CD on a push to `main` that changes the model code (Dec 13, Lab 4): tests, train every level, pytest model gates on what was trained, auto-reject on a red build, then ManualApproval | CodePipeline `panic-cicd`, CodeBuild `panic-ci` | `pipeline.yaml`, `buildspec.yml`, `tests/gates/` |
| Train, Evaluate, Check, Register per level (12 top-level steps) | SageMaker Pipelines | `ml/make_pipeline.py` |
| Gate: lift at least 10 (`MinLift`) and recall at least 0.30 (`MinRecall`) | Condition step | `ml/make_pipeline.py` |
| Register as `PendingManualApproval` only | Model Registry, groups `panic-row`, `panic-col`, `panic-bank`, `panic-server` | `docs/contracts.md` |
| Approval | Caden, by command | `reliability/approve.py` |
| Shadow, promote, rollback | Scorer settings and endpoint configs | `reliability/promote.py`, `infra/11-v4-shadow-rollout.ps1` |
| Hourly batch scoring (`panic-hourly`, minute 5) calls the serverless endpoints | EventBridge, Step Functions | `docs/contracts.md` |

The live pipeline keeps its lift-only gate until the new definition is upserted; that changes the live account, so RJ agrees first (gap, owner Caden and RJ).

## 2. Champion-challenger rule

`reliability/approve.py check` must pass before Caden approves:

- lift at least 10, recall at least 0.30, precision floor met (row and column 0.10, bank 0.20);
- average precision no more than 0.02 below the champion, the newest Approved version. If the champion used another recipe the check is advisory and prints a warning;
- lineage recorded from a clean tree.

It prints the approve command with the evidence in the approval description. It never changes AWS. Then the shadow gate, `python reliability/promote.py check --days 3`: at least 24 graded hours, at least 5 real failures, precision at or above the floor, recall at least 30%, zero shadow scoring errors (`docs/slo.md`). The gate does not ask the challenger to beat live v3, whose live numbers are inflated by a leak (`docs/evaluation.md`, section 5). Server failures cannot be predicted well enough (lift about 5), so that model is blocked (`docs/evaluation.md`, section 4).

## 3. Retraining triggers

| Trigger | Design | State |
|---|---|---|
| Scheduled | Weekly EventBridge Scheduler starting the pipeline, created disabled | Designed, not built. Owner Caden (`docs/lanes/mlops-reliability-plan.md`, prompt 6) |
| Performance | `panic-drift` or `panic-live-recall` in ALARM starts the pipeline | Designed, not built. Same owner |
| Manual today | The `panic-drift` and `panic-live-recall` runbook sections tell Caden when to ask RJ to retrain | Built (`docs/runbook.md`) |
| Code change | A push that changes `ml/train.py`, `ml/evaluate.py`, the gates or the buildspec retrains and gates every level | Built Dec 13 (`pipeline.yaml` trigger file paths) |

## 4. Lineage

Every registered version carries `git_commit`, `training_data` (the S3 URI) and `definition_built_utc` in its metadata; a CodePipeline run adds `ci_commit`, `ci_build` and `pipeline_execution` (`scripts/ci_collect.py`, the class's lab4-lineage step). The execution id is in the model artifact path (`ml/make_pipeline.py`). `approve.py` fails a version with a missing or `-dirty` commit, and v4, registered before lineage existed, fails that line (`reliability/approve.py`). A content hash of the training data is not recorded (gap, owner Caden, with the Prep step).

## 5. XOps maturity (course Levels 0 to 4)

| Area | Level | Evidence | Gap | One investment |
|---|---|---|---|---|
| Data | 2 Automated | Data contract in Glue (`docs/contracts.md`) | Training reads Calchas, not the Feature Store; no Prep step | Prep step with a data hash (Caden) |
| Training | 2 Automated | `ml/make_pipeline.py`, spot training | No MLflow tracking | `reliability/mlflow_runs.py` (Caden) |
| Deployment | 2 Automated | Shadow, promote, saved rollback (`reliability/promote.py`) | Rollback never practised; no canary stage | Rollback drill on Dec 11 (Caden) |
| Monitoring | 3 Governed | Four SLOs, eight tiered alarms (`docs/slo.md`, `docs/runbook.md`) | Alarms not yet deployed; no drills run | Deploy alarms with RJ, run the drills |
| Governance | 3 Governed | Human approval, lineage, audit table (`docs/contracts.md`) | Decision not yet in the decisions log | Add the Dec 8 line (Caden) |

I rate these levels from the evidence; the team should confirm them.

## 6. DORA metrics

| Metric | Today |
|---|---|
| Deployment frequency | Not yet measured: infra scripts leave no deploy log. Git shows 10 build commits on Dec 1 to 3 |
| From Dec 13 | CodePipeline keeps every run (`aws codepipeline list-pipeline-executions --pipeline-name panic-cicd`): runs per week, commit-to-approval time and failed-run share come from it |
| Lead time for changes | Not yet measured: needs pull request timestamps |
| Change failure rate | Not yet measured: no incident notes exist (`docs/incidents/` is not created) |
| Mean time to restore | Not yet measured: the drills produce the first value |

## For the deployment strategy (paste for Joe)

1. Stages: shadow beside the live model, then promote. Advisory and canary wording is to be agreed with Joe and RJ.
2. Shadow gate: 24 graded hours, 5 failures, precision at the floor, recall 30% (`reliability/promote.py`).
3. Approval gate: lift 10, recall 0.30, no regression of 0.02 (`reliability/approve.py`).
4. Rollback: run `rollback_commands` from `build/rollout-v<n>.json`, written by `promote.py plan` before anything changes.
5. Trigger: the P1 `panic-alert-storm` alarm (`docs/runbook.md`).
