# Prep step in the training pipeline

Branch: caden/prep · Agent: claude · Stage: prepare · Issue: (none)

## Changed

- `ml/prep.py` (new): checks one level's Calchas table, copies it unchanged for Train and writes `prep.json`.
- `ml/make_pipeline.py`: adds `Prep{Level}` before `Train{Level}`, points Train at Prep's output and registers `prep.json` as `ModelDataQuality`.
- `ml/pipeline.json`: regenerated with `python ml/make_pipeline.py --terraform` (16 top-level steps).
- `infra/train.ps1`: uploads `prep.py` with the other code.
- `infra/ci/train.yml`: uploads `prep.py` and triggers on `ml/prep.py`.
- `infra/iam/github-deploy-policy.json`: lets the GitHub role upload `artifacts/code/prep.py`.
- `docs/adr/0002-train-on-calchas-not-the-offline-store.md` (new, proposed): why training stays on Calchas, and what would change that.
- `tests/test_prep.py` (new): good table, bad columns, non-numeric feature, bad label, no failures, no rows, the committed tables, the upload paths.
- `tests/test_pipeline_contract.py`: Prep comes before Train, Train reads Prep's output; the lineage assertion now follows the data through Prep.

## Claim

- Claim file: `coord/claims/caden--prep.md`, written by agent. Paths added later: none. Tests mode: `modify`.
- Person: commit and push the claim file on its own (`claim: Prep step in the training pipeline`) so the board shows it.

## Touched other lanes

- `infra/train.ps1`: shared (Team) in `docs/contracts.md`; RJ's per the task. Without the upload, Prep has no code to run.
- `infra/ci/train.yml`: not in the Owners table; RJ's per the task. The Train workflow must upload the same code.
- `infra/iam/github-deploy-policy.json`: IAM, Tom. The GitHub role can only upload the files it names.

## Checks

`.venv/bin/python scripts/check.py`: lint ok, coord lint ok, scope ok, tests ok (278 passed). Bandit is not installed here; CI runs it.

## Decisions

- Prep requires the exact columns in order, with no extras, because Train takes the last column as the label and the endpoint takes features in order. Blank and infinite values count as not numeric (ADR: `docs/adr/0002-train-on-calchas-not-the-offline-store.md`).
- Prep has two outputs, so Train's input folder holds only the table.
- With `--one-at-a-time`, the wait moved from Train to Prep, so processing jobs also take turns. The committed definition runs levels in parallel.
- No `training_data_sha256` in lineage (the lane plan's prompt 5 asks for it; this task does not). The hash is in `prep.json`.
- The ADR is named `0002-` as the task asked, not with a date.

## Not checked

- Nothing ran in SageMaker. `ml/prep.py` has not run in the XGBoost 1.7-1 image (Python 3.8, its pandas), only locally.
- `infra/train.ps1` and the workflow were not run.
- `train.yml` is not active: `.github/workflows/` holds only `ci.yml`.
- Not updated: the header comment in `infra/ci/train.yml`, the trigger list in `infra/terraform/README.md`, and `docs/contracts.md` (no line yet for `ModelDataQuality`). The workflow's test job does not run `tests/test_prep.py`; CI's full test run does.

## Optional requests

- none

## Hand-test

1. `python -c "import json; s={x['Name']:x for x in json.load(open('ml/pipeline.json'))['Steps']}; print(json.dumps(s['PrepBank'], indent=2)); print(s['TrainBank']['Arguments']['InputDataConfig'][0]['DataSource']['S3DataSource']['S3Uri'])"`
   → PrepBank runs `prep.py --level bank` on `ml.t3.medium`; the last line is `{'Get': "Steps.PrepBank.ProcessingOutputConfig.Outputs['train'].S3Output.S3Uri"}`.
2. `.venv/bin/python ml/prep.py --level bank --input-dir sources/03-dataset/calchas-data/processed_data --out-dir build/prep/train --report-dir build/prep/report`, then open `build/prep/report/prep.json`
   → 62930 rows, 427 failures, 18 columns, sha256 starting `ee6e3d90`.
3. Merge, then RJ runs `tf.ps1 apply` from that clean checkout, then `infra\train.ps1`. Apply first: it deploys the new pipeline and the new GitHub permission.
   → `PrepRow`, `PrepCol`, `PrepBank` and `PrepServer` are green in SageMaker Pipelines.
4. In the Model Registry, open each new version's data quality and open the linked `prep.json` (the console may show only the S3 link)
   → rows / failures: row 62930 / 193, col 62930 / 248, bank 62930 / 427. Server normally misses the gate and registers nothing; read its file at `artifacts/pipeline/<execution id>/prep/server/report/prep.json` → 105826 / 543.
5. `python reliability/approve.py check --level row --version <new version>`, and the same for col and bank
   → the check still passes. It reads `ModelQuality`, which did not change.
6. Quota: a new account may have a low `ml.t3.medium` processing quota, and the four Prep jobs start together. If Prep sits in Pending or fails with `ResourceLimitExceeded`, check Service Quotas, SageMaker, "ml.t3.medium for processing job usage".
