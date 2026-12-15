# Locally signed bank replay actions

- Date: 2026-12-14
- Owner: joe
- Status: proposed
- Stage: develop

## Context

The demo needs a synthetic bank observation to produce a real model score and, above threshold, the existing AWS approval workflow and SNS notification. A separate demo-action Lambda already validates demo identifiers, re-scores the inputs, and starts the workflow idempotently, but its optional route is not deployed.

## Decision

When explicitly enabled on a loopback-only Flask instance with an AWS profile, send the bank replay observation to the IAM-signed demo-action route. Restrict action requests to same-origin local requests and reject proxied requests. Generate a stable observation identity for each replay hour; retry with the same identity. Show `STARTED` only as a workflow start, then observe the real pending request. Do not invoke the simulated approval dialog for that started workflow. Default mode remains prediction-only.

## Why

This exercises the real model and workflow using the local operator's AWS credential chain without granting a public Vercel page permission to send emails. It preserves the side-effect-free `/predict` contract and does not invent an email-delivered status.

## Consequences

The AWS demo-action route, IAM permissions and email subscribers must be reviewed and enabled by a person before live use. Local action mode does not work on Vercel or supply per-user hosted authentication. Row and column replay remains scripted, and the displayed simulated hardware outcome is not a real hardware intervention. A timed-out request can have an unknown AWS outcome; check the audit and pending list before retrying.

## Addendum 2026-12-14: hosted copy behind a shared password

Status: proposed. This supersedes the local-only limit above for the class demo, at Joe's direction ("password protect the page, the less overhead the better").

### Decision

A hosted copy may run the same real bank actions when all of these hold: `DEMO_PASSWORD` is set and the visitor has signed in with it, `PANIC_HOSTED_DEMO_ACTIONS=1`, and `PANIC_API_URL` is set. Sign-in is a signed, expiring (8 hour) cookie derived from the password, so it works across serverless instances and a new password signs everyone out. A copy that has AWS settings but no password refuses every non-loopback request. Visitors can also approve or reject pending requests through `POST /api/live/decision`, but only for IDs matching `demo-bank-...`; real fleet requests stay with the signed operator dashboard. The server ignores any approver the browser sends. Hosted workflow starts and action calls are capped per hour (defaults 6 and 120), so a visitor cannot send unlimited email.

### Why

The professor needs to try the demo without an AWS login. A shared password keeps the open web out, while the guardrails (demo-only identity, `demo-bank-` prefix, caps, same-origin check) bound what someone who knows it can do.

### Consequences

- Everyone with the password acts as one identity. The audit log shows the demo user as approver, not a person. This is not operator authentication and must not front real operations.
- Caps and the sign-in throttle are per server process, so on Vercel they are best effort.
- The password and the demo user's keys are secrets: Vercel environment variables only, never the repository. Rotate or delete both after the demo.
- A person must apply the reviewed Terraform (`demo_actions_enabled`, `demo_endpoint`), set and confirm `alert_emails`, and create the demo IAM user. This change did not touch the AWS account.

### Demo IAM user (Terraform, behind `demo_actions_enabled`)

`infra/terraform/modules/api/main.tf` creates `panic-demo-app` (path `/panic-demo/`) and an inline policy that allows `execute-api:Invoke` on exactly six routes: `GET /summary`, `/alerts`, `/scores` and `POST /predict`, `/demo/actions`, `/decisions`. Nothing else. It exists only while `demo_actions_enabled = true`, so the existing pause and teardown switch removes it (`force_destroy` also removes any access key a person made by hand).

Terraform deliberately creates **no access key**: the secret would be written to the state file. A person makes it after the apply and pastes it straight into Vercel (commands in `app/README.md`).

`panic-decide` refuses this identity for any request whose `entity_id` does not start with `demo-bank-` (`DEMO_CALLER` in `lambdas/decide/app.py`, a constant so no environment variable or contract changes). So a leaked demo key can score and start demo workflows, but it cannot approve a real fleet bank. Named operators are unaffected.

### Known limits

- Everyone with the password acts as `panic-demo-app`; the audit log shows that user, not a person.
- Caps and the sign-in throttle are per server process. The sign-in lock is global (60 failures in ten minutes locks everyone out for that window), which also means someone can lock the demo out; wait it out or redeploy.
- Browser assets live in `app/static/` (not `app/public/`, which Vercel serves from its CDN without the password), so Flask serves them behind the gate.
- Hosted demo decisions use the demo identity. Real fleet requests are still decided in the signed operator dashboard.
