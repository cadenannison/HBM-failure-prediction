# Bank scoring integration and approval design

Branch: joe/app-updates-and-deployment · Agent: codex · Stage: develop · Issue: (none)

## Changed

- `app/bank_scoring.py`: validates bank snapshots and responses and signs the server-side API request using the AWS SDK credential chain.
- `app/app.py`: exposes the separate bank-snapshot scoring route and returns validation or availability errors.
- `app/templates/index.html`: adds a bank snapshot form that states scoring does not start an action.
- `app/public/assets/fleet.js`: displays the model score separately from the scripted replay.
- `app/dashboard.py`: adds a hidden-by-default demo-action form that uses each operator's signed AWS client.
- `app/demo_action_client.py`: validates demo identifiers and feature payloads and refuses unsigned submissions.
- `app/requirements.txt`: adds botocore signing, including CRT support for AWS login profiles.
- `app/README.md`: documents server configuration, the mock/real boundary and the requirement to restrict hosted access.
- `lambdas/decide/app.py`: rejects API decisions without an authenticated AWS caller rather than accepting a typed approver.
- `lambdas/demo_action/app.py`: handles an IAM-authenticated, demo-only action request, re-scores the supplied features and starts the existing workflow above threshold with bounded SDK timeouts.
- `requirements-dev.txt`: adds the existing Flask app dependency so tests can exercise its route.
- `tests/test_demo_bank_scoring.py`: tests validation, signing, rejected destinations, endpoint errors and Flask routes without AWS.
- `tests/test_demo_bank_approval.py`: tests existing SNS request and signed-operator decision with fake clients, for approve and reject.
- `tests/test_demo_action.py`: tests prediction, threshold, authorization, duplicate naming and error behavior without AWS.
- `tests/test_demo_action_client.py`: tests the signed dashboard request and its compatibility with the action handler using fake clients.
- `infra/iam/lambda-demo-action-policy.json`: scopes the new Lambda's permissions to its log group, demo endpoint and action workflow.
- `infra/iam/lambda-demo-action-trust.json`: limits the Lambda execution-role trust to this account and demo function.
- `infra/terraform/environments/dev/main.tf`: wires the optional action role, Lambda and API route into the stack.
- `infra/terraform/environments/dev/variables.tf`: defines the opt-in action switch and requires the demo endpoint when enabled.
- `infra/terraform/environments/dev/terraform.tfvars`: defaults demo actions off.
- `infra/terraform/modules/predict/main.tf`: defines the optional demo-action Lambda and retained log group.
- `infra/terraform/modules/api/main.tf`: defines the optional IAM-signed route and route-scoped invoke permission.
- `infra/rebuild.ps1`: allows a person to opt in to demo actions during rebuild.
- `infra/teardown.ps1`: disables demo actions during pause while retaining audit data and logs.
- `infra/terraform/README.md`: documents enablement, operator identity, notifications, costs and pause behavior.
- `tests/test_demo_action_infra.py`: checks scoped IAM, opt-in routing and pause/rebuild behavior offline.
- `docs/adr/2026-12-12-joe-bank-demo-integration.md`: proposes the separate scoring path and requirements for a later authenticated action integration.
- `ACTION_REVIEW.md`: records the existing workflow, current app work and remaining integration.
- `coord/log/2026-12-12-joe--app-updates-and-deployment.md`: records the work and hand-test.

## Claim

