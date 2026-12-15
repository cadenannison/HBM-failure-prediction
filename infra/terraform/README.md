# PANIC infrastructure as code (Terraform)

PANIC was built by hand first, one AWS CLI runbook at a time (`infra/01` to `infra/11`, Dec 1 to 2), the way Lab 1
Part A builds the platform in the console. This folder is Part B: the same system as Terraform code, with remote state,
modules, and the class tools the hand-built version skipped (MLflow, Evidently, AWS Budgets, CD from GitHub).

**Where it runs: RJ's AWS account `701145280839` (since Dec 10), built from an empty account by this code.** The
hand-built copy in the old account (`278634873542`) stays paused; `imports.tf` can adopt it instead of building
(`adopt_existing_stack = true`), which is how the code was first checked against it. The host account does not use that.

```
infra/terraform/
  bootstrap/              S3 bucket for Terraform state (run once)
  environments/dev/       the PANIC stack: main.tf wires the modules; terraform.tfvars is the desired state
    imports.tf            adopts a hand-built copy instead of building (off: adopt_existing_stack = false)
    import-api-ids.ps1    helper for imports.tf when adopting (also .sh for CloudShell)
  modules/
    storage/              data bucket (versioning, encryption, lifecycle) + DynamoDB audit log     never destroyed
    iam/                  one least-privilege role per component, from infra/iam/*.json
    data/                 Glue job, Feature Store groups, training data + replay pool upload        Lab 2
    ml/                   MLflow App, training pipeline, Model Registry, serverless endpoints      Labs 3, 4, 5
    workflows/            six Lambdas, panic-hourly + panic-actions workflows, hourly schedule
    api/                  IAM-signed operator API, including the demo app's POST /predict
    predict/              the demo app's on-demand bank prediction Lambda (was infra/prediction)
    monitoring/           SNS + email, eight alarms, dashboard, Evidently drift report, Budget     Labs 1, 6
  tf.ps1                  runs terraform with your `aws login` credentials (Windows); also `tf.ps1 iam ...`
infra/iam/                IAM policy documents the stack reads; also Tom's team-users stack (not applied here)
infra/train.ps1           one training run by hand: upload code, run the pipeline, print what to approve and set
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
| CI on every push and pull request (Lab 4) | GitHub Actions `CI` (tests, lint, secret scan, Terraform validate) | infra/ci/ci.yml |
| CD: CodePipeline + CodeBuild + manual approval, pytest model gates (Lab 4) | stack `panic-cicd`: push to model code, test, train, gate, auto-reject, approve | modules/cicd, pipeline.yaml, buildspec.yml, tests/gates |
| Local validation with LocalStack (Labs 1, 2) | storage + IAM modules applied to the emulator | environments/local, docker-compose.yml, scripts/validate-local.ps1 |
| Verify and teardown evidence (all labs) | PASS/FAIL per check, saved under docs/evidence | scripts/verify.py |
| Controlled deployment (Lab 5) | shadow endpoints, promote and roll back by version number | terraform.tfvars |
| CloudWatch alarms and dashboard (Lab 6) | eight alarms, PANIC dashboard (plus the CI build-failure alarm in panic-cicd) | modules/monitoring |
| Evidently drift (Lab 6) | daily report over every feature, HTML in S3 | monitoring/evidently_report.py |

Not used, on purpose: **a VPC with a NAT gateway (Labs 1, 2).** Every PANIC component is a managed serverless
service reached over AWS's network with IAM, so nothing would run inside the VPC, and a NAT gateway alone is about
$32 a month. With real fleet data, the next step would be a VPC with PrivateLink endpoints.
**A DynamoDB lock table for state.** Terraform 1.10+ locks state with a file in S3 (`use_lockfile`); the
lock table Lab 1 used is deprecated.

## Building PANIC in the host account (once)

You need: AWS CLI v2, Terraform 1.10 or later (`winget install Hashicorp.Terraform`, then a new window; if Windows
security blocks `terraform.exe`, use AWS CloudShell, see the end), Python 3.12 with `pip install -r
requirements-dev.txt`, and git. Run everything from the repo root.

**1. Team users (made by hand on Dec 10).** `PANIC-RJ`, `PANIC-CADEN`, `PANIC-JOE` and `PANIC-TOM` (path `/`),
one per person, no shared logins. Each needs `AdministratorAccess`: IAM > User groups > Create group `panic-admins`
with the AWS managed policy `AdministratorAccess`, and add all four (or attach it to each user directly). Each user
turns on MFA at first sign-in; no access keys. Lock the root user away with MFA once this is done. Sign in to the CLI
as `PANIC-RJ`: `aws configure set region us-east-1 --profile panic`, then `aws login --profile panic`, then
`aws sts get-caller-identity --profile panic` (account `701145280839`, user `PANIC-RJ`).

Tom's `infra/iam` stack is **not applied in this account**: it creates lowercase users (`panic-rj`) under
`/panic-team/`, and IAM user names ignore case, so it would collide with the users above.

**2. State bucket:** `powershell -ExecutionPolicy Bypass -File infra\terraform\tf.ps1 bootstrap apply`

**3. Replay pool** the simulator reads (Terraform uploads it with the training data):
`python sim/fleet_simulator.py --export-pool build/pool`

**4. Who gets emails** (optional; git ignores this file):
`copy infra\terraform\environments\dev\local.auto.tfvars.example infra\terraform\environments\dev\local.auto.tfvars`
and fill in `alert_emails` and `budget_alert_emails`.

**5. Look, then build.** A plan changes nothing:

```
powershell -ExecutionPolicy Bypass -File infra\terraform\tf.ps1 plan
powershell -ExecutionPolicy Bypass -File infra\terraform\tf.ps1 apply
```

The plan should say about 100 resources **to add** and **0 to import, change or destroy** (everything is new).
`terraform.tfvars` says `paused = true`: no endpoints yet, schedules off, nothing running. Each alert email
address gets a "confirm subscription" email from AWS: click it. Commit
`infra/terraform/environments/dev/.terraform.lock.hcl`, which the first run writes.

**6. Train:** `powershell -ExecutionPolicy Bypass -File infra\train.ps1` (15 to 25 minutes). It uploads the
training code, runs `panic-training`, and prints each level's new version with its lift, recall and alert threshold,
the `reliability/approve.py check` commands, and the exact `terraform.tfvars` block to set.

**7. Approve:** the approver (Caden, decided Dec 8) runs those checks (`$env:AWS_PROFILE = "panic"` first) and the
approve command they print. Nothing approves itself.

**8. Start it:** put the printed `live_model_version` and `model_thresholds` in `terraform.tfvars`, then
`powershell -ExecutionPolicy Bypass -File infra\rebuild.ps1` (unpauses, applies, does one hourly run). Commit
`terraform.tfvars`.

**9. GitHub:** copy `infra/ci/ci.yml` and `infra/ci/train.yml` to `.github/workflows/`. The `Train` workflow signs
in through the `panic-github-deploy` role this stack created (`tf.ps1 output github_deploy_role_arn`).

**10. The app:** the API URL is new: `tf.ps1 output api_url`. Requests are signed with the caller's IAM credentials
in this account. For the demo app's live scoring, set `demo_endpoint = true` in `terraform.tfvars` and apply: it
serves the live bank version on `panic-bank-demo` (paused or not) behind `tf.ps1 output prediction_url`
(contract: `app/README.md`).

### Troubleshooting a new account

- `ResourceLimitExceeded` in a Train or Evaluate step: a new account's SageMaker quotas can be 0. Service Quotas >
  Amazon SageMaker > request `ml.m5.large for spot training job usage` (4) and `ml.t3.medium for processing job
  usage` (4), then rerun `infra\train.ps1`.
- `ResourceLimitExceeded` creating endpoints: serverless concurrency can be capped at 10 per account.
  `endpoint_max_concurrency = 2` (in `terraform.tfvars`) fits 3 live endpoints plus the demo endpoint; a shadow
  version needs the quota raised (`Maximum total concurrency that can be allocated across all serverless endpoints`).
- `The live version has no real alert thresholds`: set `model_thresholds` for the live version from
  `infra\train.ps1`'s output (needed for `paused = false` and for `demo_endpoint = true`).
- Warning `replay_pool_present`: step 3 was skipped. Run it and plan again.
- `AccessDenied` on the state bucket: you are signed in to another account. `aws sts get-caller-identity --profile panic`.
- MLflow App `panic-mlflow` stuck in `CreateFailed` (Dec 12, first apply): SageMaker could not assume the brand-new
  role yet. Fixed by the `time_sleep` before the ML module. To recreate a failed app:
  `infra\terraform\tf.ps1 apply '-replace=module.ml.aws_sagemaker_mlflow_app.this'` (keep the quotes: Windows
  PowerShell splits unquoted arguments at the dot). Until the app exists, `panic-training` cannot be created.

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
| Demo app scoring | `demo_endpoint = true`, apply (`panic-bank-demo` follows `live_model_version`); `false` to remove it |
| Change a Lambda or the Glue job | edit the code, apply (the plan shows the new code going up) |
| Retrain | `infra\train.ps1`, or push a change to `ml/train.py` (GitHub `Train` workflow) |

### Optional demo bank actions

The signed `POST /demo/actions` route and its dedicated Lambda and IAM role are defined in Terraform but disabled by default with `demo_actions_enabled = false`. Enabling them also requires `demo_endpoint = true` and the live model version's real row, column and bank thresholds. The route accepts demo-only bank and server identifiers and re-scores the submitted features before starting `panic-actions`. It never accepts a caller-supplied score or approval. A high score can cause the existing SNS topic to notify its confirmed subscribers, even if `paused = true`; agree on recipients before enabling it. The response means that an execution started, not that a notification has arrived or an approval is already pending.

The separate Streamlit dashboard exposes the demo form only when `PANIC_DEMO_ACTIONS=1` and uses the operator's own signed AWS identity. Its existing approvals section remains the decision interface. The form is not a production telemetry interface: its component identifiers and input snapshots are for demonstration.

The pause script sets `demo_actions_enabled = false` and applies Terraform, removing the optional Lambda, API route, role and policy. Existing pending executions are not stopped; audit records, SNS and the demo action log group remain. The independent `demo_endpoint` setting is not changed by pause and can leave the demo model available. Rebuild leaves demo actions disabled unless a person explicitly passes `-EnableDemoActions`; that switch also unpauses the full hourly fleet and requires the demo endpoint and approved thresholds, so it is not necessary for a bank-only demo. Review every Terraform plan and account for ongoing storage and monitoring charges.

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
`s3://panic-dev-data-701145280839/monitoring/evidently/dt=<day>/<level>-report.html`, plus `summary.json`, plus two
widgets on the PANIC dashboard. Run it locally on simulated data: see the top of `monitoring/evidently_report.py`.

