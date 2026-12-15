# Approval dialogs in the fleet demo

- Date: 2026-12-14
- Owner: joe
- Status: proposed
- Stage: develop

## Context

Bank approvals appeared in the rehearsal sidebar, making them easy to miss as the simulation continued.

## Decision

Show a blocking dialog for each rehearsal approval and pause replay while a decision is pending. Poll the existing read-only pending-alert API every 30 seconds and show a separate view-only dialog when a live pending request is first observed.

## Why

An explicit interruption makes the human decision visible and gives the presenter time to decide before the simulated failure proceeds.

## Consequences

Rehearsal choices remain simulated. Live notices do not submit decisions; operators use the signed dashboard for actual approvals. Live notices can be delayed by the polling interval or connectivity, and polling adds read requests. Multiple rehearsal requests are handled sequentially.
