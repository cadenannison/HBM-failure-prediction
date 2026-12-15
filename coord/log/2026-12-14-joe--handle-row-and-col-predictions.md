# Real predictions for bank, row and column

Branch: joe/handle-row-and-col-predictions · Agent: codex · Stage: develop · Issue: none

## Changed

- `lambdas/predict/app.py`: accepts bank, row and col, validates each schema and selects its endpoint and threshold.
- `app/bank_scoring.py`: validates all three feature schemas and prediction responses while preserving bank helpers.
- `app/app.py`: builds complete synthetic snapshots and uses real model predictions for every interactive replay.
- `app/templates/index.html`: identifies row and column as AWS model scores and explains simulated actions.
- `infra/terraform/modules/predict/main.tf`: derives row/column feature orders from Feature Store schemas and supplies their configurations in `ADDITIONAL_MODELS`.
- `infra/terraform/environments/dev/main.tf`: wires the existing row/column endpoints and the selected live version's thresholds into the prediction module.
- `infra/iam/lambda-predict-policy.json`: grants invocation of the existing row and column endpoints alongside the bank demo endpoint.
- `tests/test_multilevel_predictions.py`: adds 60 offline cases for all model paths, schemas, thresholds, invalid responses, failures and unchanged action boundaries.
- `app/README.md`: documents all request schemas, endpoint availability, deployment order and hand-tests.
- `docs/adr/2026-12-14-joe-multilevel-predictions.md`: proposes the model-routing decision and its availability tradeoff.
- `coord/log/2026-12-14-joe--handle-row-and-col-predictions.md`: records this hand-back.

## Claim

- Claim file: `coord/claims/joe--handle-row-and-col-predictions.md`, written through `coord.py claim`. Paths added later: none. `app/static/fleet.js` was claimed but needed no edits: its existing renderer already displays returned score, threshold and model version for any level.
- Person: keep the claim in its own commit (`claim: Real predictions for bank row and column`) and push it so the board shows it. That separate commit is already present locally as `f48cafa`; remote push was not checked. The agent performed no git writes.
- The initial board showed the conflicting RJ claims removed, and the person explicitly authorized proceeding if they remained. Later board reads rediscovered the old branch claims. The tool refused a metadata-only refresh with `--agent codex` due to `joe/app-updates-and-deployment`, `rj/class-patterns` and `rj/mlflow-fix`; no other claim was edited. The recorded claim retains the tool's default `agent: claude`, while this work was performed by Codex.

## Touched other lanes

- `docs/adr/2026-12-14-joe-multilevel-predictions.md`: Caden, MLOps and reliability.
- `infra/iam/lambda-predict-policy.json`: IAM is Tom's data/platform responsibility in `docs/contracts.md`; the coordination path matcher calls this specific file unassigned/shared.
- `infra/terraform/environments/dev/main.tf`: unassigned/shared in the contracts owner table; README identifies host-account Terraform as RJ's responsibility. Shared editing was explicitly authorized by the person.
- The new test and this coordination log have no separate owner in the contracts table.

## Checks

- `python scripts/check.py`, using the existing `build/check-clean/Scripts/python.exe` with host access: **Summary: lint ok, coord lint ok, scope ok, tests ok, security lint ok**.
- Final full offline test suite: **462 passed in 89.59s**. Coordination lint reports existing stale claims on main as warnings.
- Two sandboxed full runs also passed all 462 tests (115.83s and 99.55s) but stalled at security lint; both stalled runs were stopped. The same prescribed check completed successfully outside the sandbox, including security lint.
- Targeted `python -m pytest -q tests/test_multilevel_predictions.py` in the same environment: **60 passed**.
- The default PATH Python lacks pytest; the existing check environment supplied dependencies. No dependencies were installed or changed.

## Decisions