## CI/CD

`infra/ci/ci.yml` and `infra/ci/train.yml` belong in `.github/workflows/` (copy them there; the tooling that wrote
them can't write to `.github/`).

- **CI** (every push and pull request): lint, the full test suite with AWS faked, `terraform fmt -check` and
  `terraform validate`. Never touches AWS.
- **Train** (a push to `ml/train.py`, `ml/tracking.py` or `ml/evaluate.py` on main, or by hand): tests, then
  packages and uploads the training code and runs the pipeline (train, evaluate, gate on lift and recall, register as
  PendingManualApproval). `infra/train.ps1` does the same from a laptop. It signs in to AWS with GitHub's OIDC token for the `panic-github-deploy` role, which
  can only upload the two code files and start and watch `panic-training`.

### CodePipeline (Lab 4), since Dec 13

`tf.ps1 apply` also builds the `panic-cicd` CloudFormation stack from the repo-root `pipeline.yaml`, the class's
template layout: CodeBuild project `panic-ci` (runs `buildspec.yml`), pipeline `panic-cicd` (Source, Build,
ManualApproval), approvals topic `panic-model-approvals` (alert_emails are subscribed) and the
`panic-ci-build-failure` alarm. A push to `main` that changes the model code (`ml/train.py`, `ml/tracking.py`,
`ml/evaluate.py`, `reliability/approve.py`, `tests/gates/`, `scripts/ci_collect.py`, `buildspec.yml`) runs it.

**Once, by a person:** the GitHub connection `panic-github` is created PENDING. Someone with admin rights on the
GitHub repository (Caden, its owner) opens Developer Tools > Settings > Connections > `panic-github` > Update pending
connection, and installs the AWS Connector for GitHub app on the repository. `tf.ps1 output cicd` shows
`connection_status`; it must read AVAILABLE. Then CodePipeline > `panic-cicd` > Release change runs it once.

The build trains with the pipeline Terraform deployed; it never creates or changes the pipeline definition. The
GitHub Actions `Train` workflow does the same job without the gates and is kept as a fallback (not in
`.github/workflows`). Approving a run: [runbook](../../docs/runbook.md#approve-a-model-version).

## Cost of what Terraform adds

MLflow App: no charge. Evidently job: about 2 minutes of ml.t3.medium a day, under 10 cents a month. Point-in-time
recovery on the audit table and S3 lifecycle rules: cents. AWS Budgets: the first two budgets are free.
CodePipeline + CodeBuild: about $1.80 a month at eight model-code pushes (line items: `docs/cost-model.csv`).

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
