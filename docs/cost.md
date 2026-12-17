# PANIC cost: what it cost, what it costs to run, and what it is worth

**Bottom line.** Building and running PANIC has used about **$1.00** of AWS so far (usage before credits). At list
prices the demo costs about **$20 a month**, and about two thirds of that is CloudWatch custom metrics, which a small
change cuts to about $10 in total. At fleet scale the design in [scaling.md](scaling.md) costs about **$125 a month**
for a Calchas-sized fleet and about **$640 a month** for a next-generation cluster, or up to about $710 and $4,380 as
conservative planning budgets (section 3). One avoided HBM crash on a Llama-scale job is worth about $65,000 if it
saves one hour, so our models would save a modeled **$1.2M to $2.0M per Llama-scale run**.

Prices are AWS us-east-1 on-demand list prices checked in December 2026 (sources at the end). Free tiers are ignored,
except CloudWatch's 10 free metrics and 10 free alarm metrics. Re-check in the AWS Pricing Calculator before quoting.

## 1. What we actually spent

From Cost Explorer, usage only (credits excluded), by service:

| Period | Service | USD |
|---|---|---|
| November 2026 | AWS Glue | 0.125 |
| | EC2 - Other (early setup) | 0.101 |
| | Amazon SageMaker (training runs, endpoints) | 0.066 |
| | Amazon VPC | 0.009 |
| | Amazon S3 | 0.002 |
| | **November total** | **0.30** |
| December 1 to 2 (Cost Explorer lags about a day) | Amazon SageMaker | 0.066 |
| | AWS Cost Explorer (our own queries, $0.01 each) | 0.040 |
| | Amazon S3 | 0.033 |
| | AWS Glue | 0.004 |
| | **First account subtotal** | **0.45** |
| December 13 to 16, host account (AWS Budgets) | All services | 0.55 |
| **To date** | | **about 1.00** |

In the first account, Lambda, Step Functions, DynamoDB, API Gateway, SNS and EventBridge Scheduler did not register a
cent; they are inside their free tiers or under a tenth of a cent. The host account's figure is the AWS Budgets reading
in [20-aws-budget.png](../screenshots/20-aws-budget.png), which also forecasts $0.84 for all of December. Billing data
lags by up to a day, and first-account usage after December 2 is not included.

## 2. Running the demo: monthly run rate

375 snapshots an hour, one hourly workflow, 730 hours a month, measured durations from [scaling.md](scaling.md). This
is the stack as deployed on December 16, with no shadow model running. Every line item with its rate, source and
assumption, in the class's Lab 7 format: [cost-model.csv](cost-model.csv); what the numbers mean for the case:
[value-scorecard.md](value-scorecard.md).

| Service | What drives it | Basis | USD a month |
|---|---|---|---|
| CloudWatch custom metrics | 55 metrics (9 data quality, 15 scoring, 24 monitoring, 6 Evidently, 1 CI) | (55 - 10 free) x $0.30 | **13.50** |
| CloudWatch alarms | 9 alarms reading 26 metrics | (26 - 10 free) x $0.10 | 1.60 |
| CodeBuild | 8 model-code pushes, 240 build minutes | 240 x $0.005 | 1.20 |
| S3 | Requests, mostly listings and small files | Cost Explorer run rate, about $0.033 a day | 1.01 |
| SageMaker Feature Store | About 274,000 online writes and reads a month | $1.25 per million write units, $0.25 per million read units | 0.60 |
| CodePipeline | 8 runs, 248 action minutes | 248 x $0.002; manual approval is free | 0.50 |
| AWS Glue | 730 runs, Python shell at 0.0625 DPU, billed 1 minute minimum | 730 x 1/60 h x 0.0625 x $0.44 | 0.33 |
| Step Functions | About 12,000 state transitions (hourly runs plus actions) | $0.025 per 1,000 | 0.30 |
| SageMaker serverless inference | 4 endpoints (3 live, 1 demo), one call an hour on each live one | $0.00004 per second at 2 GB | under 0.20 |
| Lambda | About 10,000 GB-seconds (tick, scorer, monitor) | $0.0000166667 per GB-second | 0.17 |
| SageMaker training and evaluation | 8 pipeline runs, spot ml.m5.large and ml.t3.medium | about $0.02 a run | 0.16 |
| Evidently drift report | 30 short processing runs on ml.t3.medium | 1.5 hours x $0.05 | 0.08 |
| DynamoDB, SQS, API Gateway, SNS, Scheduler, logs | Tiny volumes | | under 0.10 |
| **Total** | | | **about 20** |

