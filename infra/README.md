# infra: how PANIC is built and run

| Folder / file | What it is |
|---|---|
| `terraform/` | **The system as code, and how it is run today.** Modules, remote state, pause and promote by editing `terraform/environments/dev/terraform.tfvars`. Start with `terraform/README.md`. |
| `teardown.ps1`, `rebuild.ps1` | Pause and resume: they flip `paused` in `terraform.tfvars` and run `terraform apply`. |
| `iam/`, `glue/`, `featurestore/`, `dynamodb/`, `monitoring/`, `scheduler/` | Definitions (policies, job, feature groups, alarms, dashboard) that Terraform reads; CI checks them too. |
| `ci/` | GitHub Actions workflows (`CI`, `Train`) to copy into `.github/workflows/`. |
| `01-...ps1` to `11-...ps1` | History: the AWS CLI runbooks that built PANIC by hand on Dec 1 and 2, with notes on each run (what was tried, what failed, the numbers measured). Terraform adopted everything they created on Dec 9; don't rerun them. |
| `sagemaker/training-job.json` | The single training job from runbook 03, kept for the record. |
