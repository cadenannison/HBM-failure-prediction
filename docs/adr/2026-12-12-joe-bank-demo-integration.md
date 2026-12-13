# Score a bank snapshot separately from the scripted replay

- Date: 2026-12-12
- Owner: joe
- Status: proposed
- Stage: develop

## Context

The fleet replay is scripted and keeps its decisions and simulated outcomes in the browser. The IAM-signed prediction API accepts one bank feature snapshot and intentionally does not create an action or audit record. The current approval workflow only accepts alerts created by the hourly scorer. Combining these without an explicit boundary would make a simulated outcome look like a real notification or action.

## Decision

Add a clearly separated on-demand bank snapshot scoring path to the app. Validate the existing prediction payload and response, sign the request on the server, and show the returned model version, score, threshold and alert. The scripted replay remains labeled mock. A prediction is advisory and has no action or SNS side effect.

The approval integration remains a follow-up. A separate authenticated server-side action request should identify the bank and observation time and refer to a trustworthy server-side scoring result; the browser must not be able to invent a score or threshold. The server needs a durable idempotency rule for the same bank and observation and must start the existing `panic-actions` workflow only for a qualifying alert. The existing workflow records the pending approval and publishes through SNS; the decision API uses the signed caller identity. Joe selected the existing operator dashboard with each person's own AWS login for approvals. Decide who can request actions and whether rehearsal notifications are permitted before enabling the entry point. Any change to an existing cross-lane contract follows the repository contract process.

`lambdas/demo_action/app.py` accepts only clearly prefixed demo bank and server identifiers, re-scores the supplied features using the configured bank endpoint and threshold, and uses a stable execution name for the same bank observation. Below-threshold snapshots start no action. The API response reports `STARTED`, not `PENDING_APPROVAL`, because workflow execution and SNS delivery are asynchronous. It is not a replacement for a production telemetry identity: the synthetic IDs and features are provided for demonstration. The dashboard has an experimental form that uses its existing per-operator signer for `POST /demo/actions`; the form is hidden unless explicitly enabled and refuses unsigned mode.

Terraform defines the route, separate Lambda and scoped execution role behind `demo_actions_enabled`, default false, and requires the demo endpoint. Pause removes those optional resources while preserving the log group, audit and any already-running approval workflow; rebuild enables them only with an explicit switch. The independently configured demo endpoint can remain active while paused. SNS subscriptions may receive real demo notifications, so the team must agree on recipients before enabling actions. The configuration and IAM policy require review and have not been applied or validated against AWS.

## Why

The team can test request validation and display behavior without a live model, while preserving the prediction API's existing no-side-effects contract and avoiding false claims about mitigation or notifications.

## Consequences

The app needs server-side AWS credentials permitted to invoke the prediction route and the endpoint URL. Live scoring requires the model and endpoint to be available. Bank scoring alone does not exercise the hourly workflow or create a pending approval; those paths must be tested separately. Operators must decide who can access a hosted app before enabling live scoring.
