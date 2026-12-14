# PANIC: an early warning for HBM memory failures

**PANIC** (Predictive Anomaly Notification for Interposer Components) predicts which HBM memory rows, columns and
banks on AI accelerators are about to hit an uncorrectable error, then acts before the error crashes a training job.
On a Llama-scale training run (16,384 GPUs), one such crash costs about $65,000 of lost cluster time.

It runs end to end on AWS, and Terraform builds all of it:

- hourly ingest with a data contract, and a Feature Store;
- a training pipeline with a gated Model Registry;
- serverless endpoints;
- an action workflow in which a person approves the expensive actions;
- an IAM-signed API;
- monitoring with alarms.

BYU CS 401R, Fall 2026, Dr. Scott Toborg. Team: RJ Gammoh, Tom Esplin, Caden Annison and Joe Gerard.

![PANIC architecture](docs/architecture.png)

## Results

Model version 1 was trained on Dec 13 and has been live since Dec 14. These scores are on held-out failure episodes
the models never saw in training:

| Level | Lift (the gate is 10x) | Precision (the promise) | Recall | Alert threshold | What an alert does |
|---|---|---|---|---|---|
| Row | 167x | 26% (at least 10%) | 64% | 0.96 | Retires the row automatically |
| Column | 126x | 14% (at least 10%) | 70% | 0.95 | Takes its pages offline automatically |
| Bank | 78x | 33% (at least 20%) | 39% | 0.98 | Asks a person to approve isolating the bank |
| Server | Below 10x | | | | Nothing: it failed the gate, so it does not serve |

- **What lift means:** how many times better than chance the model ranks real failures at the top of the list.
- **This is one split.** Across other episode-safe splits, lift ranges from 17x to 177x, and every split clears the
  gate.
- **The test set really is unseen.** A leak audit confirms it ([evaluation.md](docs/evaluation.md), section 6).
- **What it is worth:** with these numbers, about $1.2M to $2.0M saved per Llama-scale run
  ([cost.md](docs/cost.md)).

## How it works

1. **Every hour**, a simulated fleet replays real HBM error histories from the Calchas dataset. A Glue job checks the
   data against a data contract and loads the Feature Store.
2. **Scoring:** each level's model on a serverless SageMaker endpoint scores every part that reported.
3. **Acting:** a Step Functions workflow acts on the risky parts. Rows and columns are retired automatically. A bank
   waits for a person to approve through the IAM-signed API, and every decision goes to an audit table.
4. **Monitoring** measures drift and live recall every hour. Evidently checks every feature daily, and eight
   CloudWatch alarms email the team.
5. **New models** come from a SageMaker pipeline with a quality gate. Each one waits in the Model Registry until a
   person approves it, and it goes live by its version number in `terraform.tfvars`, with shadow and one-line
   rollback. A push to the model code runs CodePipeline: tests, training, pytest model gates, then manual approval.

The full picture, step by step: [docs/architecture.md](docs/architecture.md).

## Course requirements, and where each one is

