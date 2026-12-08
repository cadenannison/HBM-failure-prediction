## What changes

Before:

After:

## Lane and contracts

- Lane (from `docs/contracts.md`):
- Contracts touched (S3 prefix, CSV columns, endpoint, env var, metric, alarm), or "none":
- If a contract changed: the consuming lane's owner is a reviewer, and `decisions-log.md` has a line.

## Checks

- [ ] `ruff check --select E9,F63,F7,F82,F401,F811,F841 app glue lambdas ml sim reliability tests`
- [ ] `python -m pytest -q`
- [ ] New AWS resources are in both `infra/rebuild.ps1` and `infra/teardown.ps1`, or there are none
- [ ] No secrets, keys or `.env` files

## How to test by hand

1.
