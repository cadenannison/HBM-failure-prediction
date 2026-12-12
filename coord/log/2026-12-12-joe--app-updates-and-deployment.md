# Review model action and notification paths

Branch: joe/app-updates-and-deployment · Agent: codex · Stage: design · Issue: (none)

## Changed

- `ACTION_REVIEW.md`: documents the source action tiers, existing Terraform and code, live limitations and integration work.

## Claim

- Claim file: `coord/claims/joe--app-updates-and-deployment.md`, written by the agent. Paths added later: none.
- Person: commit and push the claim file on its own (`claim: Review model action and notification paths`) so the board shows it.

## Touched other lanes

- none (root review and coordination hand-back are not assigned to another lane in the owner table).

## Checks

`python scripts/check.py`: Summary: lint FAILED, coord lint ok, scope FAILED, tests FAILED, security lint ok. Ruff and pytest are missing from the available Python environment. Scope reports the previous branch's untracked `DEMO_WORK.md` and hand-back, plus two Terraform lock files created by Joe's initialization; these pre-existing files were not changed by this review.

## Decisions

- Document existing wiring and its limits instead of duplicating the SNS and workflow infrastructure. No behavior changed; ADR: none.

## Not checked

- AWS resources, subscriptions, notification delivery and live inference; no live operations were performed by the agent.

## Optional requests

- none.

## Hand-test

1. Compare the tier table in `ACTION_REVIEW.md` with `sources/02-final-project/project-overview.md` → row, column, bank and server actions and approvals match.
2. Compare the bank path with `statemachine/panic-actions.asl.json` and `lambdas/request_approval/app.py` → pending approval and SNS behavior match, while hardware isolation is not implemented.
