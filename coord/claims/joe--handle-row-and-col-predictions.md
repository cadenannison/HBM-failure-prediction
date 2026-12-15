# Claim: Real predictions for bank row and column

owner: joe
agent: claude
claimed_by: agent
branch: joe/handle-row-and-col-predictions
stage: develop
issue: (none)
started: 2026-12-14
expires: 2026-12-16
tests: new-only
paths:
- lambdas/predict/app.py
- app/app.py
- app/bank_scoring.py
- app/static/fleet.js
- app/templates/index.html
- app/README.md
- infra/iam/lambda-predict-policy.json
- infra/terraform/modules/predict/main.tf
- infra/terraform/environments/dev/main.tf
- tests/test_multilevel_predictions.py
- docs/adr/2026-12-14-joe-multilevel-predictions.md
