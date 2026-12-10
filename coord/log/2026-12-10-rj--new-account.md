# Host PANIC in RJ's account 701145280839, built from empty by Terraform; main merged and refactored

Branch: rj/new-account · Agent: claude · Stage: deploy · Issue: none

## Changed

- Account switch: every live file now names `701145280839` and `panic-dev-data-701145280839` (Lambdas `api` and
  `score_hour`, `glue/validate_and_ingest.py`, `ml/make_pipeline.py`, `ml/pipeline.json`, `ml/tracking.py`,
  `monitoring/evidently_report.py`, `reliability/approve.py`, `promote.py`, `slo_report.py`,
  `statemachine/panic-hourly.asl.json`, `infra/iam/*.json`, `infra/featurestore/*`, `infra/glue/*`,
  `infra/monitoring/**`, `infra/scheduler/*`, `infra/terraform/**`, `infra/ci/*`, `infra/rebuild.ps1`,
  `docs/contracts.md`, `docs/testing-guide.md`, two onboarding docs in `sources/02-final-project/docs/`,
  `tests/test_infra.py`, `tests/test_tracking.py`). History (`infra/01` to `11`, `infra/sagemaker/`), Tom's
  `infra/iam/variables.tf` and tftests, `docs/runbook.md`, `docs/lanes/*` and test fixtures keep the old id.
- `infra/terraform/environments/dev/imports.tf`: every import is conditional on `adopt_existing_stack` (default
  false); the alarm list includes Caden's `panic-alert-storm` and `panic-hourly-slow`.
- `infra/terraform/environments/dev/main.tf`, `variables.tf`: `adopt_existing_stack`, `git_commit`,
  `git_commit_time`, `alert_emails`; the API-ids check only applies when adopting; workflows and monitoring wait
  for IAM; unpausing needs real thresholds for the live version.
- `infra/terraform/environments/dev/terraform.tfvars`: starts paused at version 1 with zero thresholds and
  `endpoint_max_concurrency = 3`.
- `infra/terraform/modules/data/main.tf`: uploads the training data (`processed/calchas/`) and the replay pool
  (`simulation/pool/`), with a check that the pool was exported.
- `infra/terraform/modules/ml/main.tf`: models and endpoint configs exist only while serving; the pipeline
  definition gets the MLflow App ARN, the commit and its time.
- `infra/terraform/modules/monitoring/main.tf`: email subscriptions for `panic-alerts`; alarms keep their `Unit`
  and wait for the topic.
- `infra/terraform/tf.ps1`: passes the commit (`-dirty` for uncommitted `ml/` edits) and its UTC time; `tf.ps1 iam`
  runs Tom's `infra/iam` stack.
- `infra/terraform/environments/dev/local.auto.tfvars.example`: `alert_emails`.
- `ml/make_pipeline.py`, `ml/pipeline.json`: Caden's lineage and recall gate kept; MLflow environment and the
  `--terraform` mode re-added on top, with placeholders for the commit and build time.
- `infra/train.ps1` (new): one training run by hand; prints each level's numbers, the approval checks and the
  `terraform.tfvars` block. Never approves.
- `infra/teardown.ps1`: comment says what pausing now removes.
- `infra/iam/terraform.tfvars.example`: host bucket name; admins made by hand instead of `tesplin`.
- `infra/terraform/README.md`, `infra/README.md`: build steps for the host account, quota troubleshooting.
- `infra/ci/ci.yml`: Caden's CI (secret scan, bandit) plus `monitoring/` paths and a Terraform fmt/validate job;
  `infra/ci/train.yml`: recall gate and lineage notes.
- `scripts/check.py`: `monitoring/` in lint and security-lint paths.
- `.gitignore`: keeps the committed `terraform.tfvars`, ignores Lambda build zips and local MLflow runs.
- `docs/contracts.md`: host account note; `ops/paused-state.json` marked retired (Terraform holds pause state).
- `docs/adr/2026-12-10-rj-host-account-terraform.md` (new) and two `decisions-log.md` rows (Dec 9, Dec 10).
- `monitoring/evidently_report.py`: the end-to-end drift check is a hand test.
- `tests/test_evidently_report.py`: the end-to-end test that skipped without Evidently is removed (hand test now).
- `tests/test_host_account.py` (new): 12 tests that the system names only the host account and that Terraform can
  build it from empty.

### Part 2: main merged in and refactored for the host account (same day)