- Claim file: `coord/claims/joe--app-updates-and-deployment.md`, written by the agent. Paths added after the original review: `app/app.py`, `app/bank_scoring.py`, `app/README.md`, `app/templates/index.html`, `app/public/assets/fleet.js`, `app/requirements.txt`, `tests/test_demo_bank_scoring.py`, `docs/adr/2026-12-12-joe-bank-demo-integration.md`, `tests/test_demo_bank_approval.py`, `requirements-dev.txt`, `lambdas/decide/app.py`, `lambdas/demo_action/app.py`, `tests/test_demo_action.py`, `app/dashboard.py`, `app/demo_action_client.py`, `tests/test_demo_action_client.py`, `infra/iam/lambda-demo-action-policy.json`, `infra/iam/lambda-demo-action-trust.json`, `infra/terraform/modules/predict/main.tf`, `infra/terraform/modules/api/main.tf`, `infra/terraform/environments/dev/main.tf`, `infra/terraform/environments/dev/variables.tf`, `infra/terraform/environments/dev/terraform.tfvars`, `infra/rebuild.ps1`, `infra/teardown.ps1`, `infra/terraform/README.md`, and `tests/test_demo_action_infra.py`.
- Person: commit and push the updated claim file on its own (`claim: Bank scoring integration and approval design`) so the board shows it.

## Touched other lanes

- `docs/adr/2026-12-12-joe-bank-demo-integration.md`: Caden, MLOps and reliability.
- `requirements-dev.txt`: Team, shared dependencies.
- `infra/rebuild.ps1`, `infra/teardown.ps1`: Team, shared rebuild and teardown.
- `infra/iam/lambda-demo-action-policy.json`, `infra/iam/lambda-demo-action-trust.json`: Tom, data and platform IAM.
- `infra/terraform/modules/api/main.tf`, `infra/terraform/environments/dev/main.tf`, `infra/terraform/environments/dev/variables.tf`, `infra/terraform/environments/dev/terraform.tfvars`, `infra/terraform/README.md`: ownership not assigned explicitly by the current owner table; coordinate with the Terraform maintainers.

## Checks

`python scripts/check.py`: Summary: lint FAILED, coord lint ok, scope FAILED, tests FAILED, security lint ok. Ruff and pytest are missing from the default Python environment. Scope reports the previous branch's untracked `DEMO_WORK.md` and hand-back, and two Terraform lock files created by Joe; those pre-existing files were not changed here.

Targeted checks: `tests/test_demo_bank_scoring.py` 18 passed with Flask installed under `build/demo-deps`; `tests/test_demo_bank_approval.py` 3 passed; `tests/test_demo_action.py` 9 passed; `tests/test_demo_action_client.py` 7 passed, including a fake end-to-end flow; `tests/test_demo_action_infra.py` 4 passed; `tests/test_ops_scripts.py` 22 passed; `tests/test_infra.py` 60 passed. `tests/test_host_account.py`: 12 passed, 1 failed because the pre-existing `infra/prediction` directory remains in this checkout. Local Python is 3.14 with an older botocore and emits a botocore deprecation warning; repository CI uses its pinned dependencies.

Joe approved a Terraform formatting check and formatting of `infra/terraform/environments/dev/main.tf`. The check identified only that file; it was formatted. Automatic approval review rejected the agent's local validation command. Joe subsequently ran `terraform validate -no-color` and reported that the configuration is valid.

## Decisions

- Keep real snapshot scoring separate from scripted replay and leave predictions side-effect free. ADR: `docs/adr/2026-12-12-joe-bank-demo-integration.md`, proposed.
- Use an IAM-signed API request on the server, with the endpoint URL limited to API Gateway in `us-east-1`. Restrict hosted app access before enabling live scoring.
- Joe chose the existing operator dashboard with each operator's AWS login. A hidden-by-default signed dashboard form targets the demo action, which re-scores on the server, uses demo-only identifiers and deterministic execution names, and returns `STARTED` rather than claiming approval is already pending. Terraform defines the IAM-authenticated route and dedicated role behind an off-by-default switch; it has not been applied.
- Joe ran IAM Policy Autopilot locally and supplied a baseline with broad wildcard permissions and additional actions; a second run with service hints returned the same result. Joe explicitly authorized refining it locally. The draft policy restricts the demo role to the bank endpoint, action workflow and its own logs; its trust is restricted to the account and function. It has not been validated in AWS or attached.
- Pausing disables demo action resources but leaves existing pending executions, audit records and the log group. Rebuild enables demo actions only with an explicit switch. The independent demo endpoint setting remains unchanged by pause.

