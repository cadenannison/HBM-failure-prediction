# Live demo: decisions and outstanding work

Updated 2026-12-12. Owner: Joe (app and business). This is a planning and handoff record; it does not assert the live AWS state.

## Goal and existing design

The team plan calls for a live app using the real endpoint and workflow. The build plan describes replaying telemetry, showing risk, and approving an action. See `sources/02-final-project/docs/team-plan.md` and `sources/02-final-project/docs/build-plan.md`.

- The Flask fleet simulator currently returns scripted scores and outcomes (`app/app.py`).
- IAM-signed `POST /predict` invokes `panic-predict`, which invokes the bank SageMaker demo endpoint and returns score, threshold, alert and model version (`app/README.md`, `lambdas/predict/app.py`). It does not start an action or create an audit record.
- The hourly scorer is a separate path: it scores accepted features and starts `panic-actions` for alerts. That workflow records automatic row and column outcomes; bank alerts call `panic-request-approval`, which records a pending decision and publishes to SNS when a topic is configured. An operator can approve or reject through the API. The workflow records actions; it does not operate actual hardware (`statemachine/panic-actions.asl.json`, `lambdas/request_approval/app.py`).
- The server model did not pass the gate. Do not present server-level prediction or hardware remediation as implemented.

## Agreed working approach

- Joe wants the app to use the real prediction endpoint, with decision logic and a notification or approval demonstration. The exact connection between on-demand predictions and the existing action workflow remains to be designed; do not imply that it already exists.
- Joe requests a plan before infrastructure work and approval for each Terraform command before it runs. No Terraform command has been run in this work.
- Keep replay labels and simulated outcomes identified as such. Demonstrate separately which steps invoke real AWS services.

## Infrastructure plan for review

1. Confirm with RJ the host account, Terraform state and approved bank model version and threshold. The checked-in `infra/terraform/environments/dev/terraform.tfvars` has `paused = true`, `demo_endpoint = false`, and zero thresholds; it is desired configuration, not evidence of live state. Do not substitute the historical v4 threshold without verifying the model in this account.
2. Review the prerequisites in `infra/terraform/README.md` and prepare the desired configuration. The endpoint may run while the hourly system remains paused. Endpoint creation can incur AWS charges. Terraform manages the whole stack, so inspect the full plan for unrelated changes, replacements and deletions.
3. Obtain Joe's approval separately before each Terraform command, starting with `terraform -chdir=infra/terraform/environments/dev init -input=false` if initialization is needed. Initialization can contact the configured backend and providers and write local Terraform metadata. Ask again before a full `terraform plan` and before any `terraform apply`; review the actual plan before considering apply. The repository's agent working agreement prohibits agents from operating the live account and infrastructure scripts, so a person must perform those operations unless that rule is explicitly superseded for the work and the execution guard permits it. Do not bypass a guard rejection.
4. Once deployed, a person verifies the output URL and invokes the signed API using an approved bank snapshot, checking the score, threshold, model version and failure behavior. No live verification has yet occurred.

## Outstanding app and decision work

1. Map a replay snapshot to the exact bank feature fields and send a SigV4-signed request from the Flask server; keep credentials out of the browser. Handle unavailable/cold endpoints without advancing the replay as though scoring succeeded. Preserve a clearly labeled mock mode for rehearsal.
2. Agree how a demo alert should create a real pending action. Define identity, idempotency, authorization and audit behavior, and whether SNS notifications should be sent during rehearsals. The existing prediction contract deliberately has no side effects; changing it is a contract/architecture decision, not an assumed extension. Reuse the existing approval workflow when an appropriate action exists.
3. Add meaningful offline tests for success, endpoint failures, thresholds and action/approval behavior; run the repository checks. A person verifies the live path with the team.
4. Write a timed demo script and record evidence, including score source, operator decision and audit outcome. Agree with RJ and Caden on model, thresholds, notification recipients and demo scope.

## Status

Joe ran `terraform -chdir=infra/terraform/environments/dev init -input=false`; initialization failed because S3 returned `NoSuchBucket` for `panic-tfstate-701145280839`. The identity used and the current account state have not been verified. RJ's December 10 hand-back says the new-account Terraform stack was not applied or tested against AWS; confirm with RJ whether this is still true before creating or recreating a state bucket. The separate `infra/terraform/bootstrap` root defines that bucket, but must not be applied until the account and any existing state are understood and the plan is reviewed.

No endpoint deployment, app integration, notification changes or live tests have been performed in this work. No system behavior has been changed; any later architectural decision needs the repository's ADR and contract process where applicable.
