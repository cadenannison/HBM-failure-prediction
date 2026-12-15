# Tom: remaining decisions, design and implementation

Assessed December 14, 2026 on branch `tom-infra`. This is a proposed work plan,
not an approval to change contracts or operate AWS.

## Approved scope and implementation update

Latest update: Tom approved a `Clean -> Prep -> Train` flow that removes rows
violating hard rules, records every exclusion and preserves original train/test
and CV assignments. Numeric feature rules now match hourly and on-demand
inference. The one server outlier is removed from a separate cleaned snapshot;
all four retained tables pass Prep. See
[`2026-12-14-tom-training-cleaning.md`](../adr/2026-12-14-tom-training-cleaning.md).
The strict-rejection discussion below records the earlier decision for context.

Tom subsequently specified exact ordered training columns, finite values,
hourly-contract numeric rules, binary labels with at least one failure, and
per-file SHA-256 reports. He approved rejecting failed hourly partitions before
publishing accepted data. These are now implemented in `ml/prep.py`, the training
pipeline and `glue/validate_and_ingest.py`, with new offline regression tests.
The design decision is recorded in
[`2026-12-14-tom-data-validation.md`](../adr/2026-12-14-tom-data-validation.md).

Strict validation identifies a real input blocker: the committed server table
has `Temp=27.46472211` at CSV line 18,425. The specified range is 0-20, so the
new all-level Prep correctly blocks training on that dataset. No data was changed
or filtered and no range exception was inferred.

Permissions are retained. Read-only checks using `rjs-panic` verified MFA and
budget state; the findings and the prepared local recipient configuration are in
[`tom-mfa-budget.md`](tom-mfa-budget.md). Existing pause/resume behavior is kept;
permanent teardown, architecture changes and feedback training are out of scope.
The remaining sections below preserve the original assessment for context.

## Basis and ownership

I interpret `hbmfilure` as the supplied
[`hbm-failure-ml-project-revised (3).pdf`](../../hbm-failure-ml-project-revised%20%283%29.pdf),
an 11-page export titled "How PANIC works", dated December 10. Its revised
assignment takes precedence over the November team plan when identifying Tom's
work. Current code and later saved evidence determine whether that work remains.
No local file named exactly `hbmfilure` was found; confirm the intended source if
that name refers to a different document.

The PDF assigns Tom the foundation (IAM, S3, Budgets, teardown), training data,
training-data prep checks, schedule, hourly workflow, simulator, Glue and Feature
Store; Kinesis is a stretch. Tom also owns the architecture diagram, refreshed
scaling numbers and README (pages 2, 4, 9-11).

The revised split assigns Terraform deployment and the abstract to RJ; pipeline
wiring, approval and monitoring to Caden; scoring, actions, app, presentation and
video to Joe. The repository's `docs/contracts.md` still assigns
`statemachine/` to Joe. Tom should coordinate any hourly-workflow changes with Joe
and disclose that lane crossing. The revised responsibility does not silently
rewrite the repository's ownership or interface contracts.

## Already implemented: verify and maintain rather than rebuild

| Item | Current evidence | Remaining qualification |
|---|---|---|
| Host account and storage | `sources/02-final-project/decisions-log.md` records the move to RJ's account `701145280839`; `infra/terraform/modules/storage/main.tf` defines versioning, encryption, public-access blocking and retention | Tom's separate `infra/iam` root targets the old account and is explicitly not applied in the host account |
| Calchas upload and Feature Store | `infra/terraform/modules/data/main.tf` uploads training tables and the held-out replay pool, deploys Glue and defines three online/offline feature groups | Training currently reads `processed/calchas/`, not the offline Feature Store |
| Schedule and hourly orchestration | `modules/workflows/main.tf` defines `cron(5 * * * ? *)`; `statemachine/panic-hourly.asl.json` runs SimulateFleet -> CheckAndLoad -> Score -> Monitor | Maintain the 15-minute freshness target; review failure/retry behavior |
| Simulator and drift injection | `lambdas/sim_tick/app.py` implements deterministic replay, six-hour catch-up, `BAD_SHARE` and `TEMP_SHIFT`; `tests/test_sim_tick.py` covers the drift switch | A drift scenario is already coded; the remaining task is rehearsal and evidence with Caden |
| Running deployment | `docs/evidence/final-verify-running.txt`, December 14 at 19:15 UTC: 0 failures, 2 warnings; Glue, three feature groups, live endpoints, schedules and eight alarms pass | This is saved evidence, not a fresh AWS inspection. Warnings are a pending GitHub connection and no CodeBuild runs |
| README and architecture | `README.md`, `docs/architecture.md`, `docs/architecture.svg` and `.png` now describe the implemented system | RJ's December 14 hand-back records this work; Tom should review and assemble rather than recreate it |
| Budget and pause/resume | Budget resource in `modules/monitoring/main.tf`; `infra/rebuild.ps1` and `infra/teardown.ps1` exist | Budget is created only if recipients are configured. Pause preserves data and may preserve the independent demo endpoint |

