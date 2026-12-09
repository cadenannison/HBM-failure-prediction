# PANIC infrastructure as code (Terraform)

PANIC was built by hand first, one AWS CLI runbook at a time (`infra/01` to `infra/11`, Dec 1 to 2), the way Lab 1
Part A builds the platform in the console. This folder is Part B: the same system as Terraform code, with remote state,
modules, and the class tools the hand-built version skipped (MLflow, Evidently, AWS Budgets, CD from GitHub).
Terraform **adopts** the running system instead of rebuilding it, so data, models, the audit log, the API URL and
history all stay.

```
infra/terraform/
  bootstrap/              S3 bucket for Terraform state (run once)
  environments/dev/       the PANIC stack: main.tf wires the modules; terraform.tfvars is the desired state
    imports.tf            adopts the hand-built resources on the first apply
    import-api-ids.ps1    one-time helper for imports.tf (also .sh for CloudShell)
  modules/
    storage/              data bucket (versioning, encryption, lifecycle) + DynamoDB audit log     never destroyed
    iam/                  one least-privilege role per component, from infra/iam/*.json
    data/                 Glue data-contract job + Feature Store groups                             Lab 2
    ml/                   MLflow App, training pipeline, Model Registry, serverless endpoints      Labs 3, 4, 5
    workflows/            six Lambdas, panic-hourly + panic-actions workflows, hourly schedule
    api/                  IAM-signed operator API
    monitoring/           SNS, six alarms, dashboard, daily Evidently drift report, AWS Budget     Labs 1, 6
  tf.ps1                  runs terraform with your `aws login` credentials (Windows)
```

## Where each class tool lives