- Reuse `panic-bank-demo`, `panic-row` and `panic-col`; no new cloud resources are required. Row/column scoring therefore requires `paused = false`, while bank retains demo availability while paused.
- Preserve simulated failure truth, simulated row/column actions and the existing bank approval workflow. Miss/false-alarm rehearsals now have real model scores, so their names do not guarantee an alert outcome.
- Preserve the bank environment settings and bank helper interfaces, adding row/column model settings separately for deployment compatibility. The existing explicit `/api/score` mock remains isolated from the interactive browser replay.
- ADR: `docs/adr/2026-12-14-joe-multilevel-predictions.md`, status proposed.

## Not checked

- Live AWS inference, deployment, Terraform plan/apply and Vercel redeployment were not performed. Repository rules prohibit live AWS changes and restrict checks to the prescribed commands. Apply reviewed AWS changes before redeploying Vercel; retain `PANIC_PREDICTION_URL` and existing credentials/password on the host.
- Browser appearance and real endpoint behavior for the synthetic traces were not inspected; automated tests exercise Flask through the actual prediction handler with a mocked SageMaker runtime.
- Remote claim publication and metadata correction were not verified, as described above.

## Optional requests

- None.

## Hand-test

1. Run `build/check-clean/Scripts/python.exe scripts/check.py` from the root in the normal host environment → lint, coordination, scope, tests and security lint pass.
2. After a person applies the reviewed AWS configuration with `paused = false` and `demo_endpoint = true`, redeploy Vercel using Root Directory `app` and its existing server-side settings → the updated app can call all three models.
3. Sign into the app, inject **Row** and step one hour → selected-server details show an AWS model version, row score and threshold; an above-threshold score simulates row retirement.
4. Repeat with **Column** → the app calls model level `col`, displays its score and threshold, and simulates page offlining if alerted.
5. Repeat with **Bank** → the returned bank score drives the existing simulated approval dialog or already-enabled real bank approval workflow.
6. Step to the sixth hour and try **Surprise me** → model results determine alerts while failure outcomes remain simulated; row/column requests start no real workflows.
7. On a local test copy, configure an unavailable `PANIC_PREDICTION_URL` and step a row/column replay → an error is shown without advancing playback or substituting a scripted score.

## Saved Terraform plan review

The person generated `build/row-col.tfplan` and `build/row-col-plan.txt`; this review read those local artifacts
without running Terraform or changing AWS. The plan completed without errors or warnings and reports
**0 to add, 11 to change, 0 to destroy**, all managed-resource changes in place. No resources are replaced.

- The prediction Lambda adds `ADDITIONAL_MODELS` with `panic-row` at 0.96 and `panic-col` at 0.95. Both feature
  arrays have 22 entries and exactly match their Feature Store schemas in order. Bank's four existing settings
  remain unchanged: `panic-bank-demo`, threshold 0.98, model version 1 and its 17 input fields.
- The IAM policy adds only `sagemaker:InvokeEndpoint` for `panic-row` and `panic-col`, retaining bank and log access.
- Seven additional Lambda updates are package/hash recalculations caused by the module-wide IAM dependencies
  deferring archive data sources until apply. For all seven, the existing local ZIP's SHA-256 matches the Lambda
  `source_code_hash` recorded in the refreshed plan state, and the ZIP's `app.py` exactly matches current source.
- The training pipeline changes only `git_commit` and `definition_built_utc` lineage metadata for its four levels;
  the plan does not start a training execution or change a serving model version.
- The server training CSV update is an existing ETag comparison mismatch: local single-part MD5 is
  `7e1c13f954b603d01b398edc9e99f7b0`, while the same local file's two-part, 5 MiB multipart checksum is
  `7fe5ef30e08bdcc7beeff7c9933c6d50-2`, exactly matching the recorded S3 ETag. The plan re-uploads that object;
  this checksum comparison provides evidence that its content is unchanged.
- The saved root/predict Terraform configurations match the current files. Bank demo actions remain enabled by
  `local.auto.tfvars`; there is no action route, endpoint, approval workflow or user deletion in the plan.

Review conclusion: the saved plan is consistent with the intended deployment, and all additional changes are
accounted for. A person can apply the reviewed saved plan from the root with
`powershell -ExecutionPolicy Bypass -File infra\terraform\tf.ps1 apply "../../../../build/row-col.tfplan"`.
Applying a saved plan proceeds without another interactive approval prompt. Keep source files unchanged until
apply completes because the archives are evaluated at apply time. Capture the apply output in
`build/row-col-apply.txt` for follow-up verification, then deploy Vercel after AWS succeeds.

