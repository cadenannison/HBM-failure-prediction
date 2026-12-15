# Route all demo alert types through the existing action workflow

- Date: 2026-12-14
- Owner: joe / Joe Gerard
- Status: proposed
- Stage: develop

## Context

The existing `panic-actions` state machine already handles all three levels. The hourly scorer starts its row,
column and bank branches, but the interactive demo starts only bank approvals. Row/column demo scores are now
real; their above-threshold alerts should also start the existing AWS workflows.

## Decision

Extend the existing signed `POST /demo/actions` Lambda to accept `demo-bank-`, `demo-row-` and `demo-col-`
identities. Derive the level from that identifier, require its exact feature schema and compute the score on the
matching model endpoint. Terraform supplies the same row/column configuration used by `/predict`, and extends
the demo-action role to invoke only those two additional endpoints. Retain the bank configuration and request
shape. Above threshold, start the existing state machine with that level and a deterministic observation ID.

Have the browser supply stable observation identities for every replay type when action mode is enabled.
Prevalidate the complete batch, enforce the shared hosted budget, and return execution receipts. A started
row/column workflow stops that replay and is displayed as an AWS workflow start without a bank approval dialog.
The row and column branches continue to write their existing automatic audit records; bank continues to wait
for human approval. A start receipt does not assert workflow completion or physical memory repair.

Retain advisory row/column requests that contain no observation identity fields for compatibility with the
previous browser during AWS-first deployment. Partial identities are rejected. The updated browser always
includes identities in action mode. Prediction-only mode and the separate manual bank form remain advisory.

## Why

The requested workflow branches already exist and are deployed. Reusing the existing route, state machine,
action flag and caller permissions makes row/column demo alerts persistent AWS events without creating cloud
resources or introducing another approval mechanism. Fresh inference prevents caller-forged risk scores.

## Consequences

Deploy the AWS Lambda configuration, code and IAM policy before the updated Vercel app. No new Vercel environment
variable is needed. Row/column still require the live endpoints to be running. All workflow starts consume the
existing shared cap; a batch is checked conservatively for the maximum number of possible starts. Row/column
do not send bank approval emails. Synthetic inputs, failure outcomes, physical actions and savings behavior
remain outside this change. No Step Functions states, fixed status names or approval contracts change.
