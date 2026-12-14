# Claim: MLflow App CreateFailed on a new account: wait for IAM, documented S3 access

owner: rj
agent: claude
claimed_by: agent
branch: rj/mlflow-fix
stage: deploy
issue: (none)
started: 2026-12-13
expires: 2026-12-17
tests: new-only
paths:
- infra/iam/mlflow-artifacts-policy.json
- infra/terraform/environments/dev/main.tf
- infra/terraform/environments/dev/versions.tf
- infra/terraform/environments/dev/.terraform.lock.hcl
- infra/terraform/README.md
- tests/test_mlflow_app.py
- sources/02-final-project/decisions-log.md
- coord/log/2026-12-13-rj--mlflow-fix.md
