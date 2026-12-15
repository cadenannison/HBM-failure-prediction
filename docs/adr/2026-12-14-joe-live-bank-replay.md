# Score bank rehearsal snapshots with the prediction API

- Date: 2026-12-14
- Owner: joe
- Status: proposed
- Stage: develop

## Context

The operator expected the bank scenario to call the deployed bank prediction Lambda. The existing replay instead returned a fixed score trace. The prediction route is advisory and does not start an action or send notifications.

## Decision

Send each synthetic bank snapshot to the existing IAM-signed prediction API and display its returned score, threshold and model version. Stop the replay if prediction fails, with no fallback score. Keep its final failure and approval outcome explicitly simulated; row, column and other rehearsal scores remain scripted. Retain the legacy mock route for existing callers.

## Why

This exercises real bank model inference without changing the existing prediction contract or suggesting that a workflow or email was created.

## Consequences

The AWS prediction URL and credentials are required for bank replay, and synthetic inputs do not guarantee an alert at a particular step. The real action and notification path remains a separate deployment and integration task; its existing security and recipient reviews still apply.