## Ordered work plan

### 1. P0: complete the training-data preparation handoff

**Decide with RJ and Caden:** agree the accepted columns and their order per
level, binary-label rules, invalid-file policy, and the manifest consumed by the
pipeline. Keep the existing episode-safe split and evaluation/replay exclusion.
The hourly telemetry validator cannot simply be applied to training CSVs: training
tables have their own feature headers and labels rather than the telemetry envelope.

**Design:** a deterministic validator over the exact staged training inputs. Check
required columns/order, numeric finite values, approved feature ranges and count
rules, nonempty data, and valid labels. Reject invalid labels before integer
conversion. Produce per-file hashes and a stable manifest identifying the exact
data, validation outcome, level and row counts. Train must consume the same
validated snapshot, not mutable files reread after validation.

**Implement, Tom:** a reusable training-data validation module in a newly claimed
path (for example `glue/validate_training_data.py`) and new offline tests for valid
tables, missing/reordered columns, NaN/infinity, invalid labels, empty input and
deterministic hashes. Agree its callable/CLI and output with Caden first.
**Caden wires** the Processing Prep step before Train and carries the manifest
through lineage; **RJ confirms** the feature and label semantics. Do not create a
second competing Prep implementation in `ml/`.

**Done when:** valid data passes with repeatable hashes; bad data prevents Train;
a model version can identify the exact validated data it used. `ml/make_pipeline.py`
currently starts directly with Train and has no Prep step. Caden's expired
`caden/prep` claim is evidence of prior intent, not completed code; recheck the board
before implementation.

### 2. P0: fix publication of hours that fail the data-quality gate

**Observed defect:** `glue/validate_and_ingest.py:181-194` writes good records to
Feature Store, publishes `validated.csv` and `_SUCCESS`, then calculates whether
the rejected share exceeds the limit. The first workflow fails, but a later Glue
run treats that hour as done. `lambdas/score_hour/app.py:78` trusts `_SUCCESS`, so
a later successful workflow can score the rejected hour. This is a source-code
finding; it has not been reproduced against AWS.

**Decide:** confirm that exceeding the existing 20% bad-row threshold rejects the
whole hour, and define how a corrected hour is retried. Recommend enforcing that
existing gate before publishing accepted features. Keep the current boundary:
the code rejects shares strictly greater than 20%.

**Design and implement, Tom:** validate and count first; preserve quarantine and
quality metrics; publish accepted rows only after the hour passes; write
`_SUCCESS` last, after all accepted outputs and Feature Store writes succeed.
Make failed hours retryable. Coordinate any cleanup of already-published failed
hours with the account operator and Joe; do not mutate historical data as part
of this assessment.

**Done when:** new offline tests cover >20% bad rows, exactly 20%, empty/header-only
files, interrupted Feature Store writes and corrected retries. Failed hours have
no readiness marker and are not scored on the next workflow. Confirm policy in
a proposed ADR before implementation; preserve the published marker schema.

### 3. P0: settle identity, budget and account-lifecycle choices

**Decide with RJ:** retain the current host-account setup for the course demo, or
plan an explicit migration to scoped human access. Do not apply Tom's old IAM
stack over the host users: its README warns about account mismatch and case-insensitive
username collisions. Separate IAM runtime roles from the human-admin access decision.

**Design/implementation follow-up:** inventory the intended human identities and
MFA posture with the host operator; document accepted exceptions and future access
scope. The December 13 inventory in `docs/security-assessment.md` reports three
admin users without MFA and a lab user's active long-lived key, contradicting the
earlier "all administrators with MFA" decision-log wording. Treat current status
as unverified until a person checks it. Tom coordinates remediation with the
identity owners and RJ.

