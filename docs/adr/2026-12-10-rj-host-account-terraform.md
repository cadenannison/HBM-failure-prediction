# PANIC moves to RJ's account and is built from empty by Terraform

- Date: 2026-12-10
- Owner: RJ (lead and ML), with Tom's platform files
- Status: proposed
- Stage: deploy

## Context

PANIC was built by hand in account `278634873542` (runbooks `infra/01` to `infra/11`, Dec 1 to 2) and paused on
Dec 3. On Dec 9 the same system was written as Terraform (`infra/terraform`) that adopted the hand-built copy through
`imports.tf`, plus the class tools it had skipped: an MLflow App for every training run, a daily Evidently report,
an AWS Budget, S3 lifecycle rules and a GitHub `Train` workflow over OIDC. RJ is now hosting the project in his own
account, `701145280839`, which has none of it.

## Decision

- The host account is `701145280839`. Every account id, ARN and bucket name in code, IAM documents, alarms,
  tests and docs moves to it; the data bucket becomes `s3://panic-dev-data-701145280839/` (same layout, the data
  contract in `docs/contracts.md` is otherwise unchanged).
- Terraform builds everything from an empty account. Adoption stays available behind `adopt_existing_stack`
  (default `false`); every import in `imports.tf` is conditional on it.
- What the hand-built copy had and a fresh account lacks is now in Terraform: the training data
  (`processed/calchas/`) and the simulator's replay pool (`simulation/pool/`) are uploaded by the data module, and
  alert emails are an `aws_sns_topic_subscription` from a git-ignored `alert_emails` list.
- A paused stack has no models, endpoint configs or endpoints, so `terraform apply` works before anything is
  trained. `terraform.tfvars` starts at `paused = true`, version 1, thresholds 0; Terraform refuses to unpause
  until the live version has real thresholds.
- Training lineage survives Terraform: `ml/pipeline.json` carries placeholders for the MLflow App, the git commit and
  its UTC time, and `tf.ps1` passes the commit (with `-dirty` for uncommitted `ml/` edits) at apply time.
- `infra/train.ps1` runs one training by hand and prints the approval checks and the `terraform.tfvars` block.
  Approval stays a person's (Caden, decided Dec 8).
- Team users in the host account are made by hand: `PANIC-RJ`, `PANIC-CADEN`, `PANIC-JOE`, `PANIC-TOM`, all
  administrators with MFA. Tom's `infra/iam` stack is not applied there: its lowercase users would collide with
  them, because IAM user names ignore case. Its JSON policy documents still define the PANIC service roles.
- Joe's on-demand prediction (`POST /predict`, merged to main on Dec 10 as its own Terraform root in
  `infra/prediction`, pinned to the old account's API id and its `panic-bank-v4` endpoint config) is part of the one
  stack: module `predict` (his Lambda, unchanged), the route in module `api`, and `panic-bank-demo` in module `ml`,
  serving the live bank version with its threshold from `terraform.tfvars`. `demo_endpoint` turns it on, paused or
  not, as his design intended; it needs real thresholds like unpausing does.
- Serverless endpoints default to a max concurrency of 2, so the three live endpoints and the demo endpoint fit a new
  account's cap of 10 across all serverless endpoints.

## Why

- One `terraform apply` from an empty account is the strongest evidence that the code is the system (Lab 1, Part B),
  and it is the only way to stand PANIC up in a new account without rerunning eleven hand runbooks.
- Keeping the adopt path costs a variable and keeps the Dec 9 adoption reproducible for the report.
- Lineage placeholders keep `ml/pipeline.json` identical on every machine (CI checks it is current) while each
  deployed definition still records the commit it was applied from, which `reliability/approve.py` requires.

## Consequences

- The old account is not migrated: S3 history, the audit log, registry versions v1 to v4 and MLflow runs stay there,
  paused. Metrics quoted from the old runs remain valid; new runs start at version 1 in the new registry.
- The API URL changes; the demo app needs the new `api_url` and `prediction_url` outputs. If Joe applied
  `infra/prediction` in the old account, his local state still manages `panic-bank-demo` and the `/predict` route
  there; `terraform destroy` from his old checkout removes them.
- A new account's SageMaker quotas can block the first training or the shadow endpoints;
  `infra/terraform/README.md` lists the quota requests.
- Versions registered by the GitHub `Train` workflow record the commit of the last `tf.ps1 apply`, not the push.
- `docs/runbook.md` (Caden) still names the old account and `reliability/promote.py` prints CLI promotion commands
  that now drift from Terraform; both are flagged to Caden, not changed here.
