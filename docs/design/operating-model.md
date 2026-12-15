# Operating model: monitoring and reliability

Owner: Caden Annison (MLOps and reliability). Draft for the design document, Dec 14. Every claim names the file that proves it.

**Bottom line.** PANIC promises four things (scores within 15 minutes, clean telemetry, finished actions, kept precision) and watches them with eight tiered alarms. If PANIC cannot be trusted, the hardware's own ECC and sparing carry on as before. The alarms, dashboard, drift check and daily report schedule are deployed, and all eight alarms were armed with none firing on Dec 14 (`docs/evidence/final-verify-running.txt`). No drill or load test has run, so no evidence yet shows an alarm firing or its email arriving.

**Status words.** **Built and verified:** a file in `docs/evidence/` shows it deployed. That proves it exists in the account, not that it has done its job; the notes say where that difference matters. **Built, not yet applied:** code on `main` or a branch with no deploy or run evidence. **Open:** not done.

```mermaid
flowchart LR
  H[panic-hourly: simulate, validate, score, monitor] --> M[CloudWatch metrics]
  H --> Q[live_quality graded at H+2]
  M --> A{8 alarms, tiers P1 to P4}
  Q --> M
  A -- P1 --> PG[Page on-call and RJ, 15 min]
  A -- P2 --> EM[SNS email, 60 min]
  A -- P3 or P4 --> GH[Team chat and GitHub issue]
  PG --> RB[Roll back or stop actions]
  RB --> DG[Degraded mode: hardware ECC and sparing]
  A -. drift or live recall, not yet applied .-> RT[Start panic-training]
```

The tiers and responses are the runbook's process. SNS sends email only.

## SLOs and error budgets

| SLO | Target | Budget (30 days) | Freeze trigger |
|---|---|---|---|
| Freshness | 99% of hours scored within 15 minutes | 7.2 hours | 4 or more missed hours |
| Data quality | 99% of hours with at most 5% rows quarantined | 7.2 hours | 4 or more bad hours |
| Action reliability | 99.5% of action runs end without failure | 1 in 200 | Any unexplained failure in 7 days |
| Model quality | Precision at the floor (10% row and column, 20% bank), recall at least 50% | Floor, no budget | Any level under its floor |

| Capability | Status | Proof |
|---|---|---|
| The hourly workflow and schedule the SLOs measure | Built and verified (schedule `ENABLED`; no saved execution) | `docs/evidence/final-verify-running.txt` |
| SLO report over the live system | Built, not yet applied: a script run by hand, with no saved output | `reliability/slo_report.py` |

Targets: `docs/slo.md`. `python reliability/slo_report.py --days 7` reports all four. Paused time is not counted as downtime.

## Alarms, tiers and escalation

| Tier | Alarms | Response |
|---|---|---|
| P1 | `panic-alert-storm` (over 10% of parts alerting; the rollback trigger) | Page on-call and RJ, 15 minutes |
| P2 | `panic-hourly-failed`, `panic-hourly-missed`, `panic-actions-failed`, `panic-live-recall` | SNS email, 60 minutes |
| P3 | `panic-data-quality`, `panic-drift`, `panic-ci-build-failure` | Team chat and a GitHub issue |
| P4 | `panic-hourly-slow` | GitHub issue |

Source: `docs/runbook.md` (tiers and a six-section entry per alarm: detection, triage, containment, escalation, resolution, post-incident), `infra/monitoring/alarms/` (the eight) and `pipeline.yaml` (the build alarm). The team has no pager; the SNS email stands in for one.

| Capability | Status | Proof |
|---|---|---|
| The eight PANIC alarms, armed | Built and verified | `docs/evidence/final-verify-running.txt` |
| `panic-alerts` email topic | Built and verified: one confirmed subscriber; no saved alarm email | `docs/evidence/final-verify-running.txt` |
| `panic-ci-build-failure` alarm and its topic | Built and verified (created; no build has run to trip it) | `docs/evidence/final-apply-output.txt` |
| Pause mutes alarm actions | Built and verified: 0 of 8 armed while paused | `docs/evidence/final-verify-paused.txt` |
| Composite alarm silencing `panic-hourly-missed` while `panic-hourly-failed` fires | Open: designed, no code (owner Caden) | `docs/runbook.md`, suppression rules |