Only this hand-back file changed during plan review; no code or dependency changes, new claims, paths added,
optional requests or other-lane edits. The prior check result remains **462 tests passed**, with
**Summary: lint ok, coord lint ok, scope ok, tests ok, security lint ok**. Actual AWS apply, Vercel deployment and
live inference remain unverified. The person keeps/pushes the claim in its separate claim commit, as above.

## Apply output verification

The person applied the saved plan. Review of `build/row-col-apply.txt` confirms
**Apply complete! Resources: 0 added, 4 changed, 0 destroyed.** The IAM policy, prediction Lambda, training
pipeline metadata and server CSV object completed successfully. The seven additional Lambda package updates
resolved without managed-resource changes once their identical archive hashes were known during apply.
Outputs list `panic-bank-demo`, `panic-row` and `panic-col` serving version 1, `paused = false`, and prediction URL
`https://voglyl9mih.execute-api.us-east-1.amazonaws.com/predict`. This is verification of the person's apply log;
the agent did not execute Terraform or call a live inference endpoint.

The updated Flask app can be tested locally against that AWS URL with authenticated server-side credentials;
its interactive replays call real model endpoints. The automated unit tests remain mocked. Vercel must still
receive the updated app and the same prediction URL/appropriate credentials. Synthetic feature snapshots,
simulated failure outcomes and row/column actions remain as documented; actual scoring uses AWS in both local
and hosted app modes. One live test of each type, browser inspection and Vercel deployment remain outstanding.
No code changes or further tests were needed for this output review; the prior all-pass check summary remains
valid. Only this log changed, with no new claimed paths, other-lane edits or optional requests.

## Follow-up: real row and column demo workflows

The person explicitly directed connecting the interactive row/column alerts to the existing AWS workflows,
leaving synthetic data, hardware integration and savings work out of scope. After being told about the stale
claims and existing-test edit restriction, the person explicitly authorized proceeding. `coord.py claim` still
refused the stale overlaps, so only this branch's claim was updated directly under that authorization. No other
claim, opt-in file or agent tooling was changed. The claim's agent metadata is corrected to Codex and tests mode
is now `modify`; the existing IAM test is updated to enforce the exact three authorized endpoints.

### Changed

- `lambdas/demo_action/app.py`: scores validated demo bank/row/column observations and starts their existing `panic-actions` branches above threshold.
- `app/demo_action_client.py`: builds level-specific demo requests while retaining the existing bank helper default and request shape.
- `app/app.py`: submits all identified demo observations through the action Lambda, validates receipts and checks complete batches against the shared hosted budget before side effects.
- `app/static/fleet.js`: supplies stable observation identities for every type and distinguishes automatic row/column workflow starts from bank approval waits.
- `app/static/fleet.css`: styles the AWS workflow-start state separately from simulated hardware mitigation.
- `app/templates/index.html`: describes all three real workflow paths and adds the workflow-start legend entry.
- `infra/terraform/modules/predict/main.tf`: supplies existing row/column model configurations to the demo-action Lambda.
- `infra/iam/lambda-demo-action-policy.json`: restricts inference permission to the bank demo endpoint and the existing row/column endpoints, retaining the same state-machine permission.
- `tests/test_demo_action_infra.py`: requires exactly those three endpoint ARNs while retaining its remaining permission checks.
- `tests/test_multilevel_actions.py`: adds 44 offline cases covering per-level scoring/routing, real handler integration, invalid input, duplicate executions, receipts and shared batch limits.
- `app/README.md`: documents all-level action mode, request/response shapes, staged deployment compatibility and verification.
- `docs/adr/2026-12-14-joe-multilevel-actions.md`: proposes reusing the existing workflows and recording starts without asserting hardware completion.
- `coord/claims/joe--handle-row-and-col-predictions.md`: expands the authorized scope and records Codex and the required existing-test edit mode.
- `coord/log/2026-12-14-joe--handle-row-and-col-predictions.md`: records this follow-up and its remaining deployment steps.

