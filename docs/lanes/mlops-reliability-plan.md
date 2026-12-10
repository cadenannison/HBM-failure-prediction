# Caden's MLOps and reliability lane: plan for agents

Put this file at `docs/lanes/mlops-reliability-plan.md`. It is the single reference for every agent working in Caden's lane on PANIC. Read it before starting, then do only the prompt you were given.

## How to use this file (agents)

- "You" in the guide below means Caden, the lane owner. You are working for him.
- Your task is the one prompt Caden pasted into your session. The prompts are copied in the appendix so you can see where your task fits; do not start any other prompt.
- The reliability foundation patch is applied on Caden's working branch before any prompt runs. If `reliability/approve.py`, `docs/slo.md` or `docs/runbook.md` is missing, stop and say so.
- Follow `AGENTS.md`: stay in Caden's paths, never commit or push, never touch live AWS, contracts in `docs/contracts.md` are fixed, no secrets, run only `ruff` and `pytest` (the two checks in `AGENTS.md`), no regressions, QA scenarios or playtests.
- Prompts 3 to 7 change code RJ wrote (pipeline, CI, monitoring). Keep the change small and say in your hand-test list what RJ should review.
- Every claim you write in a doc names the file that proves it. Anything not built is a gap with an owner, never described as done.
- End with a hand-test list for Caden: exact commands, what output to expect, and which numbers to check against the live console.

## Decisions already made

- Caden approves model versions in the SageMaker Model Registry (decided Dec 8). Nothing is approved by a machine.
- Promotion gate: lift at least 10 and recall at least 0.30 in the pipeline; `reliability/approve.py` also checks the precision floor, average precision within 0.02 of the champion, and lineage.
- Shadow gate before promotion: 24 graded hours, 5 failures, recall 30% (`reliability/promote.py`).
- Rollback trigger: the P1 `panic-alert-storm` alarm. `promote.py plan` writes the rollback commands.
- Training uses the real Calchas tables, not the simulated Feature Store data; prompt 5 records this as an ADR instead of switching the source.

## Open questions (do not decide these; write around them)

- Who writes the deployment strategy section: Joe (team-and-roles) or Caden (build recipe). Prompt 1 ends with a paste-ready handoff for Joe either way.
- Rollout wording: automatic actions for rows only (recipe) or rows and columns (proposal and live workflow). Use "to be agreed with Joe and RJ" until settled.
- Deploying the new alarms and upserting the pipeline with the recall gate both change the live AWS account; RJ agrees first. Agents never do either.

---

## Guide: Bottom line

The system is built and running on AWS. Your lane is about half built. The Gantt chart gives you five pieces of work: the API contract with Joe, SageMaker Pipelines with GitHub Actions, the serverless endpoint, CloudWatch with Evidently drift and the runbook, and the slide deck. The first three are done. The fourth was due Dec 8 and is half done, and the deck runs Dec 10 to 15. Every requirement, the source that names it, and how to finish it are in the table under "Your lane".

- **Built before you started (Dec 1 to 3):** the SageMaker pipeline with its lift gate, manual registry approval, CI, serverless endpoints, PSI drift in the monitor Lambda, the dashboard and six alarms.
- **In the patch now (third pass, 134 tests passing):** SLOs with error budgets and freeze triggers, a runbook in Lab 6's six-section form for all eight alarms, P1 to P4 alert tiers with escalation and suppression rules, a P1 alert-storm alarm that is the rollback trigger, lineage on every registered model, a recall floor of 0.30 in the pipeline gate beside the lift gate, and an approval check that blocks a regression against the champion.
- **Still missing:** Evidently and MLflow, a Prep step in the pipeline, drift on correctable-error counts and the prediction mix, retraining triggers, drill evidence, your two doc sections, PRR sections 7 to 10, the deck and a load test. Each has an agent prompt, numbered in priority order (10 in all).

First thing to do: start agent prompts 1 and 2 today. Your XOps plan and operating model sections are due to Tom on Thursday, Dec 10, which is also code complete, and the drills need a few live hours each. Five places in the sources disagree about your lane; they are listed under "Where the sources disagree" with who to ask.

## Guide: The project and what the course requires

PANIC (Predictive Anomaly Notification for Interposer Components) predicts uncorrectable HBM memory errors from the correctable errors that come before them, using the public Calchas dataset (20,391 events, row, column, bank and server tables). It runs on AWS: every hour it simulates fleet telemetry, checks it against a data contract, scores it with one model per level, and takes the cheapest safe action (retire a row automatically, a person approves a bank).

The Final Project is 30% of the CS 401R grade: sign-up 5 + topics 5 + design document and presentation 90 points.

| Item | Date | What it needs |
|---|---|---|
| Code complete | Thu Dec 10 (suggested) | Optional class dry run |
| Presentation | Wed Dec 16, 3 to 6 PM, 1230 TRNB | 15 min + 5 min Q&A, live demo |
| Final submission | Thu Dec 17, 11:59 PM | In the group GitHub: architecture and scaling projection, price estimates, documented code, demo script, presentation, 3 to 5 min video, half-page abstract, design document |

