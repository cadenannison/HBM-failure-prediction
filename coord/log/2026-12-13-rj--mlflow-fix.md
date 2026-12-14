# MLflow App CreateFailed on a new account

Branch: rj/mlflow-fix · Agent: claude · Stage: deploy · Issue: (none)

## Changed

- `infra/terraform/environments/dev/main.tf`: `time_sleep.iam_propagation` (30 s, only when role ARNs change) before the ML module.
- `infra/terraform/environments/dev/versions.tf`: the `hashicorp/time` provider.
- `infra/iam/mlflow-artifacts-policy.json`: AWS's documented S3 access for an MLflow App role (Get and List on the bucket; Get, Put and Delete under `artifacts/mlflow/`), replacing a prefix-conditioned ListBucket.
- `infra/terraform/README.md`: troubleshooting line with the `-replace` command.
- `tests/test_mlflow_app.py`: the wait and the policy stay in place.
- `sources/02-final-project/decisions-log.md`: Dec 13 lines for this and for the class patterns.

Cause (read-only diagnosis, Dec 13): CloudTrail shows four `CreateMlflowApp` calls on Dec 12 failing with "SageMaker is unable to perform: sts:AssumeRole on the role" within 5 seconds of the role's creation; the fifth was accepted and the app ended `CreateFailed`. Without the app, `panic-training` was never created.

## Claim

- Claim file: `coord/claims/rj--mlflow-fix.md`, written by the agent. Paths added later: none.
- Person: commit and push the claim file on its own (`claim: mlflow fix`).

## Touched other lanes

- `infra/iam/mlflow-artifacts-policy.json`: Tom (data and platform, IAM).

## Checks

`python scripts/check.py`: see the helper's run. Terraform fmt, syntax and module-wiring checks clean (no terraform binary in the agent's workspace).

## Decisions

- Wait with `time_sleep` rather than retries in scripts, so a build from an empty account works in one apply. (ADR: none; decisions log, Dec 13.)

## Not checked

- The apply itself: the first `tf.ps1` run installs `hashicorp/time` and updates `.terraform.lock.hcl` (commit it).

## Optional requests

- none

## Hand-test

1. `infra\terraform\tf.ps1 plan` → init runs first; plan replaces nothing it should not and recreates `panic-mlflow` if it is tainted.
2. `infra\terraform\tf.ps1 apply '-replace=module.ml.aws_sagemaker_mlflow_app.this'` → `panic-mlflow` Created, then `panic-training` created.
3. `aws sagemaker describe-pipeline --pipeline-name panic-training --profile panic` → PipelineStatus Active.
