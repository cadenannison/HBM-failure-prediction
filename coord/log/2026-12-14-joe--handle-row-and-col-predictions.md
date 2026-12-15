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