Drills are announced and not escalated (process, `docs/runbook.md`).

## Five monitoring layers

| Layer | Dashboard widgets (`infra/monitoring/dashboard.json`) |
|---|---|
| Infrastructure | Lambda errors, Endpoint latency |
| Pipeline | Hourly runs, Telemetry rows per hour |
| Model | Live recall, Live precision, Feature drift, Live vs shadow model |
| Application | Alerts per hour, Action workflows, Repeat alarms not re-actioned |
| Business | Failures flagged before they happened, Average warning time |

The `PANIC` dashboard is **Built and verified** (`docs/evidence/final-verify-running.txt`). No evidence file shows what its widgets display.

## Drift plan and live quality

The monitor Lambda computes PSI (10 quantile bins) on temperature, peak power, average power and the correctable-error count per level against the held-out data. `panic-drift` fires over 0.25 for three hours in a row. A daily Evidently job compares every model feature the same way. Hour H is graded at H+2 against ground truth, giving live precision, recall and warning lead time (`docs/contracts.md`, `monitoring/live_quality/`).

| Capability | Status | Proof |
|---|---|---|
| Feature and error-count drift in the hourly monitor | Built and verified (monitor code updated by the Dec 14 apply; no saved drift value) | `docs/evidence/final-apply-output.txt`; `lambdas/monitor/app.py` |
| Live grading at H+2 | Built and verified as deployed code; no saved `live_quality` output | `docs/evidence/final-apply-output.txt`; `lambdas/monitor/app.py` |
| Daily Evidently report | Built and verified for the schedule only (`panic-drift-report` `ENABLED`). No evidence that a report was produced or delivered | `docs/evidence/final-verify-running.txt`; `monitoring/evidently_report.py` |
| MLflow App `panic-mlflow` | Built and verified (created; no evidence file shows a logged run) | `docs/evidence/final-verify-running.txt` |
| Retraining on `panic-drift` or `panic-live-recall` | Built, not yet applied: merged to `main` after the last evidence | `infra/terraform/modules/retraining/main.tf` |
| Prediction-mix drift | Open: needs held-out scores from RJ | `docs/runbook.md`, drift plan |

The caveat that live recall is inflated by a leak was measured on model v3 (`docs/slo.md`, `docs/evaluation.md` section 5). This account serves v1, whose offline test set passed the leak audit (`docs/evidence/final-leak-audit.txt`). That audit does not measure live numbers, so SLO 4 stays a guardrail and the quality claim stays offline.

## Graceful degradation

PANIC only adds early warning. If it cannot be trusted, stop actions, keep scoring so the record continues, and tell operators warnings are advisory. The hardware's ECC, row repair and sparing then work as before PANIC (`docs/runbook.md`, graceful degradation). There is no actions-only switch yet (**Open**, `ACTIONS_ENABLED` requested from Joe). Today the fast stop is `infra/teardown.ps1`, which also stops scoring (`docs/runbook.md`, stop all actions fast).

## On call, drills and postmortems

During demo week the on-call is whoever last ran `infra/rebuild.ps1`, until they run `infra/teardown.ps1`; then the lane owner, then RJ (`docs/runbook.md`). **Postmortem rule:** always for P1; for the others when the alarm's runbook entry says so, for example three or more failed hours or a failure while an action was stuck. Notes go in `docs/incidents/`.

| Capability | Status | Proof |
|---|---|---|
| Three failure drills: drift, broken telemetry, telemetry falling apart | Open: none has run | `docs/testing-guide.md`, Level 4 |
| Drill script | Built, not yet applied: on branch `caden/drills`, not on `main` | `infra/12-drills.ps1` (that branch) |
| Load test at twice today's fleet | Open | `docs/lanes/mlops-reliability-plan.md`, prompt 10 |
| Incident notes folder | Open: does not exist yet (owner Caden) | `docs/runbook.md` names it |

## Open items

Apply the retraining triggers (RJ's account). Run the three drills and the load test and save the alarm emails in `docs/evidence/`. Build prediction-mix drift once RJ provides held-out scores. Authorize the GitHub connection so CodePipeline can run (`xops-plan.md`, section 1). Rollout wording (rows only, or rows and columns) is to be agreed with Joe and RJ.
