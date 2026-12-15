# PANIC runbook

What to do when an alarm emails `panic-alerts`, and the routine operations (pause, promote, roll back, stop
actions). Every alarm description starts with its tier and links to its section here. Owner: Caden (MLOps and
reliability). Targets and budgets: [slo.md](slo.md). The system is Terraform (`infra/terraform`, README there);
`infra/01-...ps1` to `infra/11-...ps1` are the history of how it was first built by hand.

Before any command below: AWS CLI v2, region `us-east-1`, a profile signed in to the host account `701145280839`
(`aws login --profile panic`), and `AWS_PROFILE=panic` set in your shell. Lasting changes go through
`infra/terraform/environments/dev/terraform.tfvars` and `tf.ps1 apply`: a change made by hand is undone by the next
apply. Say in the team chat before you change
anything live, and say when you are done.

## Alert tiers and escalation

| Tier | Meaning | Alarms | Who is told, and how | Response SLA |
|---|---|---|---|---|
| P1 | Wrong action taken, or about to be, on hardware | `panic-alert-storm` | Wake the on-call and page the lead (RJ): SNS email plus a call or @everyone in the team chat | 15 minutes |
| P2 | Predictions missing or untrustworthy | `panic-hourly-failed`, `panic-hourly-missed`, `panic-actions-failed`, `panic-live-recall` | On-call: SNS email | 60 minutes, inside the working session |
| P3 | Degraded but safe | `panic-data-quality`, `panic-drift`, `panic-ci-build-failure` | Team chat message plus a GitHub issue | Next working session |
| P4 | Worth a record, no action now | `panic-hourly-slow` | GitHub issue only | Weekly review |

On call: the team has no pager. During the demo period the on-call is whoever last ran `infra/rebuild.ps1`, until
they run `infra/teardown.ps1`. Beyond the on-call: the lane owner (table below), then RJ as lead. In production the
SNS topic would feed a paging service; the tiers and SLAs stay the same.

Model-specific harms are P1 even without an alarm: a model alerting on a whole class of hardware (bias across
server types), or the shadow model's scores reaching the action path.

| Area | Owner |
|---|---|
| Simulator, Glue data contract, Feature Store, schedule | Tom |
| Training, thresholds, model quality | RJ |
| Pipeline, registry approvals, endpoints, monitoring, alarms, this runbook | Caden |
| Scorer actions, Step Functions, API, dashboard app, audit log | Joe |

### Suppression rules

1. **Planned pause (built).** `paused = true` (`infra/teardown.ps1`) mutes every `panic-*` alarm's actions while the
   system is paused and `infra/rebuild.ps1` turns them back on with the same apply that restarts it. Without it, `panic-hourly-missed` would email
   every hour of every pause.
2. **One cause, one page (designed, not yet deployed).** While `panic-hourly-failed` is in ALARM,
   `panic-hourly-missed` stays quiet: both fire for the same broken run. The mechanism is a CloudWatch composite
   alarm on `panic-hourly-missed` with `ActionsSuppressor` set to `panic-hourly-failed`, and the email action moved
   from the metric alarm to the composite.
3. **Drills (built, by process).** During a drill from the testing guide, the drilled alarm is expected to fire and
   is not escalated beyond the drill owner. The drill owner announces start and end in the team chat.

### Graceful degradation

