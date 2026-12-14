# Class patterns: CodePipeline with model gates, verify evidence, LocalStack, Lab 5 and 7 docs

Branch: rj/class-patterns · Agent: claude · Stage: deploy · Issue: (none)

Rule for this work (RJ, Dec 13): keep what works as it is, and add the class's major concepts without going far
from the class material. Nothing existing was rewritten: Terraform, the training pipeline, serverless serving,
Step Functions, the app and GitHub Actions CI are unchanged.

## Changed

- `pipeline.yaml`: the class's Lab 4 CloudFormation layout for PANIC: CodeBuild `panic-ci`, CodePipeline V2 `panic-cicd` (Source, Build, ManualApproval), approvals topic with the codepipeline and cloudwatch publish grants, `panic-ci-build-failure` alarm on `AWS/CodeBuild FailedBuilds`; trigger limited to model-code paths.
- `buildspec.yml`: install, pre_build (lint, unit tests, bandit), build (upload code, start the Terraform-managed `panic-training`, poll, collect, pytest gates), post_build (reject what a failed build registered, `PANIC/CI BuildSucceeded`).
- `tests/gates/test_model_gate.py`: the class's `test_model.py` pattern: promotion rules through `reliability/approve.py check` (one implementation), and the model contract (loads, feature count, probabilities, threshold, monotone in error counts, stable). Blocking for row/col/bank, advisory for server.
- `tests/conftest.py`: appended `--eval-metrics-dir` and collection of `tests/gates` only when it is given (no skip markers).
- `scripts/ci_collect.py`: per level, the registered version, its champion and the model, plus CI lineage (`ci_commit`, `ci_build`, `pipeline_execution`) merged into the registry metadata; lists registered ARNs for post_build.
- `infra/terraform/modules/cicd/main.tf`: CodePipeline artifacts bucket, `panic-github` CodeConnections connection, the `panic-cicd` stack from `pipeline.yaml`, email subscriptions.
- `infra/terraform/environments/dev/{main,variables,outputs}.tf`: wires `module.cicd` (pipeline by name, so CI/CD builds even if the ML module fails), `github_repository`, output `cicd`.
- `scripts/verify.py`: the class's verify/teardown-verify pattern: PASS/WARN/FAIL per check with the observed value, `--expect running|paused`, `--out` for evidence.
- `docker-compose.yml`, `Makefile`, `scripts/validate-local.ps1`, `infra/terraform/environments/local/*`: the class's LocalStack check (storage + IAM modules), pinned to LocalStack 4.14 (newer images need an account token since March 2026).
- `docs/security-assessment.md`: Lab 5 STRIDE table, data classification, privacy impact.
- `docs/cost-model.csv`, `docs/value-scorecard.md`: Lab 7 line-item cost model and value scorecard.
- `docs/cost.md`, `docs/runbook.md`, `docs/design/xops-plan.md`, `infra/terraform/README.md`, `infra/ci/train.yml`, `docs/evidence/README.md`, `.gitignore`: CI/CD cost lines and sources, a runbook section for the new alarm, the CodePipeline approval steps and evidence capture, XOps rows, README, train.yml marked superseded.
- Tests: `tests/test_cicd.py`, `tests/test_ci_collect.py`, `tests/test_verify.py`, `tests/test_local_validation.py`.

## Claim

- Claim file: `coord/claims/rj--class-patterns.md`, written by the agent. Paths added later: none.
- Person: commit and push the claim file on its own (`claim: class patterns`) so the board shows it.

## Touched other lanes

- `scripts/ci_collect.py`, `scripts/verify.py`, `scripts/validate-local.ps1`: Caden (MLOps and reliability, `scripts/`).
- `docs/runbook.md`, `docs/design/xops-plan.md`: Caden (MLOps and reliability). Additions only: new alarm section, approval through CodePipeline, evidence capture; new rows in the XOps tables.
- `tests/conftest.py`: shared; append-only.

## Checks

`python scripts/check.py`: lint ok, coord lint ok, scope ok, tests ok (336 passed), security lint ok.
Also: `cfn-lint pipeline.yaml` clean; Terraform fmt, syntax and module-wiring checks clean (no terraform binary in
the agent's workspace); the gates run against locally trained v4 models: 22 pass on a good run, a champion
regression fails `test_the_version_passes_the_promotion_rules[col]`; the buildspec's build and post_build shell run
under `dash` with a fake `aws`: green run rejects nothing, gate failure and pipeline failure both reject what was
registered.

## Decisions

- The build starts the Terraform-managed `panic-training`; it does not upsert the pipeline as the class's buildspec
  did, so a definition change is still reviewed in a Terraform plan. (ADR: none; recorded in `buildspec.yml` header.)
- `pipeline.yaml` is deployed by Terraform (`aws_cloudformation_stack`), so one `tf.ps1 apply` still builds
  everything; the class's `aws cloudformation deploy` command also works (template header).
- CodePipeline triggers only on model-code paths, so app and docs pushes do not retrain.

## Not checked

- Nothing was applied to AWS or run against LocalStack: the agent has no terraform binary and does not touch the
  live account. First apply, first CodePipeline run and the LocalStack run are the hand-tests below.
- `scripts/validate-local.ps1` was reviewed by hand for Windows PowerShell 5.1 (no PowerShell in the workspace).
- MLflow App `panic-mlflow` was CreateFailed on Dec 13; until that is fixed, `panic-training` does not exist and the
  Build stage fails at start-pipeline-execution (the stack itself builds).

## Optional requests

- Caden: authorize the `panic-github` connection once (he owns the GitHub repository). Steps in
  `infra/terraform/README.md`, "CodePipeline (Lab 4)".

## Hand-test

1. `infra\terraform\tf.ps1 plan` → adds module.cicd (bucket, connection, `panic-cicd` stack, subscriptions) and changes nothing that exists.
2. `tf.ps1 apply`, then `tf.ps1 output cicd` → `connection_status = "PENDING"` until Caden authorizes; then AVAILABLE.
3. CodePipeline > `panic-cicd` > Release change → Build green (unit tests, training, `tests/gates` 22 passed), stops at ManualApproval and emails `panic-model-approvals`.
4. `python scripts\verify.py --expect running --out docs\evidence\final-verify-running.txt` → no FAIL lines.
5. `infra\teardown.ps1`, then `python scripts\verify.py --expect paused --out docs\evidence\final-verify-paused.txt` → no FAIL lines.
6. `powershell -ExecutionPolicy Bypass -File scripts\validate-local.ps1` (Docker Desktop running) → `Result: PASSED`, file `docs\evidence\final-localstack-output.txt`.