The design document covers eight layers: platform architecture, data and feature pipeline, model development, **XOps plan**, deployment strategy, **operating model (monitoring and reliability)**, economic justification, governance. The two in bold are yours.

Minimum requirements (Final Project slide 4): end to end from ingest to monitoring; pipeline services for prep, train, evaluate, deploy; Model Registry, Feature Store, model monitoring, API Gateway; a documented scaling plan; one service beyond the labs; a demo app with demo script.

Rubric (syllabus): innovation and technical depth 40%, integration across layers 30%, business and executive communication 20%, presentation 10%. The slides add five unweighted elements: meets minimum, extends class, documentation, complexity, coolness.

The Production Readiness Review template (`sources/01-course-material/prr-template.md`) is the course's bar for "production grade": sections 7 to 10 (serving, observability, rollout and rollback, operations) are reliability evidence. Dr. T's one challenge to the team was to make this "a true production-grade monitoring system".

The earlier example projects on slide 3 are one-line titles only (ASL dataset, parking enforcement, SoundScribe, RAG over docs). The real worked examples you were given are the Lab 4 to 6 handouts and starter kits (CI/CD, deployment, drift monitoring) and the PRR guide's four scenarios, which say models fail a PRR on operations: skew, rollback, alerting and ownership.

The course's own design recipe (`sources/05-diagrams/html-sources/recipe.html`) and the proposal set the bar for your lane: promotion on a recall floor with no regression against the champion, retraining on a schedule and on drift, drift monitors on correctable-error rate, temperature and the prediction mix, precision and recall from late labels, and a runbook with the hardware's ECC as the fallback. Labs 4 to 6 add the grading detail: champion-challenger numbers, lineage, MLflow, a maturity assessment and DORA metrics (Lab 4); a rollback trigger as code with a numeric threshold (Lab 5); five monitoring layers, at least six tiered alerts with a suppression rule, four SLOs with error budgets and freeze triggers, and six-section runbooks (Lab 6).

## Guide: How far along the build is

Everything below ran live in account 278634873542 (us-east-1), built in ten commits on Dec 1 to 3. Since Dec 10 it is hosted in RJ's account 701145280839, built by Terraform (`infra/terraform`). `main` (962fc99) passes 97 tests; with the patch, 134.

| Part | State | Where |
|---|---|---|
| Fleet simulator, data contract, Feature Store | Live hourly | `sim/`, `glue/`, `infra/featurestore/` |
| Training, recipe v4 (episode-safe split) | Built; honest numbers are below the paper's | `ml/train.py`, `docs/evaluation.md` |
| Hourly scoring with shadow model, actions, approvals, audit | Live | `lambdas/`, `statemachine/` |
| Operator API and Streamlit control room | Built | `lambdas/api/`, `app/dashboard.py` |
| Scaling, cost, testing docs | Written | `docs/` |
| Kinesis ingest, Terraform | Not built (Terraform only for IAM, unmerged on `iam-setup`) | `docs/scaling.md` |
| MLflow, model cards, PRR, design doc, abstract, demo script, deck, video | Not started |  |

Two things to know before you present it: v3's live numbers are inflated by a leak, and server failures can't be predicted, so the gate blocks that model. The honest v4 result is about 60% of row and column failures caught with 1 in 5 alerts real.

## Guide: Your lane: every requirement and how to finish it

Sources checked for this table: the Gantt chart (`sources/05-diagrams/hbm-early-warning-gantt.png`, purple rows), the architecture picture's T3 tags (`charter-media/media/image1.png`), both recipe pictures (purple steps 13 to 17 and layers 5 to 7), `team-and-roles.md`, `docs/team-plan.md`, `docs/build-plan.md` steps 8, 9, 12, 15 and 17, the proposal's XOps and operating model rows, `professor-feedback.md`, `panic-story.md`, the tools cheat sheet, Labs 4 to 6 and the PRR template. "Prompt" is the number in `agent-prompts.md`.