PANIC only adds early warning; the hardware runs without it. When PANIC cannot be trusted and cannot be fixed
quickly, fall back to what the fleet did before PANIC: the HBM's own ECC corrects single-bit errors, the vendor's
row repair and sparing handle hard faults, and an uncorrectable error crashes the job back to its last checkpoint.
To get there: stop actions ([kill switch](#stop-all-actions-fast)), keep scoring so the record continues, and tell
operators that warnings are advisory until the incident is closed.

## Alarms

### panic-alert-storm

**Detection.** P1. Over 10% of the parts scored in an hour raised an alert, row, column and bank together
(`PANIC/Scoring` `Alerts` over `PartsScored`). Failures run at under 1% of parts, so normal is a few percent. A share,
not a count, so catch-up runs after a pause do not trip it. Confirm on the dashboard: "Alerts per hour" jumps and
"Live precision" falls a few hours later.

**Triage (< 5 minutes).**
1. Was a model promoted in the last day? `aws lambda get-function-configuration --function-name panic-score-hour
   --query Environment.Variables.MODEL_VERSION`. Compare with the newest `docs/rollouts/` record.
2. Is a drill running? `TEMP_SHIFT` or `BAD_SHARE` set on `panic-sim-tick` can push scores up.
3. Which level: the dashboard's stacked bars.

**Containment options.**
- A, new model: [roll back](#roll-back-a-model). This alarm is the rollback trigger for every promotion.
- B, cause unknown: [stop all actions](#stop-all-actions-fast) and run in [degraded mode](#graceful-degradation)
  until the cause is found. Bank approvals waiting in the dashboard: reject them.

**Escalation.** Page RJ (model owner) straight away; page Joe if actions already ran on healthy parts. SLA 15 minutes.

**Resolution verification.** `panic-alert-storm` back to OK for 3 hourly runs in a row, with the alert share back
under 5%.

**Post-incident actions.** Within 24 hours: list every action taken in the storm from `panic-audit` and undo the
reversible ones (row retirements, column offlining). Postmortem required: yes, always.

### panic-hourly-failed

**Detection.** P2. An hourly run ended FAILED, TIMED_OUT or ABORTED (`AWS/States` `ExecutionsFailed` at least 1).
SLO 1 (freshness). Secondary: `panic-hourly-missed` follows if the next run fails too.

**Triage (< 5 minutes).**
1. Step Functions > `panic-hourly` > newest failed execution > Graph view. The red state names the stage.
2. By stage:
   - `Simulate`: Lambda `panic-sim-tick` logs. Usually a missing env var (`BUCKET`) after a drill.
   - `CheckAndLoad`: Glue job `panic-validate-ingest` run details. Over 20% bad rows fails the hour on purpose
     (see [panic-data-quality](#panic-data-quality)).
   - `Score`: Lambda `panic-score-hour` logs. `Could not find endpoint` means the system is half paused: run
     `infra/rebuild.ps1`. Repeated `ModelError` after a deploy: [roll back](#roll-back-a-model).
   - `Monitor`: Lambda `panic-monitor` logs. Monitoring failing does not lose scores; fix in the next session.

**Containment options.**
- A: fix the stage and let the next run catch up. The scorer scores every unscored hour on its next run, so nothing
  needs replaying.
- B: two failures in a row with no fix in sight: [pause](#pause-and-resume). The fleet runs in
  [degraded mode](#graceful-degradation); no warnings are lost that the hardware needed.

**Escalation.** Fails two hours in a row: the failing stage's owner (table above). SLA 60 minutes.

**Resolution verification.** The next scheduled execution ends SUCCEEDED, `panic-hourly-failed` returns to OK, and
`python reliability/slo_report.py --days 1` shows no unscored hours.

**Post-incident actions.** Within 24 hours: a note in `docs/incidents/` with the stage, cause and fix.
Postmortem required: yes if 3 or more hours failed, or the freshness budget dropped under half.

### panic-hourly-missed

**Detection.** P2. No successful run for two hours (`ExecutionsSucceeded` under 1, missing data counts as
breaching). Secondary: the Step Functions history shows no executions, or only failed ones.

**Triage (< 5 minutes).**
1. Is it paused on purpose? `aws scheduler get-schedule --name panic-hourly --query State --output text`.
   `DISABLED` with nobody mid-session means someone paused it: confirm in the team chat.
2. `ENABLED` but no executions: EventBridge Scheduler > `panic-hourly` > target, and check that the scheduler role
   (`infra/iam/scheduler-policy.json`) can start the state machine.
3. Executions exist but all fail: follow [panic-hourly-failed](#panic-hourly-failed).

**Containment options.**
- A: `tf.ps1 apply`: Terraform puts the schedule back to what `terraform.tfvars` says; the next run catches up.
- B: if the schedule cannot be fixed this session, leave it paused and run in [degraded mode](#graceful-degradation).

**Escalation.** Schedule or scheduler role broken: Tom. SLA 60 minutes.

**Resolution verification.** A SUCCEEDED execution started by the scheduler (not by hand), and
`panic-hourly-missed` back to OK.

**Post-incident actions.** Within 24 hours: incident note. Postmortem required: yes if nobody knew why it stopped.

### panic-hourly-slow

**Detection.** P4. A run took over 15 minutes (`AWS/States` `ExecutionTime` max over 900,000 ms), so that hour
missed the freshness SLO. Normal is about 90 seconds.

**Triage (< 5 minutes).**
1. Open the slow execution's Graph view and sort events by duration.
2. Usual causes: endpoint cold starts on all six endpoints at once (about 6 s each, more after a long pause); the
   Glue job waiting for capacity; the scorer catching up many hours after a pause (`MAX_HOURS_PER_RUN`, 24).

**Containment options.**
- A: one slow hour after `rebuild.ps1` is expected catch-up: note it, nothing else.
- B: slow every hour: lower `MAX_HOURS_PER_RUN` so catch-up spreads over several runs.

**Escalation.** Two slow hours in a row that are not catch-up: raise it as P2 to the slow stage's owner.

**Resolution verification.** The next run's `ExecutionTime` under 900,000 ms and the alarm back to OK.

**Post-incident actions.** Within 24 hours: a GitHub issue with the stage timings. Postmortem required: no, unless
it repeats three days running.

### panic-actions-failed

**Detection.** P2. An action workflow (retire row, offline column, bank approval) failed, so an alert may not have
been acted on (`panic-actions` `ExecutionsFailed` at least 1). SLO 3. An expired bank approval ends normally and does
not fire this.

**Triage (< 5 minutes).**
1. Step Functions > `panic-actions` > failed executions. The input names the part, level and score.
2. Check the audit row in DynamoDB `panic-audit` for that `entity_id`: is the decision recorded?

**Containment options.**
- A: fix the cause with Joe, then decide by hand whether the part still needs the action. If it is still alerting,
  the next hourly run starts a new workflow after the 24-hour dedup window.
- B: workflows failing on every alert: [stop all actions](#stop-all-actions-fast) and run in
  [degraded mode](#graceful-degradation).

**Escalation.** Joe (workflow owner). SLA 60 minutes.

**Resolution verification.** The next `panic-actions` execution ends SUCCEEDED and the alarm returns to OK; the part's
audit row shows a decision.

**Post-incident actions.** Within 24 hours: incident note listing the parts that went unactioned.
Postmortem required: yes if a part failed while its action was stuck.

### panic-live-recall

**Detection.** P2. Over the last day the models caught fewer than half of the parts that really failed (live
recall under 0.5, all levels, graded at H+2). Secondary: "Live precision" and "Failures flagged before they
happened" on the dashboard.

When this alarm enters ALARM it also starts a `panic-training` run (unless the system is paused or `drift_enabled` is false); the new versions still wait for Caden's approval.

**Triage (< 5 minutes).**
1. PANIC dashboard > "Live recall": which level, and since when?
2. Check for drift first ([panic-drift](#panic-drift)): moved inputs are the usual cause.
3. Check the thresholds the scorer is using:
   `aws lambda get-function-configuration --function-name panic-score-hour --query Environment.Variables`.
   They must match the registry version in `MODEL_VERSION`.

**Containment options.**
- A: thresholds wrong after a promotion: [roll back](#roll-back-a-model).
- B: model genuinely missing failures: keep scoring and tell operators warnings are advisory. Do not lower
  thresholds by hand to raise recall; that breaks the precision promise the actions are priced on.

**Escalation.** Under the floor for a full day: RJ (model owner), with a retraining request. SLA 60 minutes.

**Resolution verification.** `panic-live-recall` back to OK, and `python reliability/slo_report.py --days 7` shows
SLO 4 met for every level.

**Post-incident actions.** Within 24 hours: incident note with the level, window and cause. Postmortem required:
yes if a retrained model is needed.

### panic-data-quality

**Detection.** P3. Over 5% of telemetry rows broke the data contract in an hour (normal is about 1%). SLO 2.
Secondary: `quarantine/` objects for the hour, and the dashboard's "Telemetry rows per hour".

**Triage (< 5 minutes).**
1. Is a drill running? `aws lambda get-function-configuration --function-name panic-sim-tick --query Environment`.
   `BAD_SHARE` set means someone is running the broken-telemetry drill: check the team chat before undoing it.
2. Otherwise read `s3://panic-dev-data-701145280839/quarantine/` for the hour: the `reason` column says which rule
   rejected the rows. A new reason on many rows usually means a schema change upstream (Tom).

**Containment options.**
- A: under 20% bad: nothing to do live. Scores for that hour came from the valid rows only.
- B: over 20% bad: the contract refuses the whole hour by design, so the hour runs in
  [degraded mode](#graceful-degradation) until the upstream fix lands.

**Escalation.** A new rejection reason, or over 5% for 3 hours: Tom. Next working session.

**Resolution verification.** `RowsQuarantined / RowsReceived` under 5% for the next hourly run and the alarm back to
OK.

**Post-incident actions.** Within 24 hours: a GitHub issue naming the rule and the share rejected.
Postmortem required: no, unless the hour was refused (over 20%).

### panic-drift

**Detection.** P3. Telemetry moved away from what the models were tested on: worst feature PSI over 0.25 for three
hours in a row. Secondary: `monitoring/drift/` in S3 and the dashboard's "Feature drift".

When this alarm enters ALARM it also starts a `panic-training` run (unless the system is paused or `drift_enabled` is false); the new versions still wait for Caden's approval.

**Triage (< 5 minutes).**
1. `monitoring/drift/` in S3: which level and feature. PSI under 0.1 stable, 0.1 to 0.25 watch, over 0.25 moved.
2. Is the hot-data-hall drill on (`TEMP_SHIFT` on `panic-sim-tick`)? Then it is working as designed: end the drill.

**Containment options.**
- A: real drift, precision holding: keep scoring (the monotone models stay safe on error counts) and watch live
  precision.
- B: drift and precision falling: treat warnings as advisory ([degraded mode](#graceful-degradation)) until a
  retrained version passes shadow and the [promotion gate](#promote-a-shadow-model).

**Escalation.** Drift for 24 hours, or alongside `panic-live-recall`: retraining request to RJ.

**Resolution verification.** Worst PSI under 0.25 for 3 hourly runs and `panic-drift` back to OK, or a retrained
version promoted through the gate.

**Post-incident actions.** Within 24 hours: note which feature moved and why (firmware, cooling, workload).
Postmortem required: no, unless model quality fell with it.

### panic-ci-build-failure

**Detection.** P3. A CodeBuild run of `panic-ci` failed (`AWS/CodeBuild FailedBuilds` at least 1), emailed through
`panic-model-approvals` (the CI/CD stack's topic, `pipeline.yaml`). Nothing live changed: serving only changes through
`terraform.tfvars`. Any version the run registered was rejected in post_build.

**Triage (< 5 minutes).**
1. CodePipeline > `panic-cicd` > the failed run > Build > details, or CodeBuild > `panic-ci` > the build's log.
2. Which phase failed? `PRE_BUILD`: a unit test, lint or bandit (nothing was trained). `BUILD`: the training pipeline
   or a model gate. CloudWatch `PANIC/CI BuildSucceeded = 0` means it reached the gates; no data point means it did
   not.
3. A gate failure names the level and the rule in the test report (`reports/model-gates.xml`, also in the CodeBuild
   Reports tab), for example `FAIL average precision 0.256 vs champion v3 0.356`.

**Containment options.**
- A: a code or test failure: fix it on a branch; the next push to the trigger paths runs again.
- B: a gate failure (the model got worse): do not approve anything from this run (it is already Rejected); RJ looks
  at the evaluation report and the training data before the next run.
- C: the training pipeline failed: SageMaker > Pipelines > `panic-training` > the execution; usually Spot capacity
  or a quota. Rerun with "Release change" in CodePipeline.

**Escalation.** RJ (models), Caden (pipeline). SLA: next working session.

**Resolution verification.** The next run is green to the ManualApproval stage and the alarm returns to OK.

**Post-incident actions.** A gate failure gets a line in `docs/evaluation.md` if it changed what we believe about a
model. Postmortem required: no, unless a rejected version was deployed anyway.

## Drift detection plan

**Drift types, most likely first.**
1. Data drift in the environment: a hotter data hall, new cooling, a power cap. Temperature and power move first.
2. Concept drift from hardware change: a new firmware ECC policy, a new HBM generation (the data is HBM2 only) or
   new workloads change which error patterns come before a failure. This is the dangerous one: inputs can look
   normal while the meaning of a pattern changes.
3. Model degradation from fleet aging: error counts rise slowly as parts age, so more parts sit near the threshold.

**Tests per feature.** Baseline: the held-out test rows the model was evaluated on (per level).

| Feature | Test | Threshold | Status |
|---|---|---|---|
| `temp` | PSI, 10 quantile bins | 0.1 watch, 0.25 drift | Built (`panic-monitor`) |
| `peak_power` | PSI, 10 quantile bins | 0.1 watch, 0.25 drift | Built |
| `aver_power` | PSI, 10 quantile bins | 0.1 watch, 0.25 drift | Built |
| Correctable-error count per part (`ce_row_cell_number`, `ce_col_cell_number`, bank `ce_cell`) | PSI, 10 quantile bins | 0.25 drift | Built (hourly, monitor Lambda) |
| Prediction mix (share of parts alerting, per level) | PSI on the score distribution | 0.25 drift | Owed |
| Every model feature, daily | Evidently report, PSI | 0.25 drift | Built (daily Evidently job, RJ) |

A drift alarm driven only by bank's `ce_cell` (it peaked at 0.23 on unshifted simulated data) is weak evidence: check
row and col first.

**Concept drift proxy.** Labels arrive late: a failure is only known once the next hour has passed, and PANIC
grades hour H at H+2. Two proxies come sooner:
- Score distribution shift (the prediction-mix PSI): available the same hour (not built yet), lag zero. A rise in alerts with no
  rise in input drift points to concept drift or a bad model.
- Warning lead time ("Average warning time" on the dashboard): available at H+2. Falling lead time with stable
  recall means failures are arriving with less warning than the model learned.

## Procedures

### Pause and resume

Pause after every work session: `powershell -ExecutionPolicy Bypass -File infra\teardown.ps1`. Resume:
`infra\rebuild.ps1`. Both keep all data; details in `docs/testing-guide.md`.

### Approve a model version

Caden approves each level's new version in the registry, after reading its evaluation report.
`python reliability/approve.py check --level row --version 5` reads the pending version and the current champion
from the registry and checks the promotion rules: lift at least 10, the precision floor met, no regression against
the champion (average precision no more than 0.02 below), and lineage recorded. It prints a `WARNING` line for a
regression and, when every rule passes, the exact `update-model-package` command with the evidence in
`--approval-description`. It never changes AWS.

Since Dec 13 new versions arrive through CodePipeline `panic-cicd` (Lab 4): a push to `main` that changes the model
code (`ml/train.py`, `ml/tracking.py`, `ml/evaluate.py`, `reliability/approve.py`, `tests/gates/`, `buildspec.yml`)
runs the tests, trains every level, runs the pytest model gates on what it trained and stops at **ManualApproval**,
which emails `panic-model-approvals`. Then:

1. Open the build's report (CodeBuild > Reports, or `reports/` in the build artifact): every level's gate lines.
2. For each registered version: `python reliability/approve.py check --level <level> --version <n>`, then run the
   approve command it prints (or Approve in the Model Registry).
3. Approve the ManualApproval action in CodePipeline with a one-line note (who, which versions). Reject it if
   any version should not ship, and reject that version in the registry.
4. To serve it, change `live_model_version` (or `shadow_model_version`) in `terraform.tfvars` and apply, as in
   [Promote a shadow model](#promote-a-shadow-model).

To run it without a push: CodePipeline > `panic-cicd` > Release change. `infra\train.ps1` still runs the same
training pipeline by hand, without the gates.

### Promote a shadow model

1. Approve the new version for each level ([above](#approve-a-model-version)). `promote.py plan` refuses a version
   that is not Approved.
2. `python reliability/promote.py check --days 3` must pass for every level (gate in [slo.md](slo.md)).
3. `python reliability/promote.py plan --version 4` writes `build/rollout-v4.json` and prints the
   `terraform.tfvars` change to promote and to roll back. Read the before and after scorer settings in the record.
4. Tell the team, make the change in `infra/terraform/environments/dev/terraform.tfvars`, run `tf.ps1 plan` (it
   shows the endpoints and scorer settings that change) and `tf.ps1 apply`, then watch the next hourly run: all four
   steps green, alerts per hour within 2x of the shadow's, no endpoint errors. `panic-alert-storm` is the rollback
   trigger. Commit `terraform.tfvars`.
5. The shadow endpoints go away with `shadow_model_version = null`; the old live version stays deployable through
   `retained_model_versions`.
6. Commit `build/rollout-v4.json` as `docs/rollouts/rollout-v4.json`: it is PRR evidence.

### Roll back a model

Set `live_model_version` back to the previous version in `terraform.tfvars` (the rollout record's
`terraform.rollback` lines), `tf.ps1 apply`, and commit. Its endpoint configs still exist while it is in
`retained_model_versions`, and its thresholds are still in `model_thresholds`, so the apply only repoints the
endpoints and resets the scorer settings. Target: under 10 minutes, most of it waiting for the endpoints. Trigger: `panic-alert-storm`, or `panic-live-recall` within a day
of a promotion.

### Stop all actions fast

There is no actions-off switch in the scorer yet (requested from Joe: `ACTIONS_ENABLED`). Until it exists:

- Fastest, stops everything: `powershell -ExecutionPolicy Bypass -File infra\teardown.ps1` (`paused = true`;
  review the plan and type yes, a few minutes). It turns off the schedule and removes the endpoints.
- Waiting bank approvals: reject them in the dashboard, or let them expire after 24 hours.

### Capture evidence (verify, apply, teardown)

The class's evidence pattern: every step's output saved next to the docs, one PASS/FAIL line per check with what was
observed.

```powershell
infra\terraform\tf.ps1 plan  2>&1 | Tee-Object docs\evidence\final-plan-output.txt
infra\terraform\tf.ps1 apply 2>&1 | Tee-Object docs\evidence\final-apply-output.txt
python scripts\verify.py --expect running --out docs\evidence\final-verify-running.txt
powershell -ExecutionPolicy Bypass -File infra\teardown.ps1 2>&1 | Tee-Object docs\evidence\final-teardown-output.txt
python scripts\verify.py --expect paused  --out docs\evidence\final-verify-paused.txt
```

`verify.py` exits 1 on any FAIL. `--expect paused` is the teardown check: schedules off, alarms muted, no served
endpoints, no training or processing job and no CodeBuild run in progress, and the data stores still there. The
CI/CD stack stays up while paused: it costs nothing until a push runs it.

### Run the failure drills

Three drills in `docs/testing-guide.md`, Level 4 (drift, broken telemetry, telemetry falls apart). Save the alarm
email and the `describe-alarm-history` output for each in `docs/evidence/`: they are the PRR's proof that alerts
fire.