### Checks

- Targeted `build/check-clean/Scripts/python.exe -m pytest -q tests/test_multilevel_actions.py`: **44 passed in 3.23s**.
- `python scripts/check.py`, using `build/check-clean/Scripts/python.exe` with host access: **506 passed in 354.76s**, with **Summary: lint ok, coord lint ok, scope ok, tests ok, security lint ok**. Coordination lint reports existing stale claims on main as warnings.
- `git diff --check`: passed. No dependencies, test removals or new skips were introduced.

### Decisions

- Reuse the deployed `panic-actions` state machine. Row and column use its existing automatic DynamoDB audit tasks; banks retain approval/SNS behavior. No workflow states, fixed statuses, cloud resources or Vercel variables are added.
- Derive the level from a strictly validated `demo-bank-`, `demo-row-` or `demo-col-` ID, and score fresh features server-side. Stable execution names prevent duplicate workflow starts for an observation.
- Preserve score-only row/column requests from older browser versions that contain no identity fields, so AWS can be deployed first. The new browser always sends identities in action mode, and partial identities are rejected before any request is submitted. This preserves the existing legacy-client test without weakening it.
- A 202 execution receipt means started, not completed. Row/column replays stop at that receipt without opening bank approval dialogs; physical actions and failure outcomes remain simulated.
- Check hosted capacity for every possible start in a batch before submitting it; local operator behavior and the existing best-effort per-process limit implementation are retained.
- ADR: `docs/adr/2026-12-14-joe-multilevel-actions.md`, status proposed.

### Claim and other lanes

- Claim: `coord/claims/joe--handle-row-and-col-predictions.md`. Added paths: `lambdas/demo_action/app.py`, `app/demo_action_client.py`, `infra/iam/lambda-demo-action-policy.json`, `tests/test_multilevel_actions.py`, `tests/test_demo_action_infra.py`, `docs/adr/2026-12-14-joe-multilevel-actions.md`, and subsequently `app/static/fleet.css` after another board check.
- Person: commit and push the updated claim on its own (`claim: Real predictions and workflows for bank row and column`). The agent made no git writes.
- Touched other lanes: the new ADR is Caden's MLOps/reliability lane. IAM is Tom's data/platform responsibility in `docs/contracts.md`; the coordination matcher calls the policy path unassigned/shared. The tests and coordination log have no separate owner in that table. No other-lane infrastructure file was changed in this follow-up.

### Not checked and optional requests

- This follow-up has not been applied to AWS or deployed to Vercel. No live inference, execution, notification or hardware action was triggered by the agent.
- Browser appearance and actual row/column execution completion need the hand-tests below. Offline tests drive the actual action handler with mocked AWS clients and verify its alert input against the unchanged state-machine routing and automatic audit parameters.
- Optional requests: none.

### Hand-test

1. Run `build/check-clean/Scripts/python.exe scripts/check.py` in the normal host environment → all checks pass.
2. Generate a new saved Terraform plan for this follow-up (do not reuse the previously applied prediction plan) → the demo-action Lambda gains row/column configuration and code, and its IAM policy gains only those two endpoints; no new resources or workflow branches are needed.
3. After review, apply that saved plan and then redeploy Vercel with the existing settings, including `PANIC_HOSTED_DEMO_ACTIONS=1`, API URL and valid credentials → the page shows AWS workflows enabled for all three types.
4. Inject Row and advance until its actual score crosses threshold → the app shows AWS workflow started without a bank approval dialog; its matching execution ends in `RetireRow` and writes an `AUTO_ACTIONED` demo-row audit item.
5. Repeat with Column → its matching execution ends in `OfflineColumnPages` and writes an `AUTO_ACTIONED` demo-col item without a bank approval dialog.
6. Repeat with Bank → the existing pending approval, notification and approve/reject flow still works.
7. Retry the same already-started observation → a duplicate is reported without a second workflow; an unavailable action API reports an unknown outcome without substituting a fake result.