- Merged origin/main at `fc9341a` (Joe's demo app, `lambdas/predict`, and `infra/prediction`, a separate Terraform
  root pinned to the old account's API id and `panic-bank-v4`). No conflicts. Caden's branches were left alone
  (RJ's call); `caden/drills` is not merged.
- `infra/terraform/modules/predict/main.tf` (new): Joe's Lambda, unchanged code, with the live version and its bank
  threshold. `modules/api/main.tf`: `POST /predict` and a `predict_route_arn` output. `modules/ml/main.tf`:
  `panic-bank-demo` endpoint behind `demo_endpoint`, configs kept for it while paused.
  `environments/dev/main.tf`, `variables.tf`, `outputs.tf`, `terraform.tfvars`: the module, the `demo_endpoint`
  switch (thresholds required), `prediction_url` and `prediction_route_arn`, max concurrency 2.
  `infra/iam/lambda-predict-policy.json` (new): logs and invoke on `panic-bank-demo` only.
- `infra/prediction/` removed (folded in). `app/README.md`: the route and its request contract, from the removed README.
- `reliability/promote.py`: `plan` prints the `terraform.tfvars` change to promote and roll back (record keeps the CLI
  equivalent as evidence). `docs/runbook.md`: host account; pause, promote, roll back and stop-fast through Terraform.
- Team users: RJ made `PANIC-RJ`, `PANIC-CADEN`, `PANIC-JOE`, `PANIC-TOM` by hand and chose to keep them, so Tom's
  `infra/iam` stack is not applied in the host account (its lowercase users would collide). `infra/iam/README.md`
  and `terraform.tfvars.example` say so; his Terraform and tftests are unchanged. `infra/terraform/README.md` step 1
  is the hand-made users; the old step 2 (apply `infra/iam`) is gone.
- `docs/testing-guide.md`: API URL from `tf.ps1 output`. `docs/lanes/mlops-reliability-plan.md`: host account note.
- `docs/contracts.md`: demo endpoint and `lambdas/predict/` in Joe's row. ADR and decisions log: the fold-in.
- `tests/test_api_and_decide.py`, `test_approve.py`, `test_reliability.py`: fixture account ids only.
  `tests/test_host_account.py`: the predict route is part of the one stack; IAM stack and app on the host account.
- Touched other lanes in part 2: Joe (`app/README.md`, `infra/prediction/` removed, `docs/contracts.md` row; his
  Lambda and app code unchanged), Caden (`reliability/promote.py`, `docs/runbook.md`, `docs/lanes/...`, two test
  fixtures), Tom (`infra/iam/README.md` note, `terraform.tfvars.example` note).

## Claim

- Claim file: `coord/claims/rj--new-account.md`, written by person (coord.py, PANIC_AGENT unset). Paths added
  later: `app/README.md`, `docs/runbook.md`, `docs/lanes/mlops-reliability-plan.md`, `infra/prediction/**`, three
  test fixtures.
- Not committed: the work goes straight to main (RJ's call), so `build/finish-main.ps1` removes the claim instead.

## Touched other lanes

- Tom (data and platform): `glue/validate_and_ingest.py`, `infra/featurestore/*`, `infra/glue/*`,
  `infra/iam/*.json`, `infra/iam/terraform.tfvars.example`, `sources/02-final-project/docs/*` (account id only,
  plus the example's bucket and admin users).
- Joe (actions, API, app): `lambdas/api/app.py`, `lambdas/score_hour/app.py`, `statemachine/panic-hourly.asl.json`
  (account id only).
- Caden (MLOps and reliability): `ml/make_pipeline.py`, `infra/monitoring/**` (account id only),
  `reliability/*.py` (account id only), `docs/contracts.md`, `docs/adr/` (new file), `scripts/check.py`,
  `.gitignore`, `infra/ci/ci.yml` (source for `.github/workflows/ci.yml`).
- Team: `infra/rebuild.ps1`, `infra/teardown.ps1`, `infra/train.ps1`.

## Checks

`python scripts/check.py`: Summary: lint ok, coord lint ok, scope ok, tests ok (258 passed after part 2; bandit clean).
`python scripts/check.py --base origin/main`: testguard reports six tests the Dec 9 Terraform rewrite of
`tests/test_ops_scripts.py` replaced (commit 505b2a8, not changed here). No pull request: RJ merges to main directly.

## Decisions

- Build from empty, keep adoption behind a variable; a paused stack has no models; lineage via placeholders filled
  at apply; alert emails in Terraform; concurrency 3 for a new account's serverless cap
  (ADR: `docs/adr/2026-12-10-rj-host-account-terraform.md`).

## Not checked

- `terraform validate`, `plan` and `apply`: no terraform binary here. HCL syntax, formatting and module wiring were
  checked with the HCL libraries; the CI Terraform job runs the real validate.
- The PowerShell scripts were not run (no PowerShell here); ASCII and content are tested.
- Nothing ran against AWS. The new account's SageMaker quotas are unknown.
- Whether the four hand-made users have AdministratorAccess and MFA: not visible from here.

## Optional requests

- none

## Hand-test

1. `python scripts/check.py` → `Summary: lint ok, coord lint ok, scope ok, tests ok`.
2. `python ml/make_pipeline.py --terraform`, then `git status ml/pipeline.json` → unchanged.
3. `aws sts get-caller-identity --profile panic` → account `701145280839`, user `PANIC-RJ`; IAM > User groups >
   `panic-admins` lists the four users with `AdministratorAccess`.
4. `tf.ps1 bootstrap apply` → bucket `panic-tfstate-701145280839`.
5. `python sim/fleet_simulator.py --export-pool build/pool` → six CSVs under `build/pool/{row,col,bank}/`.
6. `tf.ps1 plan` → about 100 to add, 0 to import, change or destroy; then `tf.ps1 apply` → `tf.ps1 output`
   shows `paused = true`, an `api_url`, the `mlflow_app_arn`.
7. `powershell -ExecutionPolicy Bypass -File infra\train.ps1` → pipeline `Succeeded`; row, col and bank each print
   a version with lift at least 10 and recall at least 0.30, plus the tfvars block.
8. Approve (Caden), paste the block into `terraform.tfvars`, `infra\rebuild.ps1` → test run `SUCCEEDED` with hours
   simulated and scored; `tf.ps1 output endpoints` lists `panic-row-v1`, `panic-col-v1`, `panic-bank-v1`.
9. SageMaker AI > MLflow > `panic-mlflow` → experiment `panic-training` has one run per level from step 7.
10. `demo_endpoint = true` in `terraform.tfvars`, `tf.ps1 apply` (still paused) → `tf.ps1 output endpoints` lists
    `panic-bank-demo`; an unsigned `curl -s -X POST <prediction_url>` returns `{"message":"Forbidden"}`; a signed
    request with the sample body in `app/README.md` returns `score`, `threshold`, `alert`, `model_version` 1.