| Requirement | Named in | Due (Gantt) | Status and where | Done looks like | How to finish | Prompt |
|---|---|---|---|---|---|---|
| API contract with Joe | Gantt, team-and-roles handoff, team plan | Nov 22 | Built in code; written down in `docs/contracts.md` (patch) | Both lanes agree on the JSON the endpoint takes and returns | Ask Joe to review the scorer and API sections of `docs/contracts.md` in your pull request | none |
| SageMaker Pipeline: prep, train, evaluate, register | Gantt, architecture (T3 with T1), team-and-roles, build plan 8, recipe 14 | Dec 1 | Partly: train, evaluate, gate and register in `ml/make_pipeline.py` and `infra/04-training-pipeline.ps1`; no Prep step | One run registers four models and a deliberately bad model is blocked by the recall floor (build plan 8) | Apply the patch, run prompt 5, then with RJ upsert the definition and start one run; screenshot the server model stopping at its Check step | 5 |
| Recall floor and no regression against the champion | Recipe 14, recipe layer 5, proposal XOps row, team plan week 2 | Dec 1 | In the patch: the pipeline gate is now lift at least 10 and recall at least 0.30; `reliability/approve.py` also checks the precision floor, average precision within 0.02 of the champion, and lineage | Every new version prints PASS before you approve it | `python reliability/approve.py check --level row --version 4` for each level | none |
| Model Registry with human approval | Architecture (T3 with T1), team-and-roles, recipe 13, recipe layer 5 | Dec 1 | Built; you approve (decided Dec 8) | Every Approved version's description names you and the check it passed | Approve only with the command `approve.py` prints; add the Dec 8 decision to `decisions-log.md` | none |
| GitHub Actions CI, tests for data and models | Gantt, architecture, team-and-roles, recipe 14, recipe layer 5, Lab 4 | Dec 1 | Built: `.github/workflows/ci.yml` runs data contract, model quality and infra tests; the patch adds a secret scan and Bandit | A pull request shows secrets, lint, test and build phases, with the pipeline definition as an artifact | Run prompt 7, then open the pull request | 7 |
| Pipeline runs tracked in MLflow | Architecture, Lab 4 (at least 3 runs) | Dec 1 | Missing | One MLflow run per registered version with its metrics and commit | Run prompt 3, then screenshot the MLflow UI for the deck | 3 |
| Serverless SageMaker endpoint, 4 models | Gantt, architecture, team-and-roles, build plan 9 | Dec 3 | Built: `infra/05-deploy-endpoints.ps1`, endpoints `panic-<level>` | A request returns risk scores (build plan 9) | Met. Capture the endpoint latency widget for the deck | none |
| Endpoint name and IAM permission to Joe | Team-and-roles handoff | Dec 3 | Done: `infra/iam/lambda-score-policy.json` | Joe's scorer calls the endpoints | Met | none |
| Hourly batch scoring | Recipe 15, recipe layer 6 | Built by Tom and Joe | Live: `panic-hourly` | Described in your XOps plan | Prompt 1 covers it | 1 |
| Rollout plan with exit criteria | Recipe 16, recipe layer 6, proposal, PRR section 9 | Dec 8 | Partly: v4 in shadow (`infra/11-v4-shadow-rollout.ps1`), shadow gate in `reliability/promote.py`; no canary stage | Each stage has a numeric exit rule written down | Prompt 1 writes the stages; Fri Dec 11 promote v4 if `promote.py check` passes | 1 |
| One-step rollback | Recipe layer 6, proposal, Lab 5, PRR section 9 | Dec 8 | In the patch: `promote.py plan` writes the rollback commands; `panic-alert-storm` is the trigger; never run | A saved rollback plan and one practised rollback | Prompt 2's rollback-plan drill, then practise on Fri Dec 11 | 2 |
| CloudWatch dashboard and alarms | Gantt, architecture, team-and-roles, build plan 12, Lab 6 | Dec 8 | Built (6 alarms); the patch makes 8, tiered P1 to P4 | At least 6 tiered alarms with escalation and a suppression rule, deployed | Ask RJ, then deploy with `hand-test.md` steps 7 and 8 | none |
| Evidently drift | Gantt, architecture, team-and-roles, professor feedback, Lab 6 | Dec 8 | Missing; PSI runs in the monitor Lambda instead (`docs/adr/0001`) | A weekly report in `monitoring/evidently/` using PSI and KS | Run prompt 3, then one run by hand | 3 |
| Drift on CE rate, temperature and prediction mix | Recipe 17, recipe layer 7, proposal | Dec 8 | Partly: temperature and power only (`lambdas/monitor/app.py`) | All three in `DriftPSI` | Run prompt 4, redeploy the monitor Lambda | 4 |
| Injected drift fires an alarm | Build plan 12, PRR section 8 | Dec 8 | Missing | Alarm history saved in `docs/evidence/` | Run prompt 2, then the drills on Wed Dec 9 | 2 |
| Precision and recall from late labels | Recipe 17, recipe layer 7, proposal | Dec 8 | Built: graded at H+2, `panic-live-recall` | Cited in the operating model | Prompt 1 | 1 |
| SLOs | Team-and-roles, recipe 17, proposal (15 minutes, 99% of hours), Lab 6 | Dec 8 | In the patch: `docs/slo.md`, `reliability/slo_report.py` | Four SLOs with error budgets and freeze triggers | `python reliability/slo_report.py --days 7` | none |
| Runbook with hardware ECC fallback | Gantt, team-and-roles, recipe layer 7, Lab 6; "final runbook" in team plan week 4 | Dec 8, final Dec 15 | In the patch: `docs/runbook.md` | Six sections per alarm, each tested by a drill | After the drills, fix whatever the drill showed was wrong | 2 |
| Retraining on a schedule and on drift | Proposal XOps row and risks, recipe layer 5 | Dec 10 | Missing | Weekly schedule (off by default) and an alarm rule, as code | Run prompt 6 | 6 |
| XOps plan section | Team-and-roles, team plan, recipe docs | Dec 10, to Tom | Not written | 700 to 900 words, every claim linked to a file | Run prompt 1, check its numbers against the console | 1 |
| Operating model section | Team-and-roles, team plan, recipe docs | Dec 10, to Tom | Not written | Same | Same | 1 |
| Help RJ with the PRR and model cards | Team plan, build plan 15 | Dec 10 | Not started | PRR sections 7 to 10 filled, each item linked to evidence | Run prompt 8 after the drills | 8 |
| Help Tom with the architecture and scaling projection | Team plan deliverables | Dec 17 | `docs/scaling.md` exists | Your boxes on Tom's diagram are right | Review Tom's draft | none |
| Load test at 2x | PRR section 7 | Dec 10 | Missing | Offline numbers at 2x and 10x in `docs/scaling.md` | Run prompt 10 | 10 |
| Slide deck (you own it) | Gantt, team-and-roles, team plan, build plan 17, recipe "15-minute deck" | Dec 10 to 15 | Not started | The deck is in the repo and a timed run fits 15 minutes | Run prompt 9; Joe's screenshots come Fri Dec 11 | 9 |
| Your 3 minutes: pipeline, deployment and monitoring | Team-and-roles, team plan | Dec 16 | Not started | Rehearsed under 3 minutes | Rehearse on the Sat Dec 12 and Mon Dec 14 calls | 9 |

