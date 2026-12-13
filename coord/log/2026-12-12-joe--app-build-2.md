# Demo endpoint and integration plan

Branch: joe/app-build-2 · Agent: codex · Stage: design · Issue: (none)

## Changed

- `DEMO_WORK.md`: records the live demo goal, existing prediction and approval paths, infrastructure plan, Joe's failed backend initialization and outstanding work.

## Claim

- Claim file: `coord/claims/joe--app-build-2.md`, written by the agent. Paths added later: none.
- Person: commit and push the claim file on its own (`claim: Demo endpoint and integration plan`) so the board shows it.

## Touched other lanes

- none (root planning document and coordination hand-back are not assigned to another lane in the owner table).

## Checks

`python scripts/check.py`: Summary: lint FAILED, coord lint ok, scope ok, tests FAILED, security lint ok. Ruff and pytest are not installed in the available Python environment.

## Decisions

- Plan to reuse the existing approval workflow where an appropriate action exists; its integration with on-demand predictions remains open. No system behavior changed; ADR: none.
- Ask Joe before each Terraform command and review its plan before any apply.

## Not checked

- Live account, endpoint, model version, SNS subscriptions and end-to-end behavior; the agent ran no AWS operations. Joe reported that Terraform initialization failed because the configured state bucket was absent.

## Optional requests

- none.

## Hand-test

1. Open `DEMO_WORK.md` and compare the existing design with `app/README.md` and `statemachine/panic-actions.asl.json` → the document distinguishes the prediction route from the action workflow.
2. Review the outstanding work with RJ and Caden → the model, threshold and approval integration are identified as unresolved before deployment.