| Class tool | In PANIC | File |
|---|---|---|
| Terraform, modules, S3 remote state (Lab 1) | the whole stack | this folder |
| AWS Budgets (Lab 1) | monthly cost alarm by email | modules/monitoring |
| S3 lifecycle rules (Lab 2) | old object versions and abandoned uploads expire | modules/storage |
| Glue + Feature Store (Lab 2) | data contract job, online + offline feature groups | modules/data |
| MLflow App (Lab 3) | every training run and evaluation-study result tracked | modules/ml, ml/tracking.py |
| Model Registry with human approval (Labs 3 to 5) | groups panic-row/col/bank/server | modules/ml |
| CI/CD: push, test, build, evaluate, register (Lab 4) | GitHub Actions `CI` and `Train` (OIDC, no stored keys) | infra/ci/*.yml |
| Controlled deployment (Lab 5) | shadow endpoints, promote and roll back by version number | terraform.tfvars |
| CloudWatch alarms and dashboard (Lab 6) | six alarms, PANIC dashboard | modules/monitoring |
| Evidently drift (Lab 6) | daily report over every feature, HTML in S3 | monitoring/evidently_report.py |

Not used, on purpose: **a VPC with a NAT gateway (Labs 1, 2).** Every PANIC component is a managed serverless
service reached over AWS's network with IAM, so nothing would run inside the VPC, and a NAT gateway alone is about
$32 a month. With real fleet data, the next step would be a VPC with PrivateLink endpoints.
**A DynamoDB lock table for state.** Terraform 1.10+ locks state with a file in S3 (`use_lockfile`); the
lock table Lab 1 used is deprecated.

## One-time setup

Terraform 1.10 or later. On Windows: `winget install Hashicorp.Terraform`, then open a new window. If Windows
security blocks `terraform.exe`, use AWS CloudShell instead (see the end).

From the repo root, signed in (`aws login --profile panic`):

```
# 1. State bucket (one person, once)
powershell -ExecutionPolicy Bypass -File infra\terraform\tf.ps1 bootstrap apply

# 2. Ids of the hand-built API's routes, so Terraform adopts them (writes api-ids.auto.tfvars.json; commit it)
powershell -ExecutionPolicy Bypass -File infra\terraform\environments\dev\import-api-ids.ps1

# 3. Optional: budget emails (git ignores this file)
copy infra\terraform\environments\dev\local.auto.tfvars.example infra\terraform\environments\dev\local.auto.tfvars

# 4. Look before touching anything: a plan changes nothing
powershell -ExecutionPolicy Bypass -File infra\terraform\tf.ps1 plan
```

What the first plan should say: about 90 resources **to import**, a dozen **to add** (MLflow App and its role, the
GitHub OIDC provider and deploy role, bucket lifecycle rules, the drift-report schedule and its code, the Glue
script upload, the budget, log-group retention), and **updates in place** (a `managed_by = terraform` tag on
everything, Lambda code re-uploaded, the pipeline now logging to MLflow, the new IAM statements). It must say
**0 to destroy**. Anything marked `must be replaced` or `destroy`: stop and look before applying.

```
# 5. Adopt. terraform.tfvars says paused = true, which matches what is running (paused since Dec 3).
powershell -ExecutionPolicy Bypass -File infra\terraform\tf.ps1 apply

# 6. Commit what Terraform wrote: the provider lock file and the API ids
git add infra/terraform/environments/dev/.terraform.lock.hcl infra/terraform/environments/dev/api-ids.auto.tfvars.json
```

After the first apply `imports.tf` does nothing (a resource already in state is not imported again).

If the first plan or apply stops with:
- `EntityAlreadyExists` for the GitHub OIDC provider: the account already has one. Add
  `create_github_oidc_provider = false` to `terraform.tfvars` and apply again.
- `Cannot import non-existent remote object` for a log group: that Lambda never ran, so AWS never made its log group.
  Set `existing_log_groups` in `imports.tf` to the list without that name; Terraform then creates the log group.
- A warning about `api_import_ids`: run step 2 first, or Terraform will try to create routes that already exist.

## Day to day

Every change is: edit `terraform.tfvars` (or code), `tf.ps1 plan`, `tf.ps1 apply`, commit. The repo is the record of
what should be running; the S3 state is the record of what is.

| Task | How |
|---|---|
| Start it | `powershell -ExecutionPolicy Bypass -File infra\rebuild.ps1` (paused = false, apply, one test run) |
| Pause it | `powershell -ExecutionPolicy Bypass -File infra\teardown.ps1` (paused = true, apply) |
| What's running? | `tf.ps1 output` (endpoints, model versions, API URL, MLflow App) |
| Shadow a new model | approve version N in the registry, add its thresholds to `model_thresholds`, `shadow_model_version = N` |
| Promote it | `live_model_version = N`, `shadow_model_version = null`, `retained_model_versions = [old]` |
| Roll back | `live_model_version = old` (its endpoint config is still there) |
| Drift drill | `sim_drill = { TEMP_SHIFT = "1.05" }`, apply; `sim_drill = {}` to end it |
| Change a Lambda or the Glue job | edit the code, apply (the plan shows the new code going up) |
| Retrain | push a change to `ml/train.py` (GitHub `Train` workflow) or run it by hand (Actions, Train, Run workflow) |

`tf.ps1` is plain `terraform` in `environments/dev` with your credentials; CloudShell runs `terraform -chdir=...`
directly.

## MLflow

Every training job in the pipeline logs to the MLflow App `panic-mlflow` (experiment `panic-training`): the
hyperparameters, the split, the XGBoost version, cross-validated and held-out metrics, the threshold, and
`metadata.json`. Open it: SageMaker AI > MLflow, or
`aws sagemaker create-presigned-mlflow-app-url --arn <tf.ps1 output mlflow_app_arn>`.

From a laptop: `pip install -r requirements-mlflow.txt`, set `MLFLOW_TRACKING_URI` to the App ARN, then
`python ml/train.py ...` or `python ml/evaluation_study.py --seeds 5` (experiment `panic-evaluation-study`: every
model, split and test ratio side by side). For offline work use `sqlite:///build/mlflow.db` and `mlflow ui`.
This is the serverless MLflow App (no charge), not the MLflow Tracking Server ($0.60 an hour) that Lab 3 warns about.

## Evidently

Every day at 06:30 UTC (while not paused) EventBridge Scheduler starts a SageMaker Processing job on ml.t3.medium
(about 2 minutes) that compares the last 24 hours of accepted features with the held-out data the models were
tested on, for every feature, with PSI (drift above 0.25, the same rule as the hourly alarm). Reports:
`s3://panic-dev-data-278634873542/monitoring/evidently/dt=<day>/<level>-report.html`, plus `summary.json`, plus two
widgets on the PANIC dashboard. Run it locally on simulated data: see the top of `monitoring/evidently_report.py`.

## CI/CD

`infra/ci/ci.yml` and `infra/ci/train.yml` belong in `.github/workflows/` (copy them there; the tooling that wrote
them can't write to `.github/`).

- **CI** (every push and pull request): lint, the full test suite with AWS faked, `terraform fmt -check` and
  `terraform validate`. Never touches AWS.
- **Train** (a push to `ml/train.py`, `ml/tracking.py` or `ml/evaluate.py` on main, or by hand): tests, then
  packages and uploads the training code and runs the pipeline (train, evaluate, gate on lift, register as
  PendingManualApproval). It signs in to AWS with GitHub's OIDC token for the `panic-github-deploy` role, which
  can only upload the two code files and start and watch `panic-training`.

## Cost of what Terraform adds

MLflow App: no charge. Evidently job: about 2 minutes of ml.t3.medium a day, under 10 cents a month. Point-in-time
recovery on the audit table and S3 lifecycle rules: cents. AWS Budgets: the first two budgets are free.

## Final teardown (after Dec 17)

Not scripted, on purpose. Remove the `prevent_destroy` lines in modules/storage, data, ml and monitoring, set
`force_destroy = true` on the data bucket (it is versioned), apply, then `terraform destroy`. Then destroy
`bootstrap` the same way.

## Without Terraform on Windows: AWS CloudShell

AWS console, CloudShell icon (top bar). Your console sign-in is already the credential.

```
sudo dnf install -y dnf-plugins-core
sudo dnf config-manager --add-repo https://rpm.releases.hashicorp.com/AmazonLinux/hashicorp.repo
sudo dnf install -y terraform
git clone https://github.com/cadenannison/HBM-failure-prediction.git && cd HBM-failure-prediction
terraform -chdir=infra/terraform/environments/dev init
terraform -chdir=infra/terraform/environments/dev plan
```
