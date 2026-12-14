# Claim: Scheduled and drift-triggered retraining (Terraform)

owner: caden
agent: claude
claimed_by: agent
branch: caden/retrain-triggers
stage: develop
issue: (none)
started: 2026-12-12
expires: 2026-12-14
tests: add
paths:
- infra/terraform/modules/retraining/**
- infra/iam/retrain-trigger-trust.json
- infra/iam/retrain-trigger-policy.json
- infra/terraform/environments/dev/main.tf
- infra/terraform/environments/dev/variables.tf
- infra/terraform/environments/dev/terraform.tfvars
- tests/test_infra.py
- docs/design/xops-plan.md
- docs/runbook.md
- docs/adr/2026-12-12-caden-retrain-triggers.md
- coord/log/2026-12-12-caden--retrain-triggers.md
