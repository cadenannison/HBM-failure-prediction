# Leak audit of the v4 split (v1 in the host account)

Branch: rj/leak-audit · Agent: claude · Stage: evaluate · Issue: (none)

## Changed

- `ml/leak_audit.py`: checks the split the pipeline trains with (episodes cut, failures near each other, shuffled-label null, other seeds, identical rows) and prints PASS/WARN/FAIL with observed values.
- `tests/test_leak_audit.py`: the audit catches a v3-style random split and passes the episode-safe split (synthetic, fast).
- `docs/evaluation.md`: section 6 with the results and what they mean for the claims we make.
- `docs/evidence/final-leak-audit.txt`, `docs/evidence/README.md`: the audit's output as evidence.

## Claim

- Claim file: `coord/claims/rj--leak-audit.md`, written by the agent. Paths added later: none.

## Touched other lanes

- none

## Checks

`python scripts/check.py`: see the helper's run. `python ml/leak_audit.py`: PASSED (0 fail, 0 warn).

## Decisions

- Quote lift as a range over splits (17x to 177x, all above the 10x gate), not seed 0's numbers alone. (ADR: none)

## Not checked

- The audit runs on the local data and XGBoost build; SageMaker's run gives the same split and slightly different lift (167x vs 177x for row).

## Optional requests

- none

## Hand-test

1. `python ml/leak_audit.py --levels row --seeds 2` → PASSED in about 15 seconds.
