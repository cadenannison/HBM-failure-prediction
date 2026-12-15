# Previous model data

Every PANIC model version in the Model Registry (account `701145280839`): its test scores, training settings and
lineage. There's one row per version in [models.csv](models.csv), and the table to read is in [summary.md](summary.md).

The data was exported read-only from AWS by a one-time script, and the files are generated, so don't edit them by
hand.

## Files

| File | What it is | Open it with |
|---|---|---|
| `summary.md` | One table: every version's status, scores and commit | GitHub, any Markdown viewer |
| `models.csv` | Every number, one row per version (columns below) | Excel, Google Sheets, pandas |
| `models.json` | Every version's full record: registry, evaluation report, training metadata (feature list, hyperparameters, test and cross-validated metrics) | Python, any JSON viewer |
| `versions/<level>-v<n>.json` | The same full record, one file per version, e.g. `versions/row-v2.json` | Python, any JSON viewer |

## Load it

```python
import json
import pandas as pd

df = pd.read_csv("docs/previous-model-data/models.csv")
print(df[["level", "version", "status", "live", "lift", "precision", "recall"]])

records = json.load(open("docs/previous-model-data/models.json"))
row_v1 = next(r for r in records if r["level"] == "row" and r["version"] == 1)
print(row_v1["training"]["features"])          # the input features, in order
print(row_v1["training"]["params"])            # XGBoost hyperparameters
print(row_v1["training"]["metrics"]["test"])   # every test-set count and score
```

To compare versions of one level in Excel or Google Sheets, open `models.csv` and filter on `level`.

## Levels and version numbers

- **Levels:** `row`, `col`, `bank` and `server`. Each level is its own model with its own registry group,
  `panic-<level>`. Version numbers count separately in each group.
- **The numbers restart in this account.** Version 1 here, trained Dec 13, is the recipe that
  [evaluation.md](../evaluation.md) calls **v4**. The old account (`278634873542`) held v1 to v4 and was deleted, so
  those models are gone. Their history is in [evaluation.md](../evaluation.md), sections 2 to 4.
- **Status:**
  - `PendingManualApproval`: registered, waiting for a person.
  - `Approved`: a person approved it.
  - `Rejected`: a person or a failed CI build turned it down.
- **Serving:** approval alone doesn't serve a model. A version serves only when `live_model_version` in
  `infra/terraform/environments/dev/terraform.tfvars` names it.
- **Server:** a level with no rows means the pipeline's gate (lift at least 10 and recall at least 0.30) blocked every
  run of it, so nothing was registered.

## Columns in models.csv

All scores are on the held-out test set unless the column starts with `cv_`. A row is one component-hour, and a
"failure" is a component that gets an uncorrectable error within the next hour.

| Column | Meaning |
|---|---|
| `level` | `row`, `col`, `bank` or `server` |
| `version` | Registry version number within that level |
| `status` | Registry approval status (see above) |
| `live` | `yes` if `terraform.tfvars` serves this version now. Only row, column and bank serve, and the column is empty while paused |
| `registered_utc` | When the training pipeline registered it |
| `trained_utc` | When training finished |
| `recipe` | Training recipe. `v4`: episode-safe split, shallow monotone XGBoost, threshold from the precision floor ([evaluation.md](../evaluation.md), section 4) |
| `lift` | Average precision divided by the failure rate: how many times better than chance the model puts real failures at the top of the list. The registry gate needs at least 10 |
| `average_precision` | Area under the precision-recall curve, 0 to 1 |
| `precision` | Share of alerts that were real failures, at the alert threshold |
| `recall` | Share of real failures that got an alert, at the alert threshold |
| `f1` | Harmonic mean of precision and recall |
| `alert_threshold` | A part alerts when its score is at or above this, 0 to 1 |
| `precision_floor` | The promise: the minimum share of real alerts. 0.10 for rows and columns (automatic actions), 0.20 for banks and servers (a person approves) |
| `meets_precision_floor` | 1 if the test precision met the floor, 0 if not |
| `test_examples` | Test rows (component-hours) |
| `test_failures` | Test rows that failed within the next hour |
| `true_alerts`, `false_alerts`, `missed_failures` | Counts at the alert threshold on the test set |
| `cv_lift`, `cv_average_precision`, `cv_precision`, `cv_recall` | The same scores from 4-fold blocked cross-validation on the training part, which is where the threshold was picked |
| `paper_f1` | The Calchas paper's F1 for this level, for reference |
| `num_features` | Number of input features. The names are in `models.json` |
| `max_depth`, `eta`, `num_round` | XGBoost tree depth, learning rate and number of trees |
| `xgboost_version` | XGBoost version used to train |
| `git_commit` | Commit the training pipeline definition was deployed from |
| `ci_commit`, `ci_build` | Commit and CodeBuild run that trained it. Only for versions trained by CodePipeline `panic-cicd` |
| `pipeline_execution` | SageMaker pipeline execution that trained it. For versions trained by hand, the execution id is in `model_data_url` |
| `approval_note` | The note written by whoever approved or rejected it |
| `model_data_url` | S3 location of the model bundle (`model.tar.gz`) |

## Refresh it

The export script was a one-time helper. To refresh the data, ask RJ, or read any version directly:

```
aws sagemaker describe-model-package --model-package-name arn:aws:sagemaker:us-east-1:701145280839:model-package/panic-row/2 --profile panic --region us-east-1
```