| Handoff | Due | Landed? |
|---|---|---|
| Joe to you: API contract | Sun Nov 22 | In code only (`lambdas/api/`); written down for the first time in `docs/contracts.md` |
| RJ to you: training and evaluation scripts | Tue Nov 24 | Yes: `ml/train.py`, `ml/evaluate.py` |
| Tom to you: Feature Store offline data | Mon Nov 30 | Partly: offline stores exist, but the pipeline doesn't train from them |
| You to Joe: endpoint name and IAM permission | Thu Dec 3 | Yes: scorer calls `panic-<level>`, `infra/iam/lambda-score-policy.json` |
| Joe to you: scoring logs in S3 | Sat Dec 5 | Yes: `scores/` and `shadow/scores/`, read by the monitor |
| Joe to you: demo screenshots | Fri Dec 11 | Not yet |
| You to Tom: your doc sections | Thu Dec 10 | Not yet |

## Guide: Where the sources disagree

1. **Who writes the deployment strategy section.** `team-and-roles.md` and the team plan give it to Joe. The 22-step recipe puts it in the purple XOps and deployment group with your XOps plan. Ask Joe on Dec 10; prompt 1 ends with a paste-ready rollout and rollback handoff for him either way.
2. **What the rollout stages are.** Recipe step 16 says shadow, then advisory, then automatic for rows only. The 8-layer recipe says shadow, then canary, then automatic for rows only. The proposal says automatic for row and column actions. `project-overview.md`, the decisions log and the professor feedback say shadow, advisory, canary at 1%, 10% and 100%, then scheduler integration. The live workflow retires rows and columns automatically. Agree one wording with Joe and RJ before the doc and the deck.
3. **Batch jobs or an endpoint.** The proposal's deployment row says SageMaker batch jobs; the Gantt, the architecture and the team plan say a serverless endpoint. What's built is an hourly batch that calls the serverless endpoints, so describe it that way and both hold.
4. **What the promotion gate measures.** Every source says a recall floor; the build gated on lift alone. The patch now gates on both (lift at least 10, recall at least 0.30) and `approve.py` checks recall too.
5. **Where training data comes from.** The architecture and team plan say the pipeline trains from the Feature Store. The offline store holds the simulated fleet, and training uses the real Calchas tables, which is the honest choice. Prompt 5 records this in an ADR rather than switching the source.

## Guide: Contracts and agent and repo setup

The ownership note says who owns what; the patch writes down the rest.

- **`docs/contracts.md`:** the owner of each path, every S3 prefix with writer, readers and marker, the evaluation report fields, lineage fields, endpoints, scorer environment variables, metrics and workflows. Changing one needs both lanes and a decisions-log line.
- **`AGENTS.md`** (with `CLAUDE.md` pointing to it): stay in your lane, never commit or push, never touch live AWS, contracts are fixed, no secrets, rebuild and teardown change together, run only ruff and pytest, end with a hand-test list.
- **`.github/`:** a pull request template, CODEOWNERS for your paths, and CI with a Gitleaks secret scan and Bandit.
- **Tests that pin contracts:** precision floors match `ml/train.py`, every alarm has a tier and a six-section runbook entry, lineage is on every registered version, and nothing is approved by a machine.

Still to do by hand: teammates' handles in CODEOWNERS (it only suggests reviewers), and two changes for Joe in the contracts file (an `ACTIONS_ENABLED` kill switch, and one line in `score_hour` so Bandit can drop its skip): ping Joe in the team chat before merging, since any teammate may review. Branch protection on `main` is off for now, by team decision (Dec 8).

