# Previous model data: every registry version's metrics, settings and lineage

Branch: rj/previous-model-data · Agent: claude · Stage: docs · Issue: (none)

## Changed

- `docs/previous-model-data/` (new), for Tom: every version in the Model Registry (account `701145280839`), exported
  read-only on Dec 14 by a one-time helper that RJ ran. Row, column and bank have v1 (Approved, live) and v2 (the first
  `panic-cicd` build, PendingManualApproval). Server has none, because the gate blocked it.
  - `summary.md`: one table to read.
  - `models.csv`: one row per version, 36 columns.
  - `models.json` and `versions/<level>-v<n>.json`: the full record per version, from three sources: the registry,
    the pipeline's `evaluation.json`, and `panic/metadata.json` from the model bundle (features, hyperparameters, test
    and cross-validated metrics).
  - `README.md`: what each file and column means, how to load them, and why the version numbers restart in this
    account.

Worth knowing: v2 reproduces v1 exactly (lift 167.1 / 126.3 / 78.3, the same alerts), retrained from scratch by
CodePipeline with the same recipe, data and seed.

## Claim

- Claim file: `coord/claims/rj--previous-model-data.md`, written by the agent, tests mode `new-only`. Paths added
  later: none.

## Touched other lanes

- none

## Checks

`python scripts/check.py` in a fresh environment built only from `requirements-dev.txt`, as CI runs it, with these
files in place. Row v2's test counts were spot-checked against its model bundle's metadata. No credentials are in
the files: the lineage holds ARNs, S3 paths and commit ids only.

## Decisions

- none

## Not checked

- The export is a snapshot from Dec 14, 5:09 pm Mountain time. Versions registered later (for example by the drift
  trigger) are not in it.

## Optional requests

- none

## Hand-test

1. Open `docs/previous-model-data/summary.md` on GitHub. The table shows six versions.
2. `python -c "import pandas as pd; print(pd.read_csv('docs/previous-model-data/models.csv').shape)"` prints
   `(6, 36)`.
