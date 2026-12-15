# Count approved live bank savings

Branch: joe/app-updates-and-deployment · Agent: codex · Stage: develop · Issue: none

## Changed

- `app/static/fleet.js`: adds one avoided crash to the existing $65K estimate after an AWS-confirmed approval for the matching session replay, with a per-run flag to prevent duplicate credit.
- `app/README.md`: documents when the live bank approval adds illustrative savings.
- `coord/claims/joe--app-updates-and-deployment.md`: updates the task and stage, preserving existing paths.
- `coord/log/2026-12-14-joe--app-updates-and-deployment.md`: records the change and verification; earlier reviews remain below.

## Claim

- Claim: `coord/claims/joe--app-updates-and-deployment.md`, written by agent. Paths added later: none.
- Person: commit and push the claim file separately (`claim: Count approved live bank savings`).

## Touched other lanes

- None.

## Checks

- `build/check-venv/Scripts/python.exe scripts/check.py`: 402 tests passed in 98.72s; lint, coordination and scope passed. Final security result pending below.

## Decisions

- Apply the existing illustrative $65K-per-avoided-crash rule to confirmed live demo approvals. Only the matching current-session replay receives credit, once; rejection and failed requests add nothing. This fixes missing display accounting without changing the savings assumption or AWS behavior. ADR: none.

## Not checked

- Browser and live AWS rehearsal; no live AWS calls made. The duplicate guard was reviewed in code; the existing Python checks do not execute this JavaScript accounting path.

## Optional requests

- None.

## Hand-test

1. In an enabled live-action session, inject a bank and approve its pending request: expect MITIGATED and an immediate $65K increase in Est. avoided cost.
2. Approve a second bank replay: expect another $65K; rehandling the first replay must not add credit twice.
3. Keep a bank in service or encounter a failed decision request: expect no increase. Reset session: expect $0.

---

# Final Vercel demo review

Branch: joe/app-updates-and-deployment · Agent: codex · Stage: evaluate · Issue: none

## Changed

- `coord/log/2026-12-14-joe--app-updates-and-deployment.md`: records this review; earlier hand-backs remain below.
- `coord/claims/joe--app-updates-and-deployment.md`: updates task and stage for this review; existing claimed paths are preserved. No application or infrastructure code changed in this review.

## Findings