## Guide: Apply it, then the week

The patch, the zip of the same files, `agent-prompts.md` and `hand-test.md` are in the project's `hbm-reliability` folder. These lines work in PowerShell and in a Mac terminal, from the repo root with the patch saved there:

```
git checkout main
git pull
git checkout -b caden/reliability-foundation
git apply caden-reliability-foundation.patch
python -m pytest -q
ruff check --select E9,F63,F7,F82,F401,F811,F841 app glue lambdas ml sim reliability tests
python ml/make_pipeline.py
python reliability/slo_report.py --days 7
python reliability/promote.py check --days 3
```

The last two only read from AWS. Deploying the alarms changes the live account, so ask RJ first; the command is in `hand-test.md`, step 8.

1. **Tue Dec 8:** apply the patch, open the pull request, start prompts 1 and 2.
2. **Wed Dec 9:** deploy the alarms after asking RJ, run the drills (drift needs three drifted hours), prompts 3 and 4.
3. **Thu Dec 10:** sections to Tom, code complete, optional class dry run; prompts 5 to 7 if time allows. Ask Joe about the deployment strategy section and the rollout wording.
4. **Fri Dec 11:** `approve.py check`, promote v4 if the shadow gate passes and practise a rollback, PRR sections (prompt 8), Joe's screenshots.
5. **Sat Dec 12 to Tue Dec 15:** the deck (prompt 9) and your 3 minutes, rehearsed on the two team calls, then the load test (prompt 10) and the final runbook.
6. **Wed Dec 16:** present. **Thu Dec 17, 11:59 PM:** submit.


---

# Appendix: agent prompts (one per session, in priority order)


## Prompt 1. XOps plan and operating model sections (due to Tom Thu Dec 10)

I'm the project manager coordinating the agents on PANIC. You are drafting Caden's two sections of the team's design
document. Read, in this order: sources/02-final-project/docs/proposal.md (the XOps plan and operating model rows),
sources/02-final-project/team-and-roles.md, sources/02-final-project/docs/build-plan.md (steps 8, 9, 12),
sources/05-diagrams/html-sources/recipe.html (layers 5 to 7), the Lab 4 and Lab 6 handouts in sources/01-course-material/assignments/,
sources/01-course-material/prr-template.md sections 7 to 10, then docs/slo.md, docs/runbook.md, docs/contracts.md,
docs/scaling.md, ml/make_pipeline.py, reliability/approve.py, reliability/promote.py, .github/workflows/ci.yml and
infra/monitoring/.

Write docs/design/xops-plan.md (700 to 900 words) with these parts:
1. Pipeline stages mapped to services: CI on every pull request (secret scan, lint, security lint, 130+ tests),
   SageMaker Pipeline (train, evaluate, gate on lift MinLift 10 and recall floor MinRecall 0.30, register
   PendingManualApproval), Caden's approval, shadow, promote, one-step rollback.
2. Champion-challenger rule with numbers: lift at least 10, recall at least 0.30, precision floor met, average precision no more than 0.02
   below the champion, lineage recorded (reliability/approve.py). Then the shadow gate: 24 graded hours, 5 failures,
   recall 30% (reliability/promote.py).
3. Retraining triggers: scheduled (weekly, EventBridge Scheduler starting the pipeline) and performance-based
   (panic-drift or panic-live-recall in ALARM). Say which are built and which are designed.
4. Lineage: commit, training data URI, build time and execution id on every registered version.
5. XOps maturity on the course's Level 0 to 4 scale (Manual, Repeatable, Automated, Governed, Optimizing): one row
   per area (data, training, deployment, monitoring, governance) with evidence, gap and the one investment that moves
   it up a level.
6. DORA metrics we can measure from git, the registry and Step Functions: deployment frequency, lead time, change
   failure rate, MTTR. Give today's value where the repo shows it and "not yet measured" otherwise.

Write docs/design/operating-model.md (700 to 900 words): the four SLOs with targets, error budgets and freeze
triggers (docs/slo.md), the eight alarms with their P1 to P4 tiers and escalation, the suppression rules, the five
monitoring layers mapped to dashboard widgets (infrastructure, pipeline, model, application, business), the drift
plan, live quality graded at H+2, graceful degradation to the hardware's ECC and sparing, on-call during the demo
week, the drills, and the postmortem rule. One Mermaid diagram per section.

Every claim names the file that proves it. Name what is not built (MLflow, Evidently, Kinesis, retraining triggers,
the composite alarm, the Prep step) as gaps with an owner, never as done. The deployment strategy section is
Joe's in team-and-roles.md: do not write it, but end the XOps plan with a five-line "For the deployment strategy"
handoff (rollout stages, gate numbers, rollback command, rollback trigger) that Joe can paste. Do not change any other file. Do not commit or push.
Do not touch AWS. Run only the two checks in AGENTS.md. End with a hand-test list: which numbers to check against the
live console before the sections go to Tom.

---