Confirm budget recipients, amount and billing responsibility. The Budget resource
has `count = length(var.budget_alert_emails) > 0 ? 1 : 0`; its definition alone
does not establish an active alert, and the saved running verification does not
check Budgets. Account access, MFA, key removal and budget deployment are human
operations under this repository's rules.

### 4. P0: choose pause, demo availability and final destruction separately

**Decide:** which account is being cleaned up, what evidence/data to retain, who
executes cleanup, and when. Keep the old account `278634873542` cleanup separate
from the current host `701145280839`.

**Design:** three explicit outcomes: pause hourly work while retaining data;
optionally retain or remove the demo endpoint; permanently destroy the intended
project after export and review. The independent `demo_endpoint = true` in current
tfvars survives the normal pause switch. Include schedules, pending work,
retained stores and state in the review.

**Implementation/review, Tom with RJ:** reconcile the checked-in host-stack
teardown documentation with the pre-existing untracked `infra/destroy.py`,
`infra/destroy.ps1` and `docs/destroy.md`. Those untracked files default to the old
account; they are not proof that permanent host-account teardown is finished.
Likewise, untracked `infra/predict-role/` targets the old account and shadow
endpoint; the current host stack already has `modules/predict`. Decide whether
to retain those files as legacy work. Do not deploy them into the host stack by
assumption. No cleanup or deployment command was run during this assessment.

**Done when:** the operator has an account-specific reviewed procedure, retained
evidence and an explicit distinction between pause and permanent data loss.

### 5. P1: finish the architecture and scaling deliverables with current evidence

**Decide:** keep Kinesis and raw-event feature generation as documented future
work for the submission. The PDF calls Kinesis a stretch and raw-event feature
construction post-course work. A streaming ingest implementation is not the next
required Tom task.

**Design/document, Tom with RJ's feature rules:** describe the future path from
raw CE/UE events through per-component time-window aggregation and labels into
the existing feature schema, including event time, late arrivals, duplicates and
leak prevention. State that today's Glue job validates already-built feature rows.

Review the completed README and architecture rather than rewriting them.
Refresh `docs/scaling.md` with measurements from the current account or explicitly
label the December 2 figures as historical. Saved verification proves resource
presence, not current end-to-end latency or scaled throughput. Obtain permitted
measurements through a person; do not run load tests. Coordinate changes to
cost assumptions with Joe. For the assembled final document, assign all required
sections and link their owners' current versions; the PDF moves the abstract to RJ.

**Done when:** diagrams and prose agree with code, version 1 in the host account
is distinguished from recipe v4, training is shown reading Calchas in S3, and
current measurements are separated from projections. A single assembled final
design document is not established by the files inspected; confirm its location
with the team rather than assuming it is complete.

### 6. P1/P2: preserve graded data without contaminating evaluation

**Decide with RJ/Caden:** whether this submission only documents a future feedback
loop or implements a curated training snapshot. Replayed holdout rows are not new
independent fleet data, even after the monitor grades them.

**Design, Tom:** a versioned, reproducible join of accepted feature records with
mature truth by level/entity/time, with label horizon, source provenance and a
manifest. Reject missing/ambiguous joins, prevent duplicate inclusion on reruns,
and preserve the evaluation exclusion set. New storage prefixes, CSV columns or
lineage interfaces require the repository's explicit contract-change process.

**Implement later if selected:** storage/export and offline join/deduplication
tests, with RJ controlling train/evaluation membership and Caden integrating
pipeline consumption. Do not append the current replay holdout to training or
enable recurring retraining on that basis.

## Handoffs and recommended order

1. Tom/RJ/Caden agree Prep inputs, validation policy, manifest and split protection.
2. Tom implements Prep checks and the hourly data-quality publication fix in
   separately scoped work; Caden integrates Prep and Joe checks readiness behavior.
3. Tom/RJ settle human access, budget verification and account-specific teardown.
4. Tom refreshes architecture/scaling evidence and the final-document checklist.
   Caden records drift/alarm evidence using the existing simulator switches.
5. Curated feedback data and Kinesis follow only if time and agreed scope permit.

Caden and the repository administrator own completing the pending GitHub
connection and proving CodeBuild. Joe owns the app/action demo and video. These
are dependencies Tom should track, not implementations to silently take over.

## Assessment limits

Only the two assessment documents and this branch's coordination claim were
written. Application code, tests, contracts, dependencies and pre-existing
untracked work were left unchanged. No AWS calls, Terraform commands or live
regressions ran. Recommended behavior changes remain proposals; they need their
own claims and proposed ADRs when taken up.
