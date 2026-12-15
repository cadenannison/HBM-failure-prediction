# Scheduled and drift-triggered retraining (Terraform)

Branch: caden/retrain-triggers · Agent: claude · Stage: develop · Issue: none

**Status: built, not applied. The required check does not pass on this laptop** (one Flask test, see Checks).

## Changed

- `infra/terraform/modules/retraining/main.tf` (new): `panic-retrain-weekly` schedule, `panic-retrain-on-drift` rule and its pipeline target.
- `infra/iam/retrain-trigger-trust.json`, `retrain-trigger-policy.json` (new): the `panic-retrain-trigger` role, limited to starting `panic-training`.
- `infra/terraform/environments/dev/main.tf`: registers the role in `local.roles` and adds `module "retraining"`.
- `infra/terraform/environments/dev/variables.tf`, `terraform.tfvars`: the `retraining` switches, weekly off and drift on.
- `tests/test_infra.py`: seven new tests and `import re`; no existing test changed. The seventh (Dec 14) checks that
  the request token ends in `<aws.scheduler.execution-id>`, is 32 to 128 characters and reaches Scheduler unescaped.
- `docs/design/xops-plan.md`: both trigger rows say built; retraining removed from the "not built yet" sentence.
- `docs/runbook.md`: one line each under `panic-drift` and `panic-live-recall`.
- `docs/adr/2026-12-12-caden-retrain-triggers.md` (new, proposed).

`infra/teardown.ps1` and `infra/rebuild.ps1` need no change: they flip `paused`, and both triggers are DISABLED
whenever it is true. Checked by reading the scripts, not by running them.

## Claim

- Claim file: `coord/claims/caden--retrain-triggers.md`, written by agent, tests mode `add`. Paths added later: none.
- Person: commit and push the claim file on its own (`claim: retrain triggers`) so the board shows it.
- `coord.py lint` warns that the monitor-drift and Joe claim files are on main and should be deleted by a person.

## Touched other lanes

- `infra/iam/retrain-trigger-trust.json`, `retrain-trigger-policy.json` and the role entry in
  `environments/dev/main.tf`: IAM is Tom's in `docs/contracts.md`. Ping Tom.

## Outside the paths the task listed as expected

`environments/dev/main.tf`, `variables.tf`, `terraform.tfvars`, the new ADR, this log and the claim file.

## Checks

`PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv/bin/python scripts/check.py`: lint ok, coord lint ok, scope ok, tests
FAILED (319 passed, 1 failed, run Dec 14). The failure is `tests/test_demo_bank_scoring.py`
(`ModuleNotFoundError: No module named 'flask'`). Flask is pinned in `requirements-dev.txt` but not installed in
this `.venv`; neither that test nor `app/` is changed here. Bandit is not installed locally.

## Decisions

- The weekly schedule's input has a `ClientRequestToken` besides `PipelineName`. The SageMaker API marks it required
  (32 to 128 characters), and I found nothing saying Scheduler fills it in. (ADR: `docs/adr/2026-12-12-caden-retrain-triggers.md`)
- Request token, checked Dec 14: it was already `panic-retrain-weekly-<aws.scheduler.execution-id>`, not a fixed
  string, so `main.tf` is unchanged. AWS describes the ID as unique for each attempted invocation, so a retry also
  gets a new token and could start a second run if the first call had in fact succeeded. The 21-character prefix
  reaches 32 with an ID of 11 or more characters; AWS's example has 16 but documents no length. A longer prefix would
  remove that assumption, but the existing test pins this string and the claim's tests mode (`add`) does not allow
  editing it.
- The trust policy limits both services to this account (`aws:SourceAccount`), as `scheduler-trust.json` does.
- The pipeline ARN is built in `environments/dev/main.tf`, so module `ml` is unchanged.
- The drift row in the XOps plan carries the requested wording, "weekly off by default". The drift trigger itself is
  on by default, so that row could read better.

## Not checked

- No Terraform or AWS: the HCL was read, not validated. CI runs `terraform fmt -check` and `validate` on the pull request.
- Neither trigger has ever fired. Whether Scheduler accepts the input is the main open risk. A failed invocation
  raises no PANIC alarm (hand-test step 7).

## Worth knowing

- The pipeline trains on the fixed `processed/calchas/` data, so a run started by drift does not learn from the
  drifted telemetry. It gives much the same model until the training data changes.
- A drill that raises `panic-drift` also starts a run. An alarm already in ALARM at rebuild starts nothing.

## Optional requests

- none

## Cost

EventBridge Scheduler and rules are free at this volume, and so is IAM. Each training run is the real cost, about
$0.02 (`docs/cost.md`). With weekly off the triggers cost $0 unless an alarm fires, then about $0.02 each time it
enters ALARM. Turning weekly on adds about $0.09 a month.

## Hand-test (RJ)

1. After merge, from main: `powershell -ExecutionPolicy Bypass -File infra\terraform\tf.ps1 plan` → 6 to add: the
   `panic-retrain-trigger` role, policy and attachment, the schedule, the rule and its target. 0 to destroy.
2. The plan will probably not say "0 to change". Expected in-place updates:
   - the Lambda functions (`source_code_hash` known after apply): adding a role to module `iam` makes Terraform
     read their zip files at apply time. The code is the same.
   - `aws_sagemaker_pipeline.training`: the recorded git commit and time, if main moved since the last apply.
   - anything merged but not yet applied (for example `panic-monitor`).
   Stop on any destroy or replace, or on a change not in this list.
3. `tf.ps1 apply`. While `paused = true`: EventBridge > Scheduler > `panic-retrain-weekly` is Disabled, and
   EventBridge > Rules (default bus) > `panic-retrain-on-drift` is Disabled.
4. After `infra\rebuild.ps1`: the rule is Enabled, the schedule still Disabled.
5. Drift trigger (starts a real run and emails the alert list). If the alarm is already in ALARM, set it to OK first.
   `aws cloudwatch set-alarm-state --alarm-name panic-drift --state-value ALARM --state-reason "trigger test" --region us-east-1 --profile panic`
   → within a minute or two, SageMaker > Pipelines > `panic-training` has a new execution.
6. When that run finishes, any version it registers is `PendingManualApproval` and the endpoints are unchanged.
7. Weekly trigger (needs the stack unpaused): temporarily set `weekly_enabled = true` in `terraform.tfvars`, and
   `schedule` in `environments/dev/main.tf` to a daily time a few minutes ahead in Mountain time (for example
   `cron(30 14 * * ? *)`), then apply → a new `panic-training` execution at that time. If none appears, look at the
   CloudWatch metric `AWS/Scheduler` `TargetErrorCount`. Put both values back and apply.
