# Design docs: bring operating model and XOps plan in line with main

Branch: caden/docs-refresh · Agent: claude · Stage: docs · Issue: (none)

**Status: done.** Both design docs are updated.

## Changed

- `docs/design/operating-model.md`: brought in line with `main` and `docs/evidence/`, with one status per capability.
- `docs/design/xops-plan.md`: the same, applied from the draft after the claim was widened.

## Claim

- Claim file: `coord/claims/caden--docs-refresh.md`. The agent first wrote it for `operating-model.md` only, because
  `caden--retrain-triggers.md` still covered `xops-plan.md`. A person then rewrote it (`claimed_by: person`) with
  both paths.
- The same person removed the merged claims `caden--retrain-triggers.md` and `caden--monitor-drift.md`.
- Person: commit and push the claim file on its own (`claim: docs refresh`) so the board shows it. The two claim
  removals are already staged, so check what is staged before that commit.

## Two things in the task that do not match main

- The retraining module **is** on `main` (merge `53b6550`, PR #8). It is still not applied: it was merged at 16:00
  on Dec 14, after the last evidence (verify at 12:15). `main`'s copy of the module matches the branch.
- The Prep step is **not** on `main` (no `ml/prep.py`). It is on `caden/prep` (`f9d5d40`), whose claim has expired.

## Changed statements: operating-model.md

`verify` = `docs/evidence/final-verify-running.txt`, `apply` = `docs/evidence/final-apply-output.txt`.

| Statement now | Evidence |
|---|---|
| Alarms, dashboard, drift check and report schedule are deployed; eight alarms armed, none firing (was: alarms not deployed) | verify, apply |
| No drill or load test has run; no evidence of an alarm firing or an email arriving | no drill file in `docs/evidence/` |
| Hourly workflow and schedule deployed; no saved execution | verify |
| SLO report: built, no saved output | `reliability/slo_report.py` |
| `panic-ci-build-failure` added as a P3 alarm; created, never tripped | apply, `docs/runbook.md`, `pipeline.yaml` |
| `panic-alerts` has one confirmed subscriber | verify |
| Pause mutes alarms: 0 of 8 armed while paused | `docs/evidence/final-verify-paused.txt` |
| Composite suppression alarm: open | `docs/runbook.md` |
| Dashboard deployed; what it displays is not shown | verify |
| Error-count drift deployed (was: a gap) | apply (monitor Lambda updated after the Dec 12 merge), `lambdas/monitor/app.py` |
| Live grading deployed; no saved output | apply, `lambdas/monitor/app.py` |
| Daily Evidently report (was: weekly, a gap): schedule proven, delivery not | verify, `monitoring/evidently_report.py` |
| MLflow App deployed (was: a gap); no logged run shown | verify |
| Retraining on alarm: built, not yet applied | `infra/terraform/modules/retraining/main.tf` |
| Prediction-mix drift: open, needs held-out scores | `docs/runbook.md` |
| The v3 leak caveat applies to v3; this account serves v1 | `docs/slo.md`, `docs/evidence/final-leak-audit.txt`, verify |
| Fast stop is `teardown.ps1`, which also stops scoring (was: disable the schedule) | `docs/runbook.md` |
| Drill script on `caden/drills`, not on `main`; drills open | `git diff origin/main...origin/caden/drills` |
| Load test and `docs/incidents/`: open | `docs/lanes/mlops-reliability-plan.md`, `docs/runbook.md` |

## Changed statements: xops-plan.md

| Statement now | Evidence |
|---|---|
| MLflow and Evidently are deployed, no longer "not built"; Prep still not applied | verify, `caden/prep` |
| CI workflow: built, no run saved as evidence; the "134 tests" count is removed (352 pass locally today) | `.github/workflows/ci.yml` |
| CodePipeline stack deployed; first run open (connection `PENDING`, no builds) | verify |
| Gate is lift at least 10 and recall at least 0.30 in the deployed pipeline (was: live gate is lift-only) | apply, `ml/make_pipeline.py` |
| Registry: one Approved version each for row, col, bank; endpoints `InService` | verify |
| Approval check: lift 10, recall 0.30, floor 0.10/0.10/0.20, AP within 0.02 of champion, clean lineage; no saved output | `reliability/approve.py` |
| Shadow gate: 24 h, 5 failures, floor, recall 0.30, 0 shadow errors | `reliability/promote.py` |
| Shadow, promote, rollback: built, never applied | `modules/ml/main.tf`, `terraform.tfvars` (`shadow_model_version = null`) |
| Rollback is the `terraform.rollback` lines, not the record's CLI commands (the old text said the opposite) | `reliability/promote.py` |
| Retraining triggers built, not applied; code-change trigger open | `modules/retraining/main.tf`, verify |
| v4 sentence removed (v4 was in the old account) | `terraform.tfvars` |
| Data hash exists only in Prep | `ml/prep.py` on `caden/prep` |
| Rollback drill "on Dec 11" removed; it has not happened | no file in `docs/evidence/` |
| Deployment frequency: one saved apply, no pipeline runs | apply, verify |

## RJ to confirm

1. The retraining triggers are still not applied (`tf.ps1 plan` would show them to add).
2. Who the one confirmed `panic-alerts` subscriber is. P1 says on-call **and** RJ get the email.
3. Whether any `panic-hourly` run has succeeded and written drift and `live_quality` files.
4. Whether an Evidently report has appeared under `monitoring/evidently/`.
5. Whether the training run logged to MLflow.
6. Whether v1 passed `approve.py check`, and its lineage metadata.
7. Held-out scores for prediction-mix drift.
8. Whether v1's live recall is free of the effect that inflated v3's. `docs/slo.md` still speaks of v3.

## Touched other lanes

- none

## Checks

`PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv/bin/python scripts/check.py`: **lint ok, coord lint ok, scope FAILED, tests
ok** (352 passed). Bandit is not installed locally.

Scope fails only on `coord/claims/caden--monitor-drift.md` and `coord/claims/caden--retrain-triggers.md`: the claim
removals a person staged, which are outside this claim. The scope check reads uncommitted changes, so it should pass
once a person commits them. The agent did not unstage them or widen the claim. All other changed files are covered.

## Decisions

- Did not edit `xops-plan.md` until a person's claim covered it (ADR: none).
- "Built and verified" means deployed per an evidence file; each row says where that does not prove it ran.

## Not checked

- No AWS, Terraform or PowerShell. GitHub CI runs were not looked at.
- How the two Mermaid diagrams render.

## Optional requests

- none

## Hand-test

1. Preview both files in `docs/design/` → the diagrams render and each capability row has one status.
2. Compare the "Alarms" table with `docs/evidence/final-verify-running.txt` → "alarms: 8 of 8 exist", "8 of 8 armed".
3. Compare `xops-plan.md` section 2 with `reliability/approve.py` and `reliability/promote.py` → the thresholds match.
4. Commit the two claim removals, then run `python scripts/check.py` → all four checks ok.
