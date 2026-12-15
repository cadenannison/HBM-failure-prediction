# Joe's PANIC checklist

Personal working note, 2026-12-12. Keep this file local and uncommitted if desired. This describes the repository and recorded hand-backs, not a verified live AWS inventory. Check items off as you complete them.

## Before committing and merging

- [ ] Review the working tree, including untracked files. The bank scoring, demo action, IAM, Terraform, tests, and notes are mostly local changes. Decide which planning notes and Terraform lock files belong in the commit; leave this checklist out if it should remain personal.
- [ ] Commit and push the updated branch claim separately (`claim: Bank scoring integration and approval design`) so the coordination board reflects its scope. Remove the claim at the appropriate point in the team's merge process.
- [ ] Review the demo action and IAM policy/trust with RJ and the relevant team owners, including who may invoke the action and whether rehearsal notifications are appropriate. Review the proposed ADR and the cross-lane changes in the branch hand-back.
- [ ] Resolve the repository check issues and run `python scripts/check.py` from the repository root. The previous hand-back reported lint FAILED, coordination lint OK, scope FAILED, tests FAILED, security lint OK: the default Python lacked Ruff and pytest, and scope flagged earlier untracked planning files and Terraform lock files. The hand-back also notes a host-account test failure involving the existing `infra/prediction` directory. Use an approved development environment; do not silently weaken tests.
- [ ] Review the results, commit the intended work, and follow the team's review and merge process. Coordinate other-lane changes with their owners. This checklist should be explicitly excluded if kept local.

## With RJ before planning enablement

- [ ] Confirm the host AWS account, region, actual deployed resources and Terraform state. Earlier initialization reported a missing state bucket; a later recorded apply failed at MLflow, and the actual state is not established by this checklist. Understand existing state before creating or recreating anything.
- [ ] Identify or obtain the approved bank model version and its evaluation threshold. Confirm all row, column and bank thresholds required by the checked-in Terraform validation, even if enabling only the bank demo. If no approved model exists, arrange training, evaluation and the team's approval first.
- [ ] Confirm that Joe and RJ are the SNS recipients and agree whether demo/rehearsal actions may email them. Supply addresses through the ignored local Terraform configuration, not tracked files; both recipients must confirm their subscriptions.
- [ ] Agree which pieces to enable: bank snapshot scoring only, or also the separate demo action and approval path. The bank demo endpoint can be enabled while hourly fleet processing remains paused. Review access to the hosted app and the costs of the chosen configuration.
- [ ] Review the full Terraform plan and IAM permissions with the team, including unrelated changes, the existing workflow and notification resources. A person operates AWS; no apply is needed until these prerequisites and the plan have been reviewed.

## Enable and verify, when the team is ready

- [ ] Have an authorized person deploy the reviewed configuration. Check that the expected model endpoint, API route, Lambda, workflow, IAM permissions and SNS subscriptions exist; do not infer success from Terraform code alone.
- [ ] Joe and RJ confirm their SNS subscription emails. Verify who is subscribed and that the intended notifications actually arrive.
- [ ] Configure the Flask server's `PANIC_PREDICTION_URL` and AWS credentials with permission to invoke the prediction route. Restrict access to the hosted app before enabling live scoring; credentials stay on the server.
- [ ] Submit a known bank snapshot in the separate snapshot panel. Verify model version, score, threshold, alert and behavior when the endpoint is unavailable. A prediction alone does not create an action or notification.
- [ ] If demo actions are enabled, use the separately enabled signed operator dashboard form with demo identifiers. Check a below-threshold request starts no action; for a qualifying request, check workflow start, pending approval and SNS delivery. A `STARTED` response alone does not prove notification delivery or pending approval.
- [ ] Exercise approval and rejection with the operator's signed identity and verify the resulting audit records. Verify timeout/expiry as appropriate, and check retry/idempotency for the same observation. Coordinate actual notifications with both recipients.
- [ ] Record results and any issues, then disable demo actions when finished if agreed. Remember that already-running approval executions may remain and that the independent demo endpoint can remain enabled while the fleet is paused.

## Demo boundaries

- The fleet replay, its decisions and outcomes are scripted. The separate real snapshot panel is wired in code, but has not been live verified. Connecting replay playback itself to real inference is additional work if desired.
- Recorded workflow actions do not control real hardware. The server-level model did not pass its quality gate.
- Targeted offline tests passed as recorded in the hand-back; the full check and live end-to-end flow remain unverified.

References: `ACTION_REVIEW.md`, `coord/log/2026-12-12-joe--app-updates-and-deployment.md`, `docs/adr/2026-12-12-joe-bank-demo-integration.md`, and `infra/terraform/README.md`. `DEMO_WORK.md` is an earlier plan; some of its implementation-status statements are outdated.
