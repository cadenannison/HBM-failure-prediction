# Model actions and notifications: review

Updated 2026-12-12. This review distinguishes proposed actions, repository implementation and unverified live behavior.

## Intended policy

`sources/02-final-project/project-overview.md` and `sources/02-final-project/docs/proposal.md` specify the following tiers. They describe predicted risk at a component level; raw correctable and uncorrectable error types are inputs, not themselves the four action tiers.

| At-risk component | Intended response | Approval |
| --- | --- | --- |
| Row | Retire or remap the row, or offline its page | Automatic |
| Column | Offline the pages affected by the column | Automatic |
| Bank | Isolate or spare the bank, or offline its pages | Operator approval |
| Server | Checkpoint and drain the server and move the job | Human approval |

The server model failed the quality gate (`docs/evaluation.md`); the current workflow supports row, col and bank only. Hardware and scheduler integration remain proposed.

## Existing implementation

- `lambdas/score_hour/app.py` scores validated hourly data, compares the score to the level's configured threshold, suppresses repeats and starts `panic-actions` for an unsuppressed alert.
- `statemachine/panic-actions.asl.json` routes row and column alerts to DynamoDB records of automatic actions. For a bank, it invokes the request-approval Lambda and waits up to 24 hours; approve, reject and expiration outcomes are recorded in DynamoDB. These states record the intended action; they do not invoke hardware controls.
- `lambdas/request_approval/app.py` records the pending approval and publishes to the SNS topic when configured. `lambdas/decide/app.py` resumes the waiting workflow after an operator decision.
- `infra/terraform/modules/workflows/main.tf` provisions and connects the scorer, approval and decision Lambdas and state machines; `infra/terraform/modules/monitoring/main.tf` provisions the `panic-alerts` topic and email subscriptions for configured `alert_emails`. A subscription needs a recipient and confirmation; the reviewed plan did not include an email subscription.
- The operator API exposes pending alerts and decisions. `lambdas/predict/app.py` is a separate on-demand bank scoring path: it returns the score, threshold, alert and model version, without starting actions, sending notifications or creating an audit record. The Flask demo app currently returns mock scores.

## Work remaining

1. Review the new demo action's identity, idempotency, authorization and audit behavior with the team. Explicitly decide whether rehearsals may notify a real person. The existing prediction contract remains side-effect free.
2. Configure and confirm the agreed SNS recipient when the team is ready; do not put personal addresses in tracked files. Verify actual notification delivery and approval, rejection and expiry, with fake AWS tests first and an authorized live test later.
3. Coordinate model version and thresholds with RJ and Caden. The demo endpoint and hourly schedule are disabled in the checked-in configuration. Terraform apply previously failed creating the MLflow App; the training pipeline and model endpoint were not in the subsequently provided state list. User reported no endpoints and no in-progress training jobs in the host account and region; other live behavior remains unverified.
4. Prepare the Vercel preview with clearly labeled mock scoring, then connect the Flask backend to the IAM-signed prediction API. Keep credentials on the server. A real prediction alone is not an end-to-end action demo.
5. Caden's separate request in `docs/contracts.md` calls for an `ACTIONS_ENABLED` switch and the scorer's SHA-1 security-lint annotation; these are separate from the on-demand demo design.

## App integration in progress

The app now has a separate bank snapshot panel, a validation boundary and a server-side SigV4 prediction transport. Offline tests exercise that boundary and the existing notification and operator decision Lambdas with fake clients. The panel returns `503` until `PANIC_PREDICTION_URL`, server credentials and the model endpoint are available; it does not create actions. The scripted fleet replay remains separate. See `docs/adr/2026-12-12-joe-bank-demo-integration.md` for the proposed action boundary and security requirements.

Joe chose each operator's own AWS login in the existing operator dashboard. The decision Lambda now rejects API calls that lack a signed AWS caller rather than trusting a supplied approver. `lambdas/demo_action/app.py` is an offline-tested prototype that re-scores a demo-only bank snapshot and starts the existing action workflow only above threshold, with a stable per-observation execution name. No real action or notification has been sent.

Joe ran IAM Policy Autopilot locally and supplied its output. The baseline includes `sagemaker:CallWithBearerToken` on all resources, `sagemaker:InvokeEndpoint` on wildcard endpoint and inference-component ARNs, and both `states:DescribeExecution` and `states:StartExecution` on wildcard state-machine and execution ARNs. The tool warns about a wildcard. Joe repeated generation with service hints; it returned the same baseline, then explicitly authorized local refinement. The draft `infra/iam/lambda-demo-action-policy.json` scopes invocation and execution to the demo endpoint and existing action workflow, and adds the Lambda's CloudWatch Logs permissions; the separate trust file limits assumption to this account and demo Lambda. Joe reported that local `terraform validate` succeeded. The policy and role have not been validated in AWS or applied.

The operator dashboard has a feature-flagged demo-action form, using the operator's existing SigV4 client; the form is hidden by default and cannot submit while unsigned. Terraform now defines its `POST /demo/actions` route and dedicated Lambda behind `demo_actions_enabled = false`; pause disables it and rebuild enables it only on request. The route is not deployed. Offline integration checks use fake clients from dashboard submission through scoring, notification and operator approval. The form has not been tested in a running Streamlit UI or against AWS.

No AWS infrastructure or model was changed by the agent. Terraform definitions and offline tests are evidence of intent, not proof of a successful live run.