## Prompt 2. Failure drills script and evidence

I'm the project manager coordinating the agents on PANIC. You own the MLOps and reliability lane for this task only.
Read AGENTS.md, docs/runbook.md, docs/slo.md, docs/testing-guide.md (Level 4 drills) and infra/teardown.ps1 first.

Write infra/12-drills.ps1, a PowerShell 5.1 script a person runs by hand, one drill per call
(`-Drill drift|data-quality|refused-hour|missed-hour`):
1. drift: set TEMP_SHIFT=1.05 on panic-sim-tick, expect panic-drift in ALARM after 3 drifted hours.
2. data-quality: set BAD_SHARE=0.10, expect panic-data-quality in ALARM within 2 hours.
3. refused-hour: set BAD_SHARE=0.30, expect panic-hourly-failed on the next run.
4. missed-hour: disable the panic-hourly schedule for 2 hours, expect panic-hourly-missed. Copy the full
   update-schedule line from infra/teardown.ps1 and infra/rebuild.ps1, every flag.
Since Dec 9 the drill settings go through `sim_drill` in `infra/terraform/environments/dev/terraform.tfvars` (Terraform keeps BUCKET=panic-dev-data-701145280839 in the sim-tick environment).
Each drill prints the alarm state before, polls describe-alarms every 5 minutes up to its limit, saves
describe-alarm-history output to docs/evidence/drill-<name>-<yyyyMMdd-HHmm>.txt, and always restores the
environment or schedule in a finally block. `-Restore` puts everything back without running a drill.

Also add `-Drill rollback-plan`, which changes nothing: it runs `python reliability/promote.py plan` for the shadow
version and saves the promote and rollback commands to docs/evidence/rollback-plan-<yyyyMMdd-HHmm>.txt, so the
evidence shows one-step rollback is ready before anyone promotes.

Add docs/evidence/README.md with a table to fill: drill, date, alarm, minutes to alarm, minutes to recover, runbook
section followed, what we would change. Add tests to tests/test_ops_scripts.py that every drill restores what it
changes and keeps BUCKET in every environment it writes.

Do not run the script and do not touch AWS. Do not commit or push. Run only the two checks in AGENTS.md.
End with a hand-test list, including how long each drill takes and which email to expect.

---

## Prompt 3. Evidently drift job and MLflow tracking (Gantt: due Dec 8)

I'm the project manager coordinating the agents on PANIC. The charter and Dr. T's answers promise an Evidently drift
check; docs/adr/0001-psi-drift-in-the-monitor-lambda.md explains why the hourly check is PSI in the Lambda.
Read sources/01-course-material/assignments/ (Lab 6, the Evidently job and its traps), the ADR, lambdas/monitor/app.py
and docs/contracts.md first.

Write reliability/evidently_drift.py: a weekly SageMaker Processing job (sklearn 1.4-2-py312 image, ml.t3.medium,
evidently==0.7.21 pinned in its own requirements file) that compares the last 7 days of features/ against the
held-out baseline for every level, needs at least 500 rows, writes an HTML report and a JSON summary to
monitoring/evidently/, and logs each run to MLflow (tracking URI from an argument, default a local mlruns folder).
PSI is drift when above the threshold; KS reports a p-value and is drift when below it. Use two comparisons, never
one. The architecture diagram also says pipeline runs are tracked in MLflow: write reliability/mlflow_runs.py,
read-only on AWS, that reads every registered version of each level (evaluation.json from ModelMetrics and the
lineage in CustomerMetadataProperties) and logs one MLflow run per version with its metrics, recipe and commit, so
Lab 4's three-run minimum is met from the real registry. Add an infra script that launches one run by hand. Update the ADR with "Evidently runs weekly as the deep check".
Add headless tests on a small CSV that a shifted column is flagged and the 500-row minimum refuses a thin week.

Do not touch AWS. Do not commit or push. Run only the two checks in AGENTS.md. End with a hand-test list,
including the cost of one weekly run.

---

## Prompt 4. Drift on correctable-error counts and the prediction mix

I'm the project manager coordinating the agents on PANIC. The proposal promises drift monitors on CE rate,
temperature and the prediction mix; lambdas/monitor/app.py only checks temp, peak_power and aver_power.
Read AGENTS.md, docs/contracts.md, docs/runbook.md (drift detection plan), lambdas/monitor/app.py and
tests/test_monitor.py first.

In lambdas/monitor/app.py, add PSI (same 10 quantile bins and baseline as today) for the correctable-error count
feature each level trains on (find the column names in ml/train.py and the Glue output, do not guess), and a
prediction-mix PSI on the live score distribution against the held-out scores. Write them to the same drift.csv
rows and the same DriftPSI metric with a new Feature dimension value, so panic-drift covers them with no alarm change.
Keep the output contract in docs/contracts.md unchanged except for the new feature names, and update the drift plan
table in docs/runbook.md from "Owed" to "Built" for the two rows.