1. `app/static/fleet.js:353` finishes a real bank replay as soon as its workflow starts, bypassing the failure accounting below. `applyLiveDecision` at line 109 changes the tile but never updates totals. Approving a live bank leaves Caught early and Est. avoided cost at zero. Record the completed outcome once, with explicitly defined simulated warning timing, or label these metrics as scripted-replay-only.
2. `app/app.py:22` uses Flask's built-in static folder for assets. Vercel's current Flask documentation advises against this and recommends `public/**` (https://vercel.com/docs/frameworks/backend/flask#serving-static-assets). This is a deployment compatibility concern, not a reproduced Vercel failure. Verify both assets on a preview; use public/assets for these non-sensitive files or explicit authenticated application routes if necessary. Earlier advice that this configuration was unquestionably ready was too categorical.

## Claim

- Claim: `coord/claims/joe--app-updates-and-deployment.md`, written by agent; no paths added in this review.
- Person: commit and push the claim file separately (`claim: Final Vercel demo review`).

## Touched other lanes

- None.

## Checks

- `build/check-venv/Scripts/python.exe scripts/check.py`: Summary: lint ok, coord lint ok, scope FAILED, tests ok, security lint ok. Tests: 402 passed in 159.87s.
- Scope fails on the pre-existing `infra/terraform/environments/dev/.terraform.lock.hcl` change outside the branch claim; this review did not edit or claim it.
- Subsequent `build/check-venv/Scripts/python.exe scripts/check.py --fast`: Summary: lint ok, coord lint ok, scope ok. Other working-tree changes were committed externally during this review; final status shows only this review log modified. The earlier scope failure is cleared.
- Default `python scripts/check.py` also lacks Ruff and pytest; the existing check environment above ran both successfully. No dependencies installed.

## Decisions

- Review only; recommendations were not implemented. ADR: none.

## Not checked

- Actual Vercel build, browser rendering, signed live AWS integration and email delivery; no live AWS requests made. The totals finding is from code inspection; existing tests do not exercise its browser behavior.

## Optional requests

- None.

## Hand-test

1. On a Vercel preview, sign in and request `/assets/fleet.js` and `/assets/fleet.css`: expect successful responses with appropriate content types and a working styled fleet page.
2. With hosted actions configured, inject a bank and approve its pending request: expect an AWS-recorded decision and a mitigated tile; currently Caught early and Est. avoided cost do not update (finding 1).
3. In a private window, request `/api/live`: expect 401 before sign-in; then rehearse scoring and a demo decision after sign-in.

---

# Live AWS fleet dashboard

Branch: joe/app-updates-and-deployment · Agent: codex · Stage: develop · Issue: none

## Changed

- `app/bank_scoring.py`: signs allowlisted read-only requests to the operator API using server credentials.
- `app/app.py`: aggregates AWS scores, summaries and pending approvals at the live dashboard route.
- `app/templates/index.html`: adds a live-data section and distinguishes it from the scripted rehearsal.
- `app/public/assets/fleet.js`: displays live scores and pending approvals, and reports unavailable data without substituting mock values.
- `app/README.md`: documents live API configuration, hosted access restrictions and the replay boundary.
- `tests/test_live_dashboard.py`: covers signed requests, destination restrictions, aggregation and unavailable-service behavior.
- `docs/adr/2026-12-14-joe-live-fleet-dashboard.md`: records the proposed live dashboard design.
- `coord/log/2026-12-14-joe--app-updates-and-deployment.md`: records this hand-back.

## Claim

- `coord/claims/joe--app-updates-and-deployment.md`: removed the four old Terraform paths at Joe's direction; added `tests/test_live_dashboard.py`, `docs/adr/2026-12-14-joe-live-fleet-dashboard.md`, and this hand-back. Joe reports committing and pushing the updated claim separately (`claim: Live AWS fleet dashboard`).

## Touched other lanes

- `docs/adr/2026-12-14-joe-live-fleet-dashboard.md`: Caden, MLOps and reliability.

## Checks

- `python scripts/check.py`: Summary: lint FAILED, coord lint ok, scope ok, tests FAILED, security lint ok. The default Python lacks Ruff and pytest.
- `build/check-venv/Scripts/python.exe scripts/check.py`: lint, coordination and scope passed; the full test run was interrupted after reaching more than 80%, so it did not reach security lint or produce a summary. No test failures were reported before interruption.
- Targeted offline tests: `tests/test_live_dashboard.py`, 6 passed.
- Live read-only check: signed `/scores`, `/summary`, and `/alerts` returned HTTP 200; the Flask `/api/live` route returned HTTP 200 and 15 results for each of row, column and bank. The AWS CLI login credentials were passed only in memory to the probe.

## Decisions

- Keep the rehearsal explicitly scripted; show the deployed model scores separately. Proposed ADR: `docs/adr/2026-12-14-joe-live-fleet-dashboard.md`.
- Restrict signing to fixed read-only routes on API Gateway hosts in us-east-1; expose no operator decision action from this panel.

## Not checked

- Vercel deployment, hosted access control, hosted credentials, browser presentation and on-demand live prediction were not verified. The local test Python lacks the optional login-profile CRT provider; the live probe used the AWS CLI's existing authenticated session.

## Optional requests

- none.

## Hand-test

1. Run Flask as described in `app/README.md` with no `PANIC_API_URL` → the live section reports unavailable; the scripted rehearsal still works.
2. Set `PANIC_API_URL` to the deployed API base URL and use a valid AWS credential chain with read-route invoke permissions → the live section displays the latest scores, action counts and pending approvals.
3. Restrict Vercel access and configure server-side credentials before enabling the live API → authorized visitors can see data without receiving credentials in their browser.

## Frontend clarity follow-up

- `app/templates/index.html`: distinguishes live model scores from the scripted rehearsal and explains that each rehearsal tile represents a server.
- `app/public/assets/fleet.js`: labels server tiles with full IDs, identifies the selected server, and groups live scores into level-specific cards.
- `app/public/assets/fleet.css`: styles server racks and icons, live-score cards, section labels, and responsive layouts.
- `coord/claims/joe--app-updates-and-deployment.md`: added `app/public/assets/fleet.css`; Joe should commit and push the updated claim separately (`claim: Live AWS fleet dashboard`).
- `coord/log/2026-12-14-joe--app-updates-and-deployment.md`: records this follow-up. Touched other lanes: none.
- `python scripts/check.py`: Summary: lint FAILED, coord lint ok, scope ok, tests FAILED, security lint ok. The default Python lacks Ruff and pytest. `tests/test_live_dashboard.py` in the existing check environment: 6 passed.
- Decision: label unscored rehearsal servers as having no alert rather than claiming they are healthy; retain the existing scripted behavior. ADR: none. No AWS calls were made for this follow-up; no optional request was written.
- Not checked: visual browser inspection was unavailable because the browser access host could not be reached.
- Hand-test: 1. Start the app and confirm the live and rehearsal sections are clearly distinguished. 2. Select a server tile and confirm its ID appears in the selected-server line and scenario selector. 3. Inject a scenario and step forward to see status colors and labels change. 4. Resize to a narrow screen and confirm racks and live cards remain legible.

## Sidebar follow-up

- `app/templates/index.html`: puts the rehearsal event log first in the sidebar and moves the manual bank snapshot form below the rehearsal controls, with a clearer explanation of its purpose.
- `coord/log/2026-12-14-joe--app-updates-and-deployment.md`: records this follow-up.
- Claim: `coord/claims/joe--app-updates-and-deployment.md`; no paths added in this follow-up. Joe should commit and push the earlier claim update separately (`claim: Live AWS fleet dashboard`). Touched other lanes: none.
- `python scripts/check.py`: Summary: lint FAILED, coord lint ok, scope ok, tests FAILED, security lint ok. Default Python lacks Ruff and pytest.
- Decision: prioritize the rehearsal log while retaining the separate manual prediction form. ADR: none. Browser inspection was unavailable; no AWS calls or optional requests.
- Hand-test: 1. Start the app and confirm the rehearsal event log appears above failure controls. 2. Inject a scenario and step forward → events appear in the top log. 3. Use the bank snapshot form below the controls → its existing scoring behavior remains available.

## Approval dialog follow-up

- `app/templates/index.html` and `app/public/assets/fleet.css`: provide distinct modal dialogs for simulated decisions and live approval notices.
- `app/public/assets/fleet.js`: pauses replay for each simulated bank decision, queues simultaneous requests, and polls live pending approvals every 30 seconds for view-only notices.
- `app/app.py`: exposes a no-cache read-only pending-approval route using the existing signed operator API client.
- `app/README.md`: documents dialog behavior, polling and the real-decision boundary.
- `tests/test_approval_modal.py`: checks the read-only poll route and its unavailable-service response with fake clients. A separate one-off Node.js DOM stub check exercised the modal queue, paused playback and notice deduplication without adding Node.js as a repository test dependency.
- `docs/adr/2026-12-14-joe-approval-dialog.md`: records the proposed pause and notification behavior.
- `coord/log/2026-12-14-joe--app-updates-and-deployment.md`: records this follow-up.
- Claim: `coord/claims/joe--app-updates-and-deployment.md`; added `tests/test_approval_modal.py` and `docs/adr/2026-12-14-joe-approval-dialog.md`. Joe should commit and push the updated claim separately (`claim: Live AWS fleet dashboard`).
- Touched other lanes: `docs/adr/2026-12-14-joe-approval-dialog.md` belongs to Caden (MLOps and reliability).
- `python scripts/check.py`: Summary: lint FAILED, coord lint ok, scope ok, tests FAILED, security lint ok. The default Python lacks Ruff and pytest. `tests/test_approval_modal.py` in the check environment: 2 passed.
- Decision: stop rehearsal time during a simulated approval, and alert on live requests without implying a decision was submitted. ADR: `docs/adr/2026-12-14-joe-approval-dialog.md` (proposed). No optional requests.
- Not checked: browser visual inspection and the deployed live approval flow; no AWS calls were made for this follow-up. Live polling detects up to 20 currently returned requests and can be delayed by connectivity.
- Hand-test: 1. Inject a bank failure and step until the threshold → a simulated approval dialog appears and playback stops. 2. Approve or reject → the dialog closes and playback continues; multiple requests are presented in turn. 3. With a live pending request and configured credentials → a view-only AWS notice appears on the initial refresh or within 30 seconds; the real decision remains in the signed operator dashboard.

## Live bank replay follow-up

- `app/app.py`: adds a replay endpoint that scores synthetic bank features through the existing prediction transport without a fake fallback; other scenarios retain scripted scores.
- `app/public/assets/fleet.js`: calls the replay endpoint and displays whether the selected score came from AWS, including the returned model version.
- `app/templates/index.html` and `app/README.md`: distinguish live bank scores from synthetic inputs and simulated outcomes, and explain the AWS configuration requirement.
- `tests/test_live_bank_replay.py`: verifies the model request excludes outcome labels, returns the model score and fails closed if prediction is unavailable.
- `docs/adr/2026-12-14-joe-live-bank-replay.md`: proposes the updated replay and preserves the prediction route's side-effect-free contract.
- `coord/log/2026-12-14-joe--app-updates-and-deployment.md`: records this follow-up.
- Claim: `coord/claims/joe--app-updates-and-deployment.md`; added `tests/test_live_bank_replay.py` and `docs/adr/2026-12-14-joe-live-bank-replay.md`. Joe should commit and push the updated claim separately (`claim: Live AWS fleet dashboard`).
- Touched other lanes: `docs/adr/2026-12-14-joe-live-bank-replay.md` belongs to Caden (MLOps and reliability).
- `python scripts/check.py`: Summary: lint FAILED, coord lint ok, scope ok, tests FAILED, security lint ok. The default Python lacks Ruff and pytest. The check environment passed `tests/test_live_bank_replay.py` (3) and `tests/test_demo_bank_scoring.py` (18).
- Decision: send synthetic features, not replay outcome labels, to the real bank model; retain legacy mock scoring for existing callers and identify the other scripted scenarios. ADR: `docs/adr/2026-12-14-joe-live-bank-replay.md` (proposed). No optional requests.
- Not checked: the bank replay against live AWS or visually in a browser; no AWS calls were made for this follow-up. The prediction route cannot create an action or send email; the separate demo-action route was not deployed when last inspected. Row and column live inference is still outstanding.
- Hand-test: 1. Configure `PANIC_PREDICTION_URL` and authorized server credentials, select bank and step → the selection displays the returned AWS model version and score. 2. Stop or misconfigure prediction → the replay reports failure without advancing or inventing a score. 3. If a prediction crosses threshold → the simulated approval is labeled as such; it does not send email or make a live decision.

## Real notifications investigation

- `ACTION_REVIEW.md`: records the deployed action routing, SNS subscription and metric evidence, missing deployed demo-action route, and a concrete integration and verification plan for individually authenticated operators.
- `coord/log/2026-12-14-joe--app-updates-and-deployment.md`: records this follow-up.
- Claim: `coord/claims/joe--app-updates-and-deployment.md`; no paths added. Joe should commit and push any remaining claim update separately (`claim: Live AWS fleet dashboard`). Touched other lanes: none.
- `python scripts/check.py`: Summary: lint FAILED, coord lint ok, scope ok, tests FAILED, security lint ok. The default Python lacks Ruff and pytest. Existing fake-AWS checks passed: demo action 9, demo-action client 7, bank approval 3, and action infrastructure 4.
- Decision: use each operator's AWS identity, as Joe selected, and do not sign decisions with the Vercel server's shared read credential. The existing app has no per-operator Vercel credential flow; no changes were made to app auth or real action execution. ADR: none for this investigation. No optional request.
- Not checked: actual inbox appearance, deployed Lambda package contents, Vercel authentication, or a live demo-action request; the route was absent from the deployed API at inspection. No AWS resources were modified or messages sent. SNS metrics are topic aggregates, so the message correlation is inferred from timing.
- Hand-test: 1. In the AWS console, inspect the running bank action and its pending record → the workflow is at its approval step. 2. Check the configured recipients' inboxes for the alert around Dec 14 at 20:07 Mountain → each can confirm receipt. 3. Review `ACTION_REVIEW.md` and the optional Terraform plan → the route, identity, scope and verification steps are concrete before a person deploys anything.

## Signed operator dashboard follow-up

- `app/dashboard.py`: reports an API error when pending approvals cannot be loaded instead of incorrectly saying the queue is empty.
- `app/README.md`: documents starting the signed operator dashboard with an AWS profile and handling the real pending request.
- `coord/log/2026-12-14-joe--app-updates-and-deployment.md`: records this follow-up.
- Claim: `coord/claims/joe--app-updates-and-deployment.md`; no paths added. Joe should commit and push any outstanding claim update separately (`claim: Live AWS fleet dashboard`). Touched other lanes: none.
- `python scripts/check.py`: Summary: lint FAILED, coord lint ok, scope ok, tests FAILED, security lint ok. The default Python lacks Ruff and pytest.
- Decision: use the existing individually signed operator dashboard for real decisions rather than the simulated Flask modal. ADR: none. No optional requests.
- Not checked: dashboard runtime and live decision. Available Python environments lack Streamlit and the AWS login provider (`awscrt`); no packages were installed. No AWS changes or decisions were made.
- Hand-test: 1. Start the Streamlit dashboard with an authorized signed AWS profile as documented in `app/README.md` → real pending approvals load. 2. If the API cannot be reached → the dashboard shows an error rather than claiming no approval is pending. 3. A person decides a suitable pending request → the AWS audit log records the decision and the signed identity.

## Real bank notification replay

- `app/demo_action_client.py`: signs and sends validated demo action requests to the existing allowlisted IAM API route, treating duplicate or unknown outcomes explicitly.
- `app/app.py`: routes the bank replay through real action scoring only in explicitly enabled, same-origin, unproxied loopback mode with a configured AWS profile; remote calls do not start actions.
- `app/templates/index.html` and `app/public/assets/fleet.js`: explain the enabled mode, keep a stable per-observation retry identity, and show a workflow start without presenting a simulated decision or claiming email delivery.
- `app/README.md` and `ACTION_REVIEW.md`: explain the local mode, deployment prerequisite, delivery verification, and the remaining hosted identity gap.
- `tests/test_replay_action.py`: checks signing, local and origin gates, retry identity, below-threshold and duplicate behavior, and app → actual action and approval code → fake SNS.
- `docs/adr/2026-12-14-joe-replay-action.md`: proposes local signed action integration and its limitations.
- `coord/log/2026-12-14-joe--app-updates-and-deployment.md`: records this follow-up.
- Claim: `coord/claims/joe--app-updates-and-deployment.md`; added `tests/test_replay_action.py` and `docs/adr/2026-12-14-joe-replay-action.md`. Joe should commit and push the updated claim separately (`claim: Live AWS fleet dashboard`).
- Touched other lanes: `docs/adr/2026-12-14-joe-replay-action.md` belongs to Caden (MLOps and reliability).
- `python scripts/check.py`: Summary: lint FAILED, coord lint ok, scope ok, tests FAILED, security lint ok (default Python lacks Ruff and pytest). In the check environment `scripts/check.py --fast` passed all three checks; `test_replay_action.py` 7 passed, `test_live_bank_replay.py` 3 passed, `test_demo_action_client.py` 7 passed, `test_demo_bank_scoring.py` 18 passed.
- Decision: use an explicitly enabled local operator's AWS credential chain for demo-triggered real workflows; keep hosted action mode disabled pending an appropriate authentication design. ADR: `docs/adr/2026-12-14-joe-replay-action.md` (proposed). No optional requests.
- Not checked: live action route, actual model behavior for the synthetic feature trace, email delivery from this replay, browser appearance, or hosted action mode. The route was absent at last inspection; a person must review and deploy AWS changes. No real email or action was triggered by this work.
- Hand-test: 1. After a person deploys the reviewed opt-in action route, run Flask locally with `AWS_PROFILE`, `PANIC_API_URL`, and `PANIC_LOCAL_DEMO_ACTIONS=1` → the page states real bank alerts are enabled. 2. Inject a bank and step → the real Lambda scores each synthetic snapshot; above threshold the app shows workflow started. 3. Confirm the pending audit record and recipient inboxes → show a delivered alert only after verification. 4. Retry the same observation or simulate an unavailable route → no fake notification is shown; inspect live state before retrying.

## Hosted demo behind a shared password, with a demo-only IAM user

Agent: claude (this session's work only; everything above is the earlier codex session's, uncommitted).

- `app/app.py`: password gate on every route (signed 8-hour cookie, constant-time compare, sign-in throttle with a global cap); fail-closed 503 for a non-loopback copy that has AWS settings but no `DEMO_PASSWORD`; hosted real-action mode (`PANIC_HOSTED_DEMO_ACTIONS=1`); host-only same-origin check; hourly caps on starts and calls; `POST /api/live/decision` for `demo-bank-*` requests only.
- `app/demo_action_client.py`: shared `_signed_post`, new `signed_decision` (signed `POST /decisions`); `signed_demo_action` keeps its behavior.
- `app/public/assets/fleet.js`, `app/templates/index.html`: Approve / Keep-in-service buttons on demo requests in the pending list, and copy that no longer says "view only" when decisions are on.
- `lambdas/decide/app.py`: the shared demo identity `panic-demo-app` may only decide `demo-bank-*` requests (403 otherwise); named operators unchanged. A constant, not a new environment variable.
- `infra/terraform/modules/api/main.tf`: IAM user `panic-demo-app` plus an inline policy for exactly six routes, only while `demo_actions_enabled`; output `demo_app_user_name`. No access key in Terraform (it would land in state).
- `tests/test_replay_action.py`, `tests/test_demo_bank_approval.py`, `tests/test_demo_action_infra.py`: 37 new tests; mutation-checked (gate, prefix check, caps, cookie expiry cap, throttle, decide restriction each fail their test when removed).
- `app/README.md`, `docs/adr/2026-12-14-joe-replay-action.md`: hosted setup, environment variables, key creation, known limits (ADR addendum, status proposed).

### Independent review (reviewer agent) and what was done

Fixed: demo-bank rule enforced in AWS, not only the app (high); cookie expiry capped and malformed cookies refused instead of 500 (low); global sign-in failure cap and bounded table (medium); bad cap settings fall back to defaults; decisions count toward the hourly cap; stale "View only" text. Teardown rule: the user follows `demo_actions_enabled`, which `infra/teardown.ps1` already switches off, covered by a test.
Assets: moved from `app/public/assets/` to `app/static/` (Flask still serves them at `/assets/`) so they sit behind the password; Joe added the two paths to the claim. Not fixed: `/api/bank-score` is gated by the password but not counted against the caps.

### Claim

`coord/claims/joe--app-updates-and-deployment.md`: added `app/static/fleet.js` and `app/static/fleet.css` (via `coord.py claim`, at Joe's request; nothing else in the claim changed). Joe commits and pushes the claim file on its own (`claim: <task>`). The claim still says `agent: codex`.

### Touched other lanes

- `infra/terraform/modules/api/main.tf`, `lambdas/decide/app.py`: Joe's lane per the claim (Tom/RJ own parts of infra; FYI to RJ for the Terraform apply).
- `docs/adr/2026-12-14-joe-replay-action.md`: Caden (MLOps and reliability).
- Not touched on purpose: `infra/terraform/environments/dev/{main,variables,outputs}.tf`, claimed by `rj/class-patterns` and `rj/mlflow-fix`.

### Checks

- `build/check-venv/Scripts/python.exe scripts/check.py`: Summary: lint ok, coord lint ok, scope ok, tests ok (398 passed), security lint ok.
- `terraform fmt -check` on the api module: clean. `terraform validate` not run: the local `.terraform` is stale (retraining and cicd modules arrived from main) and needs `terraform init`, which Joe runs.

### Not checked

Anything against live AWS or Vercel: the login page, the cookie flag on the real domain, the proxy's `X-Forwarded-*` behavior, Vercel serving `public/` without the password, serverless function timeouts against a cold endpoint, email delivery, and the Terraform plan. No AWS call was made.

### Hand-test

1. Set `DEMO_PASSWORD`, run Flask locally and open the page → it redirects to a sign-in; a wrong password is refused; the right one opens the page.
2. In a private window on the deployed URL → the sign-in page appears before anything else; `/api/live` returns 401 without the cookie.
3. After the apply, create the key and add the variables in Vercel, redeploy, then in the app select Bank, inject a failure and step → the score comes from AWS; when it crosses the threshold the page shows the workflow started.
4. Check the subscriber inbox → a "PANIC: approve isolating a bank" email arrives for a `demo-bank-*` ID.
5. In the pending list, click Approve → the status line says it was recorded, the item leaves the list, and the DynamoDB audit row shows `APPROVED_ACTIONED` with approver `panic-demo-app`.
6. Try to decide a real bank with the demo keys (`aws` CLI as `panic-demo-app`, `POST /decisions` for a non-demo ID) → 403.
7. Click through more than six bank alerts in an hour → the app answers that the hourly limit is used up.

## Follow-up: replay inputs and a real decision dialog (after the first local rehearsal)

- `app/app.py`: the bank replay now climbs uncorrectable errors, not only correctable ones. In the training data 404 of 427 failing banks have uncorrectable errors and healthy banks average 275 correctable cell errors, so the old inputs (correctable only) never crossed the 0.98 threshold in the first rehearsal ("bank server crashed", no workflow, no email). The hour-5 snapshot scored 0.992 through the demo key's `/predict` route.
- `app/templates/index.html`, `app/static/fleet.js`, `app/static/fleet.css`: the live approval dialog is now the decision step for demo requests (Approve isolation, Keep in service, Decide later), opens by itself for a new demo request, keeps postponed requests as cards with Review and decide, opens the next waiting request after each decision, keeps the dialog open on a failed decision, and stays view-only for real fleet requests.
- `tests/test_live_bank_replay.py`, `tests/test_approval_modal.py`: one test each (replay inputs; page ids used by the script).
- Checked: a stand-in DOM driven through Node (24 checks, including a mutation of the close-event guard; kept outside the repo because Node is not a repo dependency). Not checked: a real browser.
- Hand-test: 1. Inject a bank failure and step → the dialog opens when the workflow starts, with the demo request, an explanation and three buttons. 2. Click Decide later → it closes and the request stays in the list as a highlighted Demo card. 3. Click Review and decide, then Approve isolation → the dialog reports it was recorded and the card leaves the list. 4. Start two bank scenarios → after the first decision the second opens. 5. A real fleet request appears as a view-only card with no buttons.
- Follow-up: after a decision is recorded, the replay tile that started the request now shows it (approve: Action taken, simulated crash avoided; keep in service: Crashed, simulated). It is matched by server id and replay observation id, so a decision never changes another tile, and only runs after AWS accepted the decision. `app/static/fleet.js`; checked with the Node stand-in (reject, stale-run and conflict cases, plus a mutation of the match condition) and `tests/test_approval_modal.py`. Not checked in a real browser. A page reload loses the tile link (replay state lives in the browser), so after a reload the decision still records in AWS but the tile is not updated.

## Remove rehearsal controls label

- `app/templates/index.html`: removes the static Rehearsal controls label from the toolbar.
- `app/static/fleet.css`: removes the label's unused styles while retaining the clock styles.
- `coord/log/2026-12-14-joe--app-updates-and-deployment.md`: records this hand-back.
- Claim: `coord/claims/joe--app-updates-and-deployment.md`; no paths added. A person should commit and push any outstanding claim update separately (`claim: Final Vercel demo review`).
- Touched other lanes: none.
- `python scripts/check.py`: Summary: lint FAILED, coord lint ok, scope FAILED, tests FAILED, security lint ok. Default Python lacks Ruff and pytest; scope flags the pre-existing unclaimed `infra/terraform/environments/dev/.terraform.lock.hcl` change.
- Existing check environment: Summary: lint ok, coord lint ok, scope FAILED, tests ok, security lint ok (402 passed); scope flags the same lockfile.
- Decision: remove the noninteractive label and leave the actual playback controls intact. ADR: none. Optional requests: none.
- Not checked: browser appearance.
- Hand-test: 1. Start the app as described in `app/README.md` and open its main page → the Rehearsal controls label is absent. 2. Use Pause, a playback speed, and Step +1h → the existing playback controls still respond.
