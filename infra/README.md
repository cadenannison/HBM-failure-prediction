# infra: how PANIC is built and run

| Folder / file | What it is |
|---|---|
| `terraform/` | **The system as code, and how it is run today.** Hosted in RJ's account `701145280839`, built from empty by Terraform (Dec 10). Modules, remote state, pause and promote by editing `terraform/environments/dev/terraform.tfvars`. Start with `terraform/README.md`. |
| `teardown.ps1`, `rebuild.ps1` | Pause and resume: they flip `paused` in `terraform.tfvars` and run `terraform apply`. |
| `train.ps1` | One training run by hand: upload the code, run the pipeline, print what to approve and what to set in `terraform.tfvars`. |
| `iam/`, `glue/`, `featurestore/`, `dynamodb/`, `monitoring/`, `scheduler/` | Definitions (policies, job, feature groups, alarms, dashboard) that Terraform reads; CI checks them too. |
| `ci/` | GitHub Actions workflows (`CI`, `Train`) to copy into `.github/workflows/`. |
| `01-...ps1` to `11-...ps1` | History: the AWS CLI runbooks that built PANIC by hand on Dec 1 and 2 in the old account `278634873542`, with notes on each run (what was tried, what failed, the numbers measured). Terraform replaced them; don't rerun them. |
| `sagemaker/training-job.json` | The single training job from runbook 03, kept for the record. |