## Not checked

- No AWS calls, live endpoint, UI browser or Vercel deployment were performed. The full test suite and Ruff could not run in the default environment. Joe reported successful local Terraform validation; no plan with the optional action enabled or IAM simulation was run. Signing was verified using fake credentials and HTTP transport, not the deployed API.

## Optional requests

- none.

## Hand-test

1. Install `app/requirements.txt` in an approved environment and launch the Flask app per `app/README.md` → the scripted fleet screen and the separate bank snapshot panel appear.
2. Leave `PANIC_PREDICTION_URL` unset and submit the example features → the panel reports scoring is unavailable; no AWS action or notification is created.
3. Run the five new test files one at a time with development dependencies installed → scoring, action requests, signed dashboard client, approval decisions and Terraform safety checks pass without AWS.
4. Review the IAM policy and trust with the team and validate them before any apply → only the intended endpoint, workflow and logs are accessible.
5. After an approved model is available, agree SNS recipients and review an enablement plan. With `demo_actions_enabled` false, the demo action route is absent; with it true and the demo endpoint configured, the signed demo request starts an approval only for a high score. Disable it afterward and verify pending executions and retained data separately.

## Personal checklist follow-up

- `PERSONAL_TODO.md`: adds Joe's local checklist for review, commit, deployment prerequisites and verification; leave it untracked if desired.
- `coord/claims/joe--app-updates-and-deployment.md`: added `PERSONAL_TODO.md` to the existing claim. Joe should commit and push the updated claim separately (`claim: Bank scoring integration and approval design`).
- `coord/log/2026-12-12-joe--app-updates-and-deployment.md`: records this follow-up without replacing the earlier hand-back.
- Touched other lanes for this follow-up: none. Previously touched lanes are listed above.
- `python scripts/check.py`: Summary: lint FAILED, coord lint ok, scope FAILED, tests FAILED, security lint ok. Ruff and pytest are missing; scope identifies `DEMO_WORK.md`, `coord/log/2026-12-12-joe--app-build-2.md` and both Terraform lock files outside this branch claim.
- Decision: keep the checklist as an untracked root file because Joe requested a personal, local note. No system behavior changed; ADR: none. AWS state and live behavior were not checked. Optional requests: none.
- Hand-test: 1. Open `PERSONAL_TODO.md` and review the checklist → remaining reviews, checks, model prerequisites, Joe and RJ's SNS subscriptions, deployment and verification steps are listed. 2. Inspect `git status --short` → the checklist is untracked and can be excluded from commits.

## Check investigation follow-up

- `coord/claims/joe--app-updates-and-deployment.md`: added the existing Terraform provider lock files under `infra/terraform/bootstrap/` and `infra/terraform/environments/dev/` to the claim; Joe should commit and push the updated claim separately (`claim: Bank scoring integration and approval design`). The lock file contents were not modified.
- `coord/log/2026-12-12-joe--app-updates-and-deployment.md`: records the check investigation. Touched other lanes for this follow-up: none; ownership of the two lock files is not assigned explicitly in the owner table.
- `python scripts/check.py` under the default Python: Summary: lint FAILED, coord lint ok, scope FAILED, tests FAILED, security lint ok (Ruff and pytest missing). Under the existing Python 3.12: Summary: lint FAILED, coord lint ok, scope FAILED, tests FAILED; security lint skipped because Bandit is missing. The suite reports 280 passed, 21 skipped, 2 failed: a Windows guard test for `/tmp/panic-note.txt` and a host-account test because an old ignored `infra/prediction/.terraform` provider cache remains. No tests were weakened.
- Scope now reports only `DEMO_WORK.md` and `coord/log/2026-12-12-joe--app-build-2.md`; both are claimed by the active `joe/app-build-2` claim and were left untouched. Ruff and moto are not installed in the available Python 3.12 environment; the task did not explicitly authorize dependency installation. No AWS state or live behavior was checked. Optional requests: none. ADR: none.
- Hand-test: 1. Run `python scripts/agents/coord.py board` → see the other active claim for the two planning files. 2. Run `python scripts/check.py` in the intended development environment → review the full summary and failures before merging.

