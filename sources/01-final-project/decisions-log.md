# Decisions log

What we decided and why, in order.

| When | Decision | Why |
|---|---|---|
| Late Oct | Explored ideas: wafer yield, tool maintenance, hardware validation | Wanted a topic in semiconductors / hardware |
| Oct 30 | Chose HBM failure prediction ("HBM Early Warning") | Verified the data exists and is solid first: Calchas is public, real, labeled and has published benchmarks |
| Oct 30 | Rejected wafer-map (WM-811K) and tool-maintenance (PHM 2018) data | Wafer maps are about wafer defects, not memory errors; tool data didn't fit a data-center system |
| Nov 5 | Team sign-up done (Canvas group "PANIC! at the Data Center") | |
| Nov 6 | Proposal written | |
| Nov 12 | Topic submitted | |
| Nov 20 | A working AWS system is required, not just a design doc | Final Project slides (slide 4) ask for an end-to-end system, demo app and video |
| Nov 20 | Considered SmartMem (Kaggle, DDR4) as a second dataset, then **dropped it** | It's DDR4 not HBM, would need a second pipeline, and doesn't answer the HBM question |
| Nov 20 | **Calchas only**, plus a synthetic fleet simulator for scale | Dr. T asked for more data; simulator gives scale without mixing memory types |
| Nov 20 | Added Kinesis Data Streams for live ingest | Real fleets stream errors; shows production scale |
| Nov 20 | Staged rollout: shadow → advisory → canary → scheduler | Answers "how would this roll out live?" |
| Nov 20 | Renamed to **PANIC** (Predictive Anomaly Notification for Interposer Components) | Team name tie-in |
| Nov 20 | Roles: RJ lead and ML, Tom data and platform, Caden MLOps and reliability, Joe app and business | Charter |
| Nov 20 | New AWS services beyond the labs: Kinesis, SageMaker Pipelines, API Gateway, Step Functions | "Extends in-class learning" grading element |
| 2026-12-08 | Agent lane rules set to light mode: cross-lane edits allowed if claimed and disclosed; contracts and tooling still need a person's yes; no branch protection yet (Caden). | Build fast this week; claims still stop two agents editing the same file |
| Nov 21 | Plan for teammates to assume scoped cross-account roles in the shared hosting account using their own IAM users with MFA | Reuse existing sign-ins and MFA; avoid duplicate teammate users in the hosting account. Hosting account pays project charges; reimbursement remains open. Details: [IAM access plan](docs/iam-access-plan.md). |
| Nov 21 | Define the three permission baselines in a separate Terraform IAM stack | Review explicit grants before deployment; platform retains IAM/shared infrastructure, while teammates manage their project components. See [Terraform permissions matrix](../../infra/iam/README.md). No apply performed. |
| Nov 21 | Allow RJ's human role to upload/replace project S3 raw data and features | Supports ML data preparation and corrections. Caden/Joe do not gain those writes; object deletion stays excluded. Terraform updated; no apply performed. |
| Nov 21 | Delegate each teammate's assigned execution-role inline permissions to that teammate | Owners can maintain runtime permissions themselves within a platform-controlled boundary. Human roles, execution-role trust/boundaries/creation, and cross-owner changes remain with platform. New direct human access or a wider boundary still needs a platform Terraform change. No apply performed. |
| Nov 21 | Broaden development access within each owner's planned service families | Implement Studio assignment templates, RJ/Caden cloud job variants and MLflow, Caden/Joe ECR ownership, and central runtime boundaries in Terraform. Naming patterns cover future matching resources. IAM administration, billing, networking, API IDs, and execution-role ownership remain controlled. No apply performed. |
| Nov 23 | Replace cross-account onboarding with individual IAM users in the hosting account | Teammates do not have existing IAM identities. Terraform now creates `panic-rj`, `panic-caden`, and `panic-joe`, scoped credential self-service, and MFA-protected access to the same project roles. Administrator sets temporary console passwords privately; teammates enroll MFA. Development scopes and execution-role ownership are retained. No apply performed. |
| 2026-12-09 | PANIC as Terraform: modules with S3 remote state, adopting the hand-built stack; MLflow App tracking for every training run; daily Evidently drift report; AWS Budget; GitHub `Train` workflow over OIDC (RJ). | Lab 1 Part B and Labs 3 to 6 asked for these; the hand-built system skipped them |
| 2026-12-10 | PANIC hosted in RJ's account `701145280839`, built from empty by Terraform; data bucket `panic-dev-data-701145280839` (contract layout unchanged); adoption kept behind `adopt_existing_stack` (RJ). ADR: [host account](../../docs/adr/2026-12-10-rj-host-account-terraform.md). | RJ hosts the project; one apply from an empty account proves the code is the system |
| 2026-12-10 | Joe's `POST /predict` demo route and `panic-bank-demo` endpoint folded into the main Terraform stack (module `predict`, `demo_endpoint` switch); `infra/prediction` removed; serverless max concurrency 2 (RJ). | It named the old account's API and v4 config; one stack builds it in the host account, with the live version and threshold |
| 2026-12-10 | Host-account team users made by hand: `PANIC-RJ`, `PANIC-CADEN`, `PANIC-JOE`, `PANIC-TOM`, all administrators with MFA; Tom's `infra/iam` stack not applied there (RJ). | They already existed; IAM names ignore case, so the stack's lowercase users would collide |
| 2026-12-10 | `monitoring/drift/drift.csv` gains a correctable-error count row per level; columns and metrics unchanged (Caden). | The proposal promises drift on the correctable-error count |
| 2026-12-13 | Class patterns added without changing what works: CodePipeline `panic-cicd` + CodeBuild (`pipeline.yaml`, `buildspec.yml`) with pytest model gates in `tests/gates` and auto-reject on a red build; `scripts/verify.py` evidence; LocalStack check of storage and IAM; Lab 5 security assessment and Lab 7 cost model and value scorecard (RJ). The build starts the Terraform-managed `panic-training`; it never changes its definition. | RJ: the final project should follow the class's material; the gates make "a bad model cannot reach production" a test, not a promise |
| 2026-12-13 | MLflow App: 30-second `time_sleep` after IAM before the ML module; MLflow role gets AWS's documented S3 access (Get, List, Put) on its artifact store only; the failed `panic-mlflow` is recreated with `-replace` (RJ). | Dec 12's first apply used the brand-new role within 5 seconds; SageMaker could not assume it yet (CloudTrail) and the app ended CreateFailed, which also blocked `panic-training` |
| 2026-12-14 | `tests/test_host_account.py` checks the serving rule in `terraform.tfvars` (whatever serves, unpaused or the demo endpoint, has the live version's real thresholds) instead of pinning `paused = true` and `demo_endpoint = false` (RJ). | The pinned Dec 10 state failed CI on main once v1 was approved and the demo endpoint turned on, and would fail again on every `rebuild.ps1`; the safety rule it stood for is unchanged |

## Model choices

- One classifier per level (row, column, bank, server). XGBoost planned; baseline was a random forest.
- Train on earlier months, test on later months (time-based split), because the processed tables have no timestamps.
- Threshold per level set by the cost of its action, not by F1 alone.
- Benchmark: Calchas paper F1 of row 0.78, column 0.79, bank 0.70, server 0.42.
- Quick baseline (random forest, random 70/30 split, untuned): row-level F1 about 0.69. Script: `../03-dataset/baseline.py`.
