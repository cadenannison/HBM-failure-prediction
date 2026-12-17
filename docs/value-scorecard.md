# PANIC value scorecard

**Bottom line.** At demo scale PANIC costs about **$20 a month** on AWS ($0.07 per 1,000 scored snapshots) and about
**$180** with the two staff hours a month that approvals take. One avoided HBM crash on a Llama-scale job is worth
about **$65,500**, so it pays for itself if it stops one crash a year. What is proven is the model layer (offline,
episode-safe); everything above it is designed and instrumented but not yet measured on a real fleet. The class's
Lab 7 format: a metric pyramid, unit economics from the line-item model in [cost-model.csv](cost-model.csv), an
executive scorecard, and the method behind the value claim.

## 1. Metric pyramid

Each layer feeds the one above. A number that moves at the bottom only matters if it moves the layer above it.

| Layer | Metric and calculation | Target | Today | Owner / cadence | Decision it drives |
|---|---|---|---|---|---|
| Outcome | Cluster-hours not lost = crashes averted x 1 hour x GPUs | Net savings above zero per training run | $1.2M to $2.0M per 54-day Llama-scale run, modeled ([cost.md](cost.md) section 4) | RJ / per run | Fund the fleet rollout or stop |
| Outcome | Net savings = averted crash cost minus the cost of acting on false alerts | Precision above breakeven (10%) | 20% to 26% offline | RJ / per model version | Below breakeven, actions cost more than they save |
| Experience | Alerts acted on within the hour / alerts raised | 95% | Measured by the audit log (`panic-audit`), not yet on a fleet | Joe / weekly | Below target: simplify the approval flow |
| Experience | Bank approvals expired unanswered / approvals requested | Under 10% | Audit log; demo only | Caden / weekly | Above: re-tier banks to automatic or page on-call |
| Output | Precision per level (real alerts / alerts) | Row and column 10%, bank 20% (floors) | Row 20%, column 24%, bank 26% offline | Caden / every model version and weekly live | Under the floor: no promotion, roll back ([slo.md](slo.md) SLO 4) |
| Output | Recall per level (failures warned / failures) | 30% gate, 50% live guardrail | Row 59%, column 61%, bank 35% offline | Caden / same | Under the gate: not registered |
| Model | Lift = average precision / failure rate on held-out episodes | 10 or more | Row, column and bank pass; server about 5 (blocked) | RJ / every CI run | Pipeline condition step and the CI gate |
| Model | Average precision against the approved champion | No worse than champion minus 0.02 | Gate in CI (tests/gates) | RJ / every CI run | CI fails and rejects the version |
| System | Hours scored on time (by minute 20) | 99% over 30 days | `slo_report.py` | Caden / daily | Budget spent: freeze promotions and drills |
| System | Rows quarantined by the data contract | At most 5% in 99% of hours | `panic-data-quality` alarm | Tom / hourly | Above: fix ingestion before trusting scores |
| System | CI builds that pass every gate | Trend, no target | `PANIC/CI BuildSucceeded` | RJ / per push | A run of failures: look at data or code drift |

**Links between layers that are assumed, not shown.** Offline precision and recall are measured on Calchas (HBM2,
one cluster, 2019 to 2020); live precision on a modern H100 fleet is not. The jump from "alert raised" to "crash
averted" assumes a checkpoint-and-drain inside the warning hour actually saves the job; no experiment here tests it.
The experiment that would: shadow-score a production fleet for one training run, act on nothing, and count how many
crashes had a warning in the hour before (recall), how many warnings were real (precision), and how much work each
crash lost (the 1-hour assumption).

## 2. Unit economics

From [cost-model.csv](cost-model.csv) (AWS list prices, us-east-1, December 2026; free tiers ignored except
CloudWatch's 10 metrics and 10 alarm metrics).

| Unit | Value | How |
|---|---|---|
| AWS cost per month, demo (375 snapshots an hour) | $19.74 | Sum of the platform lines, no shadow model running |
| AWS cost per 1,000 scored snapshots | $0.072 | $19.74 / 273,750 snapshots a month |
| Total cost of ownership per month | $179.74 | Platform plus 2 staff hours at $80 |
| CI/CD share of AWS cost | 10% | CodeBuild, CodePipeline, CI alarm, artifacts, the training runs CI starts |
| Biggest single line | CloudWatch custom metrics, $13.50 | 45 billable metrics; trimming to the alarm metrics brings AWS to about $10 |
| Cost per training run (all four levels) | about $0.02 training + $0.15 CodeBuild + $0.06 CodePipeline | Spot ml.m5.large; 30 build minutes; 31 action minutes |
| At fleet scale (240,000 snapshots an hour) | about $125 a month, $0.0007 per 1,000 snapshots | [scaling.md](scaling.md), [cost.md](cost.md) section 3 |
| Value of one avoided crash | $65,536 | 16,384 GPUs x 1 hour x $4 |
| Breakeven | One avoided crash every 30 years at demo TCO; precision 10% per alert | $65,536 / $180 a month; (1 - P) / P = 9 |

The economics are dominated by people at demo scale and by Glue and the online store at fleet scale; the models
themselves are the cheapest part (serverless endpoints idle between hourly batches).

## 3. Executive scorecard

| | Status | Evidence |
|---|---|---|
| Does it predict failures? | **Yes, for rows, columns and banks.** Lift 10 or more on held-out failure episodes; server blocked | [evaluation.md](evaluation.md) |
| Is it honest about how well? | **Yes.** Real failure ratio, episode-safe split; the paper's numbers reproduced and explained | [evaluation.md](evaluation.md) sections 1 and 2 |
| Can a bad model reach production? | **No.** Pipeline gate, CI pytest gates, automatic rejection on a red build, then a person approves | `buildspec.yml`, `tests/gates`, [slo.md](slo.md) promotion gate |
| Is it reliable? | Four SLOs with error budgets, nine alarms, tiered runbook | [slo.md](slo.md), [runbook.md](runbook.md) |
| What does it cost? | About $20 a month AWS; about $125 a month at fleet scale | [cost-model.csv](cost-model.csv), [cost.md](cost.md) |
| Is it worth it? | Modeled $1.2M to $2.0M saved per Llama-scale run; not yet measured live | [cost.md](cost.md) section 4 |
| Biggest risk | Transfer: trained on HBM2 telemetry from one cluster; must be retrained on the target fleet before acting | [evaluation.md](evaluation.md) |

## 4. Value methodology

The value claim is a model, not a measurement. Inputs and their sources: crash rate and fleet size from Meta's Llama 3
report (72 HBM-caused interruptions in 54 days on 16,384 GPUs); $4 per GPU-hour; one hour lost per crash; six
minutes of cluster time to act on an alert. Recall and precision are the offline v4 numbers rounded down. Each input
moves the result roughly in proportion except precision, which sets the breakeven. Sensitivity and the pessimistic
case are in [cost.md](cost.md) section 4.

## 5. What we would measure next

1. Live precision and recall on a production fleet in shadow mode for one training run (closes the biggest gap
   above).
2. Time from alert to action, from the audit log, against the one-hour warning window.
3. Work lost per crash from real checkpoint intervals, replacing the one-hour assumption.
