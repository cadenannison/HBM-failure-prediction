# Claim: Prep step in the training pipeline

owner: caden
agent: claude
claimed_by: agent
branch: caden/prep
stage: prepare
issue: (none)
started: 2026-12-10
expires: 2026-12-12
tests: modify
paths:
- ml/prep.py
- ml/make_pipeline.py
- ml/pipeline.json
- infra/train.ps1
- infra/ci/train.yml
- infra/iam/github-deploy-policy.json
- docs/adr/0002-train-on-calchas-not-the-offline-store.md
- tests/test_pipeline_contract.py
- tests/test_prep.py
