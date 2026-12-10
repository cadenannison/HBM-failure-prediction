# PANIC on-demand prediction

This Terraform root deploys `POST /predict` to the existing PANIC HTTP API in `us-east-1`. It uses the API's auto-deployed `$default` stage and packages the Lambda from `lambdas/predict/app.py`. The inference path creates no workflow executions or audit records.

The stack creates a dedicated serverless endpoint named `panic-bank-demo` from the existing `panic-bank-v4` SageMaker configuration. The shared `rebuild.ps1` and `teardown.ps1` scripts manage the hourly fleet's endpoints. This stack manages the demo endpoint and prediction route independently, so the hourly scheduler can stay paused.

## Plan and release

Run from the HBM repository root with an MFA-backed AWS CLI profile authorized for the PANIC account. This root uses local Terraform state by default. Use the same state for subsequent releases, or configure the team's shared backend before the first apply.

```powershell
$env:AWS_PROFILE = 'panic'
terraform -chdir=infra/prediction init
terraform -chdir=infra/prediction plan -out=prediction.tfplan
terraform -chdir=infra/prediction apply prediction.tfplan
terraform -chdir=infra/prediction output -raw prediction_url
```

For code releases, commit changes to `lambdas/predict/app.py`, then generate and review a new plan. Terraform detects the ZIP hash change and uploads the new package. The first plan should add the demo endpoint, log group, execution role and policy, Lambda and invocation permission, API integration, and `POST /predict` route. It should not replace the existing API or its stage.

## Request contract

Send an IAM SigV4-signed JSON `POST` to the `prediction_url` output. Use the `execute-api` signing service and `us-east-1` region. The caller needs `execute-api:Invoke` on the `prediction_route_arn` output. The simulator's Flask backend still needs to make and sign this request.

```json
{
  "level": "bank",
  "features": {
    "peak_power": 1.036,
    "aver_power": 1.035,
    "temp": 0.993,
    "ce_row": 1,
    "ce_col": 1,
    "ce_cell": 3,
    "uer_row": 0,
    "uer_col": 0,
    "uer_cell": 0,
    "ueo_row": 0,
    "ueo_col": 0,
    "ueo_cell": 0,
    "all_row": 1,
    "all_col": 1,
    "all_cell": 3,
    "sid_0": 1,
    "sid_1": 0
  }
}
```

The response includes `level`, `score`, `threshold`, `alert`, and `model_version`. Feature values are finite JSON numbers. Replay labels stay in the simulator. If a cold endpoint exceeds the request budget, the app can retry the same snapshot after a `503`.

When the team is finished with the demo, review `terraform -chdir=infra/prediction plan -destroy` using this stack's state. Removing this stack removes its endpoint, new route, and other stack resources. The existing API and saved SageMaker configuration are external dependencies.
