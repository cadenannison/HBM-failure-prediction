# Use the deployed model for every demo error type

- Date: 2026-12-14
- Owner: joe / Joe Gerard
- Status: proposed
- Stage: develop

## Context

The interactive demo called a real model only for bank replays. Row, column, miss and false-alarm replays used
scripted scores even though the row and column models and their feature schemas already existed.

## Decision

Accept `bank`, `row` and `col` on `POST /predict`. Select each endpoint, feature order and trained threshold from
Lambda configuration supplied by Terraform. Retain the bank environment settings; supply row/column models in
`ADDITIONAL_MODELS`. Read feature order from the existing Feature Store schemas and thresholds from the selected
live version's `model_thresholds`. Extend the Lambda's IAM policy to the two existing row and column endpoints.

Use `panic-bank-demo` for bank and existing `panic-row`/`panic-col` for row/column. Build complete synthetic
feature snapshots on the app server and use real predictions for every interactive replay, including the
low-error and temporary-spike rehearsals. Map the UI's `column` to model level `col`. Return the actual score,
threshold and model version to the existing browser renderer. Prediction errors stop replay without a fake score.

Keep simulated failure outcomes, simulated row/column actions, and the existing opt-in bank approval workflow.
The standalone bank snapshot form and explicit legacy mock endpoint retain their existing purposes.

## Why

All three models already serve the desired prediction types. Routing to them and validating their schemas is
sufficient; new endpoints, training, dependencies, hardware actions and approval mechanisms are unnecessary.
Keeping the bank settings also preserves compatibility with the existing bank deployment and demo-action Lambda.

## Consequences

Row/column interactive scoring requires an unpaused fleet because those live endpoints are removed while paused.
Bank retains its demo endpoint's paused availability. Miss/false-alarm input traces no longer guarantee an alert
outcome; the model determines it, while the simulator still determines failure truth separately. Apply AWS changes
before redeploying the Vercel app. No new cloud resources or fixed contract names are introduced.