**A shadow rollout adds about $4.50 a month** while it runs: 15 more custom metrics, plus three idle serverless
endpoints that cost pennies. The serverless MLflow App adds nothing.

**The biggest line item is monitoring, not machine learning.** CloudWatch charges per custom metric per month,
whatever the traffic. The fix: keep the 21 metrics the alarms read (quarantined and received rows, parts scored,
alerts, true positives, false negatives, drift, per level) and move the rest to the structured logs the Lambdas
already write, charted with CloudWatch Logs Insights widgets (charged per GB scanned, pennies here). That brings the
demo to about **$10 a month**. At fleet scale the metric count stays the same (it is per level, not per component), so
it stops mattering.

## 3. At fleet scale: monthly cost of the design in scaling.md

| Component | 240,000 snapshots/h (Calchas-sized fleet) | | 2.4 million snapshots/h (next-generation cluster) | |
|---|---|---|---|---|
| | Basis | USD | Basis | USD |
| Kinesis Data Streams | 2 shards, 175M records | 24 | 3 shards, 1.75B records | 58 |
| Firehose to Parquet | about 25 GB | 1 | about 250 GB | 12 |
| Glue Spark data contract | 2 DPU x 3 min an hour | 32 | 10 DPU x 3 min an hour | 161 |
| Feature Store online store | Latest record for about 10% of components (risky or queried) | 22 | Same rule | 219 |
| Scoring Lambdas and Distributed Map | about 90,000 GB-seconds, 30,000 transitions | 2 | 10x | 22 |
| Serverless inference, 3 levels | under 1 minute of compute an hour, plus data processing | 2 | about 8 minutes an hour | 22 |
| Automatic actions (Express workflows) | about 200 an hour | under 1 | about 2,000 an hour | 3 |
| Human approvals (Standard, grouped per server) | about 30 groups an hour | 3 | about 300 an hour | 33 |
| DynamoDB audit and dedup | about 1.5M writes | 1 | about 15M writes | 10 |
| SQS alert queue | under 1M messages | 0 | about 10M | 4 |
| Monitoring (trimmed metrics, alarms, Athena) | | 2 | | 4 |
| S3 storage and requests | | 5 | | 40 |
| Operator app on App Runner with Cognito | | 30 | | 50 |
| **Total per month** | | **about 125** | | **about 640** |

**Planning budgets.** The totals above are the expected cost of the design. A conservative budget for the same design,
the one on the "Scaling price: by component" slide, is higher for three reasons:

| What the budget adds | 240,000 snapshots/h | 2.4 million snapshots/h |
|---|---|---|
| Expected cost (table above) | 125 | 640 |
| Write every snapshot to the online store, not about 10% of components | +197 | +1,971 |
| Wider allowances for ingest, logs, security, backups, portal and CI | +224 | +758 |
| 30% contingency | +164 | +1,011 |
| **Planning budget per month** | **about 710** | **about 4,380** |

The design choice the prices changed: we expected always-on endpoints at scale, but three ml.c5.xlarge instances
cost about **$450 a month** ($0.204 an hour each) to sit mostly idle between hourly batches, against about **$2 to
$22 a month** serverless. Always-on endpoints only make sense if scoring moves to per-event streaming.

