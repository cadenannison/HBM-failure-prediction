# Resolve the merge of main into the cleanup branch

Branch: caden/clean-proj · Agent: claude · Stage: docs · Issue: none

## Changed

- `README.md`: took main's new links and kept the demo password and class name out.
- `docs/cost.md`: took main's numbers and removed the "class's Lab 7 format" wording.
- `docs/design-document.md`: removed the course name and fixed the link to the moved decisions log.
- `sources/README.md`: stays deleted, as on this branch.

## Claim

- Claim file: `coord/claims/caden--clean-proj.md`, written by agent. Paths added later: none.
- Person: it is already on the branch.

## Touched other lanes

- none beyond what the cleanup claim already covers

## Checks

`python scripts/check.py`, run during the merge: lint ok, coord lint ok, scope FAILED, tests ok (696 passed). The scope
failure names two files that came in from main (`coord/claims/rj--submission-docs.md`,
`screenshots/11-mlflow-runs-local.png`); it should clear once the merge is committed. Neither file was added to the
claim, because this branch did not write them and undoing them would drop main's work from the merge.

## Decisions

- Kept `sources/README.md` deleted because it describes folders this branch removes (ADR: none).

## Not checked

- The slide PDF's contents. The reviewer subagent was not run. bandit is not installed locally.

## Optional requests

- none

## Hand-test

1. Open `README.md` on the branch after pushing → new document links open and no password is shown.
2. `python scripts/check.py` after the merge commit → all checks pass.
