# Operating model: monitoring and reliability

Owner: Caden Annison (MLOps and reliability). Draft for the design document, Dec 8. Every claim names the file that proves it.

**Bottom line.** PANIC promises four things (scores within 15 minutes, clean telemetry, finished actions, kept precision) and watches them with eight tiered alarms. If PANIC cannot be trusted, the hardware's own ECC and sparing carry on as before. The alarms are in the repo but not yet deployed, and no drill has run, so none of this is proven live yet.

```mermaid
flowchart LR
  H[panic-hourly: simulate, validate, score, monitor] --> M[CloudWatch metrics]
  H --> Q[live_quality graded at H+2]
  M --> A{8 alarms, tiers P1 to P4}
  Q --> A
  A -- P1 --> PG[Page on-call and RJ, 15 min]
  A -- P2 --> EM[SNS email, 60 min]
  A -- P3 or P4 --> GH[Team chat and GitHub issue]
  PG --> RB[Roll back or stop actions]
  RB --> DG[Degraded mode: hardware ECC and sparing]
```

## SLOs and error budgets

| SLO | Target | Budget (30 days) | Freeze trigger |
|---|---|---|---|
| Freshness | 99% of hours scored within 15 minutes | 7.2 hours | 4 or more missed hours |
| Data quality | 99% of hours with at most 5% rows quarantined | 7.2 hours | 4 or more bad hours |
| Action reliability | 99.5% of action runs end without failure | 1 in 200 | Any unexplained failure in 7 days |
| Model quality | Precision at the floor (10% row and column, 20% bank), recall at least 50% | Floor, no budget | Any level under its floor |

Source: `docs/slo.md`. `python reliability/slo_report.py --days 7` reports all four (`reliability/slo_report.py`). Paused time is not counted as downtime.

## Alarms, tiers and escalation

| Tier | Alarms | Response |
|---|---|---|
| P1 | `panic-alert-storm` (over 10% of parts alerting; the rollback trigger) | Page on-call and RJ, 15 minutes |
| P2 | `panic-hourly-failed`, `panic-hourly-missed`, `panic-actions-failed`, `panic-live-recall` | SNS email, 60 minutes |
| P3 | `panic-data-quality`, `panic-drift` | Team chat and a GitHub issue |
| P4 | `panic-hourly-slow` | GitHub issue |

Source: `docs/runbook.md` (tiers) and `infra/monitoring/alarms/`. Each alarm has a six-section runbook entry: detection, triage, containment, escalation, resolution, post-incident. The team has no pager; the SNS email stands in for one (`docs/runbook.md`).

**Suppression.** Built: teardown mutes alarm actions during a pause and rebuild restores them. Process: drills are announced and not escalated. Designed, not deployed: a composite alarm silencing `panic-hourly-missed` while `panic-hourly-failed` fires (gap, owner Caden).

## Five monitoring layers

| Layer | Dashboard widgets (`infra/monitoring/dashboard.json`) |
|---|---|
| Infrastructure | Lambda errors, Endpoint latency |
| Pipeline | Hourly runs, Telemetry rows per hour |
| Model | Live recall, Live precision, Feature drift, Live vs shadow model |
| Application | Alerts per hour, Action workflows, Repeat alarms not re-actioned |
| Business | Failures flagged before they happened, Average warning time |

## Drift plan and live quality

Today the monitor Lambda computes PSI (10 quantile bins) on temperature, peak power and average power per level against the held-out data. `panic-drift` fires over 0.25 for three hours in a row (`lambdas/monitor/app.py`, `docs/adr/0001-psi-drift-in-the-monitor-lambda.md`). Gaps, all owned by Caden: drift on correctable-error counts and the prediction mix (`docs/runbook.md`, drift plan), the weekly Evidently report, and MLflow tracking. Hour H is graded at H+2 against ground truth, giving live precision, recall and warning lead time (`docs/contracts.md`, `monitoring/live_quality/`). Live v3 recall is inflated by a leak, so SLO 4 is a guardrail and the quality claim is offline (`docs/slo.md`).

## Graceful degradation

PANIC only adds early warning. If it cannot be trusted, stop actions, keep scoring so the record continues, and tell operators warnings are advisory. The hardware's ECC, row repair and sparing then work as before PANIC (`docs/runbook.md`, graceful degradation). Stopping actions today means disabling the schedule; the `ACTIONS_ENABLED` switch is requested from Joe (`docs/contracts.md`).

## On call, drills and postmortems

During demo week the on-call is whoever last ran `infra/rebuild.ps1`, until they run `infra/teardown.ps1`; then the lane owner, then RJ (`docs/runbook.md`). Three drills exist in `docs/testing-guide.md` (Level 4): drift, broken telemetry, telemetry falling apart. A drill script and `docs/evidence/` are not built yet (gap, owner Caden, with RJ). **Postmortem rule:** always for P1; for the others when the alarm's runbook entry says so, for example three or more failed hours or a failure while an action was stuck. Notes go in `docs/incidents/`, which does not exist yet (gap, owner Caden).

## Open items

Deploying the eight alarms and the pipeline's recall gate changes the live account, so RJ agrees first. Rollout wording (rows only, or rows and columns) is to be agreed with Joe and RJ.
