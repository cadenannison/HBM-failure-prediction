# PANIC security and privacy assessment

**Bottom line.** PANIC handles hardware telemetry, not personal data, so the real risks are integrity (someone
changes a model, a threshold or an approval and healthy hardware gets drained, or failing hardware does not) and
availability (scores arrive too late to act on). Every component runs under its own least-privilege role, every
human action goes through IAM-signed requests and lands in an append-only audit table, and nothing in the pipeline can
approve a model. The two biggest open gaps are account hygiene, not design: three team admin users without MFA and
an old lab admin user with a long-lived access key. The class's Lab 5 format: STRIDE threat model, data
classification, privacy impact.

## STRIDE threat model

| Threat | STRIDE | Likelihood | Impact | Mitigation | AWS control (where it lives) |
|---|---|---|---|---|---|
| Someone calls the operator API or POST /predict pretending to be an operator, or approves a bank drain under another name. | Spoofing | M | H | Every route needs a SigV4-signed request; the approver recorded is the signed caller, never a name in the request body. | API Gateway `authorization_type = "AWS_IAM"` (modules/api); `lambdas/decide/app.py` takes the approver from `requestContext.authorizer.iam.userArn` and returns 403 without one. |
| A changed training script or threshold slips a worse model into production, so failing hardware goes unflagged or healthy hardware is drained. | Tampering | M | H | Three gates before serving: the pipeline's lift/recall condition, the CI pytest gates (promotion rules, model contract, champion non-regression), then a person approves. A red build rejects what it registered. | `buildspec.yml`, `tests/gates`, `reliability/approve.py`; Model Registry `PendingManualApproval`. The build only ever sets Rejected (`tests/test_cicd.py` fails if it says Approved), but its role's `UpdateModelPackage` could approve: a person checks every approval with `approve.py` (gap: no IAM condition on the status). |
| Telemetry or features are altered in S3 to hide a failing part or fake one. | Tampering | L | H | Data contract quarantines rows that break the schema; versioned bucket keeps every prior object; writers are scoped by prefix. | Glue job `panic-validate-ingest`; S3 versioning (modules/storage); per-role prefix grants (`infra/iam/*.json`, tested by `tests/test_infra.py`). |
| An operator denies having approved a drain or a model, or a change has no owner. | Repudiation | M | M | Every alert, approval and action is written with who and when; models carry lineage (commit, data, CI build, pipeline execution). | DynamoDB `panic-audit` with point-in-time recovery and `prevent_destroy`; registry `CustomerMetadataProperties` (`scripts/ci_collect.py`); CloudTrail 90-day event history (no dedicated trail: gap). |
| Someone reads the model artifacts or the alert history and learns which parts of the fleet are failing. | Information disclosure | L | M | Private bucket, encrypted at rest; only the roles that need a prefix can read it; no data leaves the account. | S3 public access block (4/4) and SSE-S3 (AES256), both checked by `scripts/verify.py`; DynamoDB encryption at rest (AWS-owned key). |
| CI credentials leak from GitHub and are used against the account. | Information disclosure | L | H | No AWS keys are stored in GitHub. CodePipeline pulls through a CodeConnections app; GitHub Actions signs in with short-lived OIDC tokens limited to `main`. | `aws_codeconnections_connection`, `infra/iam/github-deploy-trust.json` (repo and branch conditions); gitleaks in CI. |
| A burst of requests or a stuck workflow delays the hourly scores past the point where a warning helps. | Denial of service | M | H | Serverless endpoints with capped concurrency; the scorer catches up every unscored hour; freshness SLO with alarms on failed, missed and slow runs. | `endpoint_max_concurrency` (Terraform), `panic-hourly-failed/missed/slow` alarms, SLO 1 in [slo.md](slo.md). API Gateway default throttling only (gap: no per-caller limit). |
| A compromised Lambda or CI job widens its own access. | Elevation of privilege | L | H | One role per component with only its actions and prefixes; roles cannot pass roles they do not need; CodeBuild cannot create or update the training pipeline (Terraform owns it). | `infra/iam/*.json` plus `execution-boundaries.tf`; `tests/test_cicd.py` fails if CodeBuild gains `CreatePipeline`, `UpdatePipeline` or `iam:PassRole`. |
| A person with an admin user and no MFA, or a leaked long-lived key, changes anything. | Elevation of privilege | M | H | Turn on MFA for every human user; delete the lab user's access key; use `aws login` sessions instead of keys. | IAM. **Open:** at last inventory (Dec 13) three PANIC admin users had no MFA and the lab admin user had an active access key. Root has MFA. |

## Data classification

| Asset | Tier | Encryption and why | Who can access | Third-party sharing |
|---|---|---|---|---|
| Calchas training data (`processed/calchas/`) | Public | SSE-S3: published research data, protected only from tampering | SageMaker execution role reads; data role writes | Already public (paper's repository) |
| Simulated live telemetry (`raw/`, `processed/`) | Internal | SSE-S3; no personal data, but a real fleet's version would reveal which hardware is failing | Simulator and Glue write their prefixes; scorer and monitor read | None |
| Feature Store records | Internal | Service-managed encryption online and offline | Glue writes; scorer reads | None |
| Model artifacts and evaluation reports (`artifacts/pipeline/`) | Confidential | SSE-S3, versioned; a model is the team's IP and a tampered one is the main attack | Training writes; CodeBuild and the endpoints read | None |
| Audit log (`panic-audit`) | Confidential | DynamoDB encryption at rest, point-in-time recovery | Approval and decide Lambdas write; API reads | None |
| Alert emails and team identities | Restricted (personal data) | SNS subscriptions; never written to the repo | Account admins | AWS (SNS delivery) only |
| CI/CD artifacts (`panic-dev-cicd-*`) | Internal | SSE-S3, expires after 30 days | CodePipeline and CodeBuild | None |

For a production fleet we would move model artifacts and the audit log to a customer-managed KMS key, so access to
them can be granted and audited separately from the bucket.

## Privacy impact assessment

1. **Personal data inventory.** Telemetry describes memory components (server, bank, row, column, error counts,
   temperatures); it contains no people. The only personal data are team members' names in approvals (the IAM user
   name of the signer) and the email addresses subscribed to alerts.
2. **Lawful basis.** Approver identity is needed for accountability of an operational action (legitimate interest);
   alert emails are given by the team members themselves (consent).
3. **Minimization.** The audit log stores the IAM user name, not a full profile; email addresses live only in SNS
   subscriptions and `terraform.tfvars` on the operator's machine, not in the repository.
4. **Retention and erasure.** Removing an address from `alert_emails` and applying deletes its subscription.
   Approver names stay in the audit log for accountability; point-in-time recovery keeps 35 days of history.
5. **Re-identification risk.** Low: on a real fleet, server IDs could be linked to a customer's workload by the
   operator who already runs it, so the data stays inside the operator's account.