Add tests in tests/test_monitor.py: a shifted CE count gives PSI over 0.25, an unshifted hour under 0.1, and a
score distribution shifted by 0.2 trips the prediction-mix PSI. Do not touch AWS. Do not commit or push. Run only the
two checks in AGENTS.md. End with a hand-test list, including the one command that redeploys the monitor Lambda.

---

## Prompt 5. Prep step in the SageMaker Pipeline

I'm the project manager coordinating the agents on PANIC. The architecture diagram and build plan step 8 say the
pipeline is prep, train, evaluate, register; ml/make_pipeline.py has no prep step, and the team plan says the
pipeline runs on Feature Store data. The offline Feature Store holds the simulated fleet, while training uses the
real Calchas tables in processed/calchas/, so do not switch training to the offline store. Read AGENTS.md,
docs/contracts.md, ml/make_pipeline.py, ml/train.py, ml/evaluate.py, glue/validate_and_ingest.py,
infra/featurestore/ and tests/test_pipeline_contract.py first.

Add a Prep{Level} Processing step before Train{Level} (same sklearn image and instance as Evaluate) running a new
ml/prep.py that: reads the level's table from processed/calchas/, checks the columns ml/train.py needs (names, types,
no missing labels), fails the step on any violation, writes the training input to the step's
output, and writes prep.json with row count, failure count and a SHA-256 of the input. Train reads Prep's output.
Add the prep.json hash to the registered version's lineage as training_data_sha256. Write
docs/adr/0002-train-on-calchas-not-the-offline-store.md (why the simulated offline store is not a training source,
and what would change that). Extend tests/test_pipeline_contract.py: Prep comes before Train for every level, Train
reads Prep's output, and the gate still holds lift and recall.

