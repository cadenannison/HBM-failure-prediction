# PANIC cost: what it cost, what it costs to run, and what it is worth

**Bottom line.** Building PANIC has used about **$0.45** of AWS so far (usage before credits). Running the demo costs
about **$19 a month** at list prices, and 86% of that is CloudWatch custom metrics, which a small change cuts to about
$4. At fleet scale the at-scale design ([scaling.md](scaling.md)) costs about **$125 a month** for a Calchas-sized
fleet and about **$640 a month** for a next-generation cluster. One avoided HBM crash on a Llama-scale job is worth
about $65,000, so the system pays for itself many times over; the honest models still save **$1.2M to $2.0M per
Llama-scale run**.

Prices are AWS us-east-1 on-demand list prices checked in December 2026 (sources at the end). Free-tier allowances
are ignored, so these are upper bounds. Re-check in the AWS Pricing Calculator before quoting.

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
| | **December so far** | **0.14** |
| **To date** | | **about 0.45** |

Lambda, Step Functions, DynamoDB, API Gateway, SNS and EventBridge Scheduler did not register a cent; they are
inside their free tiers or under a tenth of a cent.

## 2. Running the demo: monthly run rate

375 snapshots an hour, one hourly workflow, 730 hours a month, measured durations from [scaling.md](scaling.md).

| Service | What drives it | Basis | USD a month |
|---|---|---|---|
| CloudWatch custom metrics | 63 metrics (9 data quality, 21 scoring, 33 monitoring) | (63 - 10 free) x $0.30 | **15.90** |
| CloudWatch alarms | 6 alarms watching 18 metrics | (18 - 10 free) x $0.10 | 0.80 |
| S3 | Requests, mostly listings and small files | Cost Explorer run rate, about $0.033 a day | 1.00 |
| SageMaker Feature Store | About 274,000 online writes and reads a month | $1.25 per million write units, $0.25 per million read units | 0.60 |
| AWS Glue | 730 runs, Python shell at 0.0625 DPU, billed 1 minute minimum | 730 x 1/60 h x 0.0625 x $0.44 | 0.33 |
| Step Functions | About 12,000 state transitions (hourly runs plus actions) | $0.025 per 1,000 | 0.29 |
| SageMaker serverless inference | 6 endpoints (3 live, 3 shadow), one call an hour each | $0.00004 per second at 2 GB | under 0.20 |
| Lambda | About 10,000 GB-seconds (tick, scorer, monitor) | $0.0000166667 per GB-second | 0.17 |
| SageMaker training and evaluation | About 4 pipeline runs, spot ml.m5.large and ml.t3.medium | about $0.02 a run | 0.08 |
| DynamoDB, SQS, API Gateway, SNS, Scheduler, logs | Tiny volumes | | under 0.10 |
| **Total** | | | **about 19.50** |

**The biggest line item is monitoring, not machine learning.** CloudWatch charges per custom metric per month,
whatever the traffic. The fix: keep the 15 metrics the alarms read (quarantined and received rows, true positives,
false negatives, drift, per level) and move the rest to the structured logs the Lambdas already write, charted with
CloudWatch Logs Insights widgets (charged per GB scanned, pennies here). That brings the demo to about **$4 a month**.
At fleet scale the metric count stays the same (it is per level, not per component), so it stops mattering.

**CI/CD (added Dec 13).** CodePipeline `panic-cicd` and CodeBuild `panic-ci` add about **$1.80 a month** at eight
model-code pushes a month (240 build minutes at $0.005, 248 action minutes at $0.002, one alarm; manual approval is
free), plus about $0.02 of training per run. The serverless MLflow App adds nothing. Every line item with its rate,
source and assumption, in the class's Lab 7 format: [cost-model.csv](cost-model.csv); what the numbers mean for the
case: [value-scorecard.md](value-scorecard.md).

**To the end of the course:** about 15 more days at the current rate is about $10, so the whole project stays near
**$10 to $11** of usage. Teardown after December 17 is in the runbook.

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
