# Remove course content so the repo stands alone

Branch: caden/clean-proj · Agent: claude · Stage: docs · Issue: none

## Changed

- Deleted: `sources/README.md`, `sources/.gitmodules`, `sources/01-final-project/**`, `sources/04-diagrams/**` (old plan diagram showing unbuilt parts; `docs/architecture.png` replaces it), `sources/05-explainers/**`, `docs/lanes/**`, `DEMO_WORK.md`, `ACTION_REVIEW.md`.
- `docs/decisions-log.md`: moved from `sources/01-final-project/`, course milestones removed; `AGENTS.md`, `coord/README.md`, `scripts/agents/coord.py` point at it.
- `README.md`: course line and demo password removed, repository map matches the tree, abstract link and screenshots row updated.
- `abstract.md`: heading fixed. `app/README.md`, calchas data notes, research notes: course or submodule wording.
- `docs/` (ADRs, cost, design, runbook, security, SLO, scaling, value scorecard), `infra/`, `pipeline.yaml`, `buildspec.yml`, `Makefile`, `docker-compose.yml`, `scripts/`, `ml/`, `monitoring/`: lab and class wording removed; pointers to the missing `docs/destroy.md` and deleted plan removed. `scripts/verify.py` section titles no longer carry lab numbers; no logic changed.

- Follow-up: `course=cs401r` tags removed (the next `terraform apply` will update tags on live resources); lab/class comments removed from tests (claim mode now `modify`; no assertions changed); diagram and cost model labels removed, PNG re-rendered; saved apply, plan and verify evidence edited to drop labels, tags and local paths, noted in `docs/evidence/README.md`.

- `docs/contracts.md`: decisions-log path fixed (a person created `.agent-allow/contracts`); no contract changed.

## Claim

- `coord/claims/caden--clean-proj.md`, written by agent. Paths added later, the last set being `README.md`, `abstract.md`, root build files, `docs/**`, `infra/**`, `scripts/verify.py`, `scripts/ci_collect.py`, `scripts/validate-local.ps1`, `ml/leak_audit.py`, `sources/02-dataset/**`, `app/README.md`. The RJ and Joe claims that held these went away once deleted remote branches were pruned.
- Person: commit and push the claim file on its own (`claim: <task>`).

## Touched other lanes

- Edits and deletions across RJ, Tom and Joe files (docs, infra, app notes, sources); wording, comments and docs only.

## Checks

`python scripts/check.py`: lint ok, coord lint ok, scope ok, tests ok (696 passed). Bandit not installed, skipped. A copy without ignored files also passed 696 tests and served the demo app's home page. No broken Markdown links.

## Decisions

- Decisions log kept at `docs/decisions-log.md` (ADR: none).
- AWS account IDs and repository name left: they configure the deployment.

## Not checked

- No Terraform, PowerShell, AWS, LocalStack or Docker run. Hosted demo, slides and video links not opened.
- Left as records: `screenshots/`, `coord/log/`. The `--include-northstar` option in `infra/destroy.py` stays (it is a feature).
- The demo password remains in git history of a public repo; change `DEMO_PASSWORD` in Vercel.
- No LICENSE file. Git history still holds the removed material.

## Optional requests

- none

## Hand-test

1. `git status --short` → the deletions and edits above; nothing under `sources/02-dataset/calchas-data/`.
2. `python scripts/check.py` → all four checks ok.
3. Read `README.md` → no password, repository map matches the folders.