Do not touch AWS. Do not change glue/ or infra/featurestore/ (Tom's lane). Do not commit or push. Run only the two
checks in AGENTS.md and `python ml/make_pipeline.py`. End with a hand-test list, including the upsert-pipeline
command for when Caden and RJ agree to rebuild it.

---

## Prompt 6. Retraining triggers as code

I'm the project manager coordinating the agents on PANIC. The XOps plan promises retraining on a schedule and on
drift. Read AGENTS.md, ml/make_pipeline.py, infra/04-training-pipeline.ps1, infra/09-hourly-automation.ps1,
infra/scheduler/ and infra/iam/ first.

Write infra/13-retraining-triggers.ps1 and its JSON inputs: an EventBridge Scheduler schedule that starts the
SageMaker pipeline weekly (Sunday 06:00 America/Denver), created DISABLED, and an EventBridge rule on
"CloudWatch Alarm State Change" for panic-drift and panic-live-recall entering ALARM that starts the same pipeline.
One IAM role with only sagemaker:StartPipelineExecution on that pipeline's ARN. Teardown must disable both and rebuild
must leave them as they were: update infra/teardown.ps1 and infra/rebuild.ps1 together. Add tests to tests/test_infra.py
for the least-privilege policy, the DISABLED default and the alarm names in the rule pattern.

Do not run anything against AWS. Do not commit or push. Run only the two checks in AGENTS.md. End with a hand-test
list and the cost per month of the schedule and rule.

---

## Prompt 7. CI that mirrors the course pipeline

I'm the project manager coordinating the agents on PANIC. Lab 4's pipeline is test, build, evaluate, register, with
a failure notification. Read AGENTS.md, .github/workflows/ci.yml, ml/make_pipeline.py and tests/ first.

Split .github/workflows/ci.yml into jobs that depend on each other: secrets (gitleaks), lint (ruff and bandit),
test (pytest), build (python ml/make_pipeline.py, then upload build/pipeline.json as an artifact), so a failure stops
at its phase. Registration stays manual and is not in CI: say so in a comment. Keep the existing step names visible.
Add a job summary that lists each phase and its result. Failure notification: GitHub emails the author on a failed
run by default; write in the workflow header that this is the notification channel, and do not add secrets.

Do not touch AWS. Do not commit or push. Run only the two checks in AGENTS.md, and `python ml/make_pipeline.py`.
End with a hand-test list for the first pull request.

---

## Prompt 8. PRR sections 7 to 10 (with RJ)

I'm the project manager coordinating the agents on PANIC. Read sources/01-course-material/prr-template.md and
prr-guide.md, then docs/slo.md, docs/runbook.md, docs/scaling.md, docs/contracts.md, infra/monitoring/,
reliability/ and docs/evidence/.

Write docs/prr/sections-7-10.md filling Infrastructure and serving, Observability and monitoring, Rollout and
rollback, and Operations and ownership in the template's order. Each item gets a status (Met, Partly, Not met), one
sentence, and a link to the file or the evidence. Leave sign-off names blank. Where evidence is missing (drills not
run, rollback not exercised, load test not run), say Partly and name the step that closes it.

Do not change any other file. Do not commit or push. End with a hand-test list of the evidence Caden must capture
before the review.

---

## Prompt 9. Slide deck (Caden owns the 15-minute deck; Gantt: Dec 10 to 15)

I'm the project manager coordinating the agents on PANIC. Caden owns the whole deck and presents pipeline,
deployment and monitoring for about 3 minutes. The talk is 15 minutes plus 5 of Q&A on Wed Dec 16.
Read sources/01-course-material/final-project-slides.md, the syllabus rubric (innovation and depth 40%, integration
30%, business 20%, presentation 10%), README.md, docs/evaluation.md, docs/scaling.md, docs/cost.md and docs/slo.md.

Write docs/deck/outline.md: 14 slides at most, one title line and at most 3 bullets each, speaker notes of 40 to 80
words, and the presenter per slide. Order: problem, cost of a crash, architecture across the eight layers, data
contract, models and honest evaluation (say v3's live numbers are inflated by the leak), actions and approvals, XOps,
operating model and SLOs, live demo (Joe), scale and cost, governance, what we would do next. Mark Caden's 3 minutes.
List the screenshots needed (Joe sends demo screenshots Fri Dec 11) and who captures each. The build plan's done-when
is that the deck is in the repo, so name the final file docs/deck/PANIC-final.pdf in the outline.

Do not change any other file. Do not commit or push. End with a hand-test list for a timed run-through.

---

## Prompt 10. Load test at twice today's fleet

I'm the project manager coordinating the agents on PANIC. docs/scaling.md measures 375 snapshots an hour
(150 rows, 150 columns, 75 banks) and about 90 seconds end to end. The PRR template asks for a load test at 2x.

Write tests/test_load.py, headless with moto like tests/test_monitor.py: simulate one hour at 2x (750 snapshots)
and 10x (3,750), run the Glue validate logic, score_hour with a fake endpoint that answers in 12 ms per call, and
the monitor. Assert each stage stays inside a budget that keeps the whole hour under 15 minutes, and that row counts
match end to end. Mark the 10x case slow so the default run stays under 30 seconds. Append a short "Measured offline"
table to docs/scaling.md under its own heading.

Do not touch AWS. Do not change lambdas/, glue/ or sim/. Do not commit or push. Run only the two checks in AGENTS.md.
End with a hand-test list.

---

# Appendix: hand-test list for the reliability patch

1. Apply on a new branch from main: `git apply caden-reliability-foundation.patch`. Expect no output.
2. `python -m pytest -q`. Expect 134 passed.
3. `ruff check --select E9,F63,F7,F82,F401,F811,F841 app glue lambdas ml sim reliability tests`. Expect "All checks passed!".
4. `python ml/make_pipeline.py`. Expect "12 top-level steps" and a last line ending "commit <sha>" (no -dirty after you commit). Open build/pipeline.json: every Check step has two conditions, lift >= MinLift (10) and recall >= MinRecall (0.30). The live pipeline keeps its old gate until someone upserts this definition; agree that with RJ first.
5. `python reliability/approve.py check --level row --version 4`. Expect PASS/FAIL lines, now including a recall line against the 0.30 floor, and a verdict. The lineage line FAILs for v4 because it was registered before lineage existed; that is expected. Read-only.
6. `python reliability/slo_report.py --days 1` and `python reliability/promote.py check --days 3`. Expect four SLO lines, then a verdict per level. Read-only.
7. Before deploying the new P1 alarm, check today's real alert share: CloudWatch > Metrics > PANIC/Scoring, Alerts and PartsScored, Sum, 1 hour, last 7 days. Expect the highest hour well under 10%. If it is near 10%, raise the threshold in panic-alert-storm.json first.
8. Deploy only the alarms, not the whole step-10 script (it re-creates the monitor Lambda):
   `Get-ChildItem infra\monitoring\alarms\*.json | ForEach-Object { aws cloudwatch put-metric-alarm --cli-input-json "file://infra/monitoring/alarms/$($_.Name)" }`
   then `aws cloudwatch put-dashboard --dashboard-name PANIC --dashboard-body file://infra/monitoring/dashboard.json`. Expect eight panic- alarms, each description starting P1 to P4. Ask RJ first: the testing guide says not to change the live system by hand without asking him.
9. Push the branch and open a pull request. Expect CI to show Secret scan, Lint, Security lint and Tests. Click one alarm's runbook link from its description on GitHub: it lands on that alarm's section.
10. docs/cost.md (RJ's file) says 6 alarms watching 18 metrics, $0.80 a month. With this patch it is 8 alarms watching 25 metrics (the slow alarm reads 1, the alert-storm alarm reads 6), so (25 - 10 free) x $0.10 = $1.50 a month. Tell RJ.
11. Add the Dec 8 decision to sources/02-final-project/decisions-log.md: Caden approves registry versions.
12. Ask Joe at the Dec 10 hand-in who writes the deployment strategy section: team-and-roles gives it to him, the build recipe puts it in your purple group. Prompt 1 ends with a paste-ready handoff for him either way.
13. Ask Joe and RJ which rollout wording the doc and deck use: the recipe says automatic actions for rows only, the proposal and the live workflow retire rows and columns automatically.