The two largest items at the bigger scale are the Glue job and the online store. Both have levers: the Glue job
can run on Flex capacity for non-urgent hours, and the online store only needs the components someone will look up.

## 4. What it is worth: the economic case, honestly

The proposal estimated **$2.91M saved per Llama-scale run**, using the paper's recall and precision (74.6% and 58%).
Those numbers come from a thinned test set (see [evaluation.md](evaluation.md)), so here is the same formula with
our honest v4 numbers.

**Inputs** (unchanged from the proposal):
- Meta's Llama 3 405B run: 16,384 H100s, 72 HBM-caused crashes in 54 days.
- $4 per GPU-hour.
- 1 hour of cluster time lost per crash, so one crash costs 16,384 x 1 x $4 = **$65,536**.
- Acting on a warning costs at most 6 minutes of cluster time (an on-demand checkpoint and drain), **$6,554**.

Net savings = crashes x recall x (crash cost - action cost) - crashes x recall x (1 - precision) / precision x action
cost.

| Scenario | Recall | Precision | Action cost | Net savings per run |
|---|---|---|---|---|
| Proposal, paper's numbers | 74.6% | 58% | 6 min on every alert | $2.91M |
| **Honest v4, worst-case action cost** | 50% | 20% | 6 min on every alert | **$1.18M** |
| **Honest v4, tiered action cost** | 50% | 20% | Rows and columns retire online at no cluster cost; only banks (about a third of alerts) drain | **$1.97M** |
| Pessimistic | 35% | 15% | 6 min on every alert | $0.55M |

v4's recall and precision come from the episode-safe evaluation at the real failure ratio (row 59% / 20%, column
61% / 24%, bank 35% / 26%), rounded down to 50% and 20%.

**Breakeven.** With the worst-case action cost, savings reach zero when (1 - P) / P = (crash cost - action cost) /
action cost = 9, that is at **precision 10%**. That is why the rows-and-columns promise is "at least 1 action in 10
is real": it is the point where acting stops paying. Banks get a stricter promise (1 in 5) because a person spends
time on each one.

**Against the running cost:** at $125 to $640 a month, the system costs less per year than one avoided crash
($65,536). The savings above are per training run of 54 days.

**What would change these numbers:** the GPU-hour price ($2 to $7 moves savings roughly in proportion); how much
work a crash really loses (checkpoint interval); whether HBM3 on H100s behaves like the HBM2 in the Calchas data
(the models need retraining on the target fleet's own logs before they are trusted); and the warning lead time.
Actions only help if they happen before the failure, and our scoring is hourly.

## Price sources

- SageMaker (serverless inference, real-time instances, processing, Feature Store): https://aws.amazon.com/sagemaker-ai/pricing/
- AWS Glue: https://aws.amazon.com/glue/pricing/
- AWS Lambda: https://aws.amazon.com/lambda/pricing/
- AWS Step Functions: https://aws.amazon.com/step-functions/pricing/
- Amazon CloudWatch: https://aws.amazon.com/cloudwatch/pricing/
- Amazon DynamoDB: https://aws.amazon.com/dynamodb/pricing/
- Amazon Kinesis Data Streams and Firehose: https://aws.amazon.com/kinesis/data-streams/pricing/ and https://aws.amazon.com/firehose/pricing/
- Amazon S3: https://aws.amazon.com/s3/pricing/
- AWS App Runner: https://aws.amazon.com/apprunner/pricing/
- AWS CodeBuild: https://aws.amazon.com/codebuild/pricing/
- AWS CodePipeline: https://aws.amazon.com/codepipeline/pricing/
- SageMaker serverless MLflow (no additional cost): https://aws.amazon.com/blogs/aws/accelerate-ai-development-using-amazon-sagemaker-ai-with-serverless-mlflow/
- AWS Pricing Calculator: https://calculator.aws/
