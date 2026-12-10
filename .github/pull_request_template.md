## What changes

Before:

After:

## Lane, claim and contracts

- Lane (from `docs/contracts.md`) and AISDLC stage:
- Issue: #
- Claim: `coord/claims/<branch>.md` (deleted in the last commit before merge)
- Agent hand-back: `coord/log/...` (or "written by hand")
- Lanes this diff touches (`python scripts/agents/coord.py review`, "ping these owners"), and the files from the
  hand-back's "Touched other lanes":
- If this PR touches another lane's files, ping that owner in the team chat before merging. Any teammate may review.
- Contracts touched (S3 prefix, CSV columns, endpoint, env var, metric, alarm), or "none":
- If a contract changed: the lanes that use it were told, and `decisions-log.md` has a line.
- ADRs or optional `coord/requests/` added:

## Checks

- [ ] `python scripts/check.py` passes (lint, all tests, coordination lint, scope)
- [ ] No tests removed or skipped (or the `tests-modified` label is on, with the reason here)
- [ ] New AWS resources are in both `infra/rebuild.ps1` and `infra/teardown.ps1`, or there are none
- [ ] No secrets, keys or `.env` files

## How to test by hand

1.