## Check repair follow-up

- `infra/terraform/environments/dev/main.tf`: grouped existing prediction settings separately from demo-action settings, preserving the original Terraform alignment and behavior so the host-account contract test passes.
- `infra/prediction/**` → `build/preserved-prediction-cache/**`: moved the old ignored Terraform provider cache intact into ignored build storage; it contained only provider binaries and licenses. No AWS operation was performed.
- `coord/claims/joe--app-updates-and-deployment.md`: added both cache locations to the claim; previously added both Terraform lock files. Joe should commit and push the updated claim separately (`claim: Bank scoring integration and approval design`).
- `coord/log/2026-12-12-joe--app-updates-and-deployment.md`: records the repair and verification. Touched other lanes: ownership of `infra/terraform/environments/dev/main.tf` is not explicitly assigned; coordinate with Terraform maintainers. No other tracked files outside Joe's lane were changed in this follow-up.
- Installed the authorized pinned development requirements and Bandit in ignored `build/check-venv` using Python 3.12. Full check before the alignment repair: lint ok, coord lint ok, scope FAILED, tests FAILED (301 passed, 2 failed), security lint interrupted after a prolonged run. The earlier default-Python check reported security lint ok. Afterwards `build/check-venv/Scripts/python.exe -m pytest -q tests/test_host_account.py` passed all 13 tests. The full check has not been rerun after the alignment repair.
- Remaining blockers: scope includes `DEMO_WORK.md` and `coord/log/2026-12-12-joe--app-build-2.md`, which another active branch claims; the Windows guard rejects `/tmp/panic-note.txt` and the tooling permission marker is absent. Agent tooling was not changed. No tests were weakened. No live AWS verification was performed. Optional requests: none. ADR: none; Terraform behavior is unchanged.
- Hand-test: 1. Run the host-account test file with the local check environment → 13 tests pass. 2. Run the full check after the claim and tooling issues are resolved → all checks should pass, subject to any new failures.

## Windows guard and claim follow-up

- `scripts/agents/guard.py`: recognizes `/tmp/` paths on Windows while resolving the path and checking it remains beneath that directory.
- `tests/test_guard_windows_paths.py`: checks a temporary path is allowed and traversal outside `/tmp` is rejected. The existing `tests/test_agent_guards.py` remains unchanged.
- `coord/claims/joe--app-updates-and-deployment.md`: added the guard, new test, `DEMO_WORK.md`, and the earlier hand-back after Joe retired their old branch claim. Joe should commit and push this updated claim separately (`claim: Bank scoring integration and approval design`).
- `coord/log/2026-12-12-joe--app-updates-and-deployment.md`: records this follow-up. Touched other lanes: `scripts/agents/guard.py`, Caden (MLOps and reliability). The planning files were not edited in this follow-up.
- Checks: `build/check-clean/Scripts/python.exe scripts/check.py` reported lint ok, coord lint ok, scope ok and 304 tests passed. Its security scan stalled and was interrupted, so the check did not produce a summary line; the same occurred in the other Python 3.12 environment. A separate default-Python run reported `Summary: lint FAILED, coord lint ok, scope ok, tests FAILED, security lint ok` because Ruff and pytest are not installed there. `tests/test_agent_guards.py`: 47 passed; `tests/test_guard_windows_paths.py`: 1 passed.
- Decision: resolve the Windows `/tmp` path before accepting it so traversal is not allowed. This corrects the guard's existing temporary-directory policy rather than changing application behavior; ADR: none. No live AWS operations or verification. Optional requests: none.
- Hand-test: 1. Run `python scripts/agents/coord.py board` → the old demo-planning claim is absent. 2. Run `build/check-venv/Scripts/python.exe -m pytest -q tests/test_guard_windows_paths.py` → the temporary path and traversal checks pass. 3. Run `python scripts/check.py` in the development environment → review the complete summary.