| Requirement | In PANIC |
|---|---|
| End to end, ingest to monitoring | [docs/architecture.md](docs/architecture.md) |
| Pipeline services | Data prep: the Glue data contract (`glue/`). Train, evaluate, register: SageMaker Pipelines `panic-training` (`ml/make_pipeline.py`). Deploy: Terraform and CodePipeline `panic-cicd` (`pipeline.yaml`, `buildspec.yml`) |
| Model Registry | `panic-row`, `panic-col`, `panic-bank` and `panic-server`, with human approval (`reliability/approve.py`) |
| Feature Store | `panic-row-features`, `panic-col-features` and `panic-bank-features`, online and offline (`infra/featurestore/`) |
| Model Monitoring | `panic-monitor` (PSI drift, live recall, warning lead time), a daily Evidently report, and eight alarms ([slo.md](docs/slo.md), [runbook.md](docs/runbook.md)) |
| API Gateway | `panic-api`, an HTTP API where every request must be IAM-signed (`lambdas/api/`, [contracts.md](docs/contracts.md)) |
| Scaling projection | [docs/scaling.md](docs/scaling.md), with a summary in [docs/architecture.md](docs/architecture.md#scaling-projection) |
| A unique service | Step Functions with a task-token wait, so a person approves each bank (`statemachine/panic-actions.asl.json`) |
| Price estimates | [cost.md](docs/cost.md), [cost-model.csv](docs/cost-model.csv) and [value-scorecard.md](docs/value-scorecard.md) |
| Security | [security-assessment.md](docs/security-assessment.md) |
| Documented code | Every module opens with a docstring saying what it does and how to run it. The repository map is below |
| Evidence | [docs/evidence/](docs/evidence/): Terraform plan and apply, live and paused checks, LocalStack, leak audit |

## Repository map

```
app/              demo fleet simulator (Flask) and operator dashboard (Streamlit)
glue/             data contract job
lambdas/          sim_tick, score_hour, monitor, request_approval, decide, api, predict, demo_action
ml/               training, evaluation, pipeline definition, MLflow tracking, leak audit
monitoring/       Evidently drift report
reliability/      approve, promote, SLO report
sim/              fleet simulator and replay pool export
statemachine/     panic-hourly and panic-actions workflows
infra/terraform/  the whole stack as Terraform (start here to deploy)
infra/            IAM policies, feature groups, Glue, alarm and dashboard definitions;
                  train, rebuild and teardown scripts; the first hand-built CLI runbooks (01 to 11)
pipeline.yaml     CodePipeline and CodeBuild (CloudFormation, Lab 4); buildspec.yml is the build
tests/            unit tests with AWS faked (moto); tests/gates/ are the model gates CodeBuild runs
scripts/          check.py (what CI runs), verify.py (live checks), validate-local.ps1 (LocalStack)
docs/             architecture, evaluation, cost, scaling, security, SLOs, runbook, contracts, evidence
coord/            team coordination: who is working on what
sources/          course material, the Calchas dataset, proposal, decisions log
```

## Run it

**On a laptop, with no AWS.** Python 3.12:

```
python -m pip install -r requirements-dev.txt
python scripts/check.py
```

That runs the lint, every test with AWS faked, and the coordination checks, the same as CI
([testing-guide.md](docs/testing-guide.md)). To apply the storage and IAM modules to LocalStack (needs Docker), run
`powershell -ExecutionPolicy Bypass -File scripts\validate-local.ps1`, or `make local-validate` on macOS and Linux.

**The demo app:**

```
python -m pip install -r app/requirements.txt
python -m flask --app app/app.py run --port 5050
```

Open `http://127.0.0.1:5050`. The rehearsal steps and the live `POST /predict` contract are in
[app/README.md](app/README.md).

**In AWS.** To build from an empty account, follow [infra/terraform/README.md](infra/terraform/README.md). Day to day:

| Task | Command |
|---|---|
| Start: unpause, apply, one test run | `powershell -ExecutionPolicy Bypass -File infra\rebuild.ps1` |
| Pause, keeping all data | `powershell -ExecutionPolicy Bypass -File infra\teardown.ps1` |
| Check every piece (PASS/FAIL per check) | `python scripts\verify.py --expect running --profile panic` |
| Train | `powershell -ExecutionPolicy Bypass -File infra\train.ps1`, or push a change to the model code |
| Approve, promote or roll back a model | [runbook.md](docs/runbook.md#procedures) |

## Team

| Person | Role | Lane ([contracts.md](docs/contracts.md)) |
|---|---|---|
| RJ Gammoh | Lead and ML | Models and evaluation; the host account's Terraform and CI/CD |
| Tom Esplin | Data and platform | Fleet simulator, data contract, Feature Store, IAM |
| Caden Annison | MLOps and reliability | Training pipeline, registry approval, monitoring, alarms, SLOs, runbook |
| Joe Gerard | App and business | Scorer, action workflow, API, demo app and dashboard |

## Data

From the Calchas dataset (https://github.com/wrl297/Calchas): Wu et al., "Removing Obstacles before Breaking Through
the Memory Wall: A Close Look at HBM Errors in the Field," USENIX ATC 2024. That's 20,391 real HBM2 error events from 8
data centers. No license is stated, so it is used here for coursework only.
