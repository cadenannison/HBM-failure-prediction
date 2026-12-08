# Working agreement for coding agents (and people)

This repository is PANIC, a four-person class project for CS 401R. Read `README.md`, `docs/contracts.md`,
`docs/testing-guide.md` and `coord/README.md` before changing anything. Claude Code reads this file through
`CLAUDE.md`; Codex reads it directly. Both run the same guard (`scripts/agents/guard.py`) before every shell command
and edit, so a rule below that the guard enforces will be blocked, not just discouraged.

## Before you start

1. Run `git rev-parse --abbrev-ref HEAD` and `python scripts/agents/coord.py board`.
2. Your branch must have a claim in `coord/claims/` (a person writes it with `coord.py claim`). Read it: its `paths`
   are the only files you change, its `stage` is the AISDLC stage this work belongs to, its `tests` mode says what
   you may do to existing tests. No claim, or you are on `main`: stop and say so.
3. If the board shows another claim overlapping yours, stop and say which.

## Rules

1. **Stay in your lane and your claim.** The owner table in `docs/contracts.md` says who owns which paths; the claim
   narrows that to this task. If the task needs a change outside the claim, do not make it: write a request file in
   `coord/requests/` (see `coord/README.md`) and mention it in the hand-back.
2. **Never commit, push, merge, tag, rebase, switch branches or open a pull request.** Read-only git only (status,
   diff, log, show, blame, fetch). Leave changes in the working tree. A person reviews and commits them, with no AI
   attribution lines.
3. **Never touch the live AWS account.** Do not run `infra/*.ps1`, PowerShell, the AWS CLI, `reliability/` scripts,
   boto3 against real credentials, or anything that creates, changes or deletes cloud resources. Tests fake AWS
   with moto. A read-only look happens only when the task says so and a person has created `.agent-allow/aws-read`.
4. **Contracts are fixed.** S3 prefixes, CSV columns, endpoint names, environment variables and metric names in
   `docs/contracts.md` change only when the task says to change that contract. Contract changes need the owning and
   consuming lanes to approve and a line in `sources/02-final-project/decisions-log.md`.
5. **No secrets in the repo.** No keys, tokens, account passwords or `.env` files; do not read `.env`. CI runs a
   secret scan.
6. **Keep teardown honest.** A new AWS resource goes into both `infra/rebuild.ps1` and `infra/teardown.ps1`.
7. **Never weaken a test to make code pass.** Add tests in new files under `tests/`. Existing test files change only
   as the claim's `tests` mode allows (`new-only`, `add`, `modify`); CI fails on removed tests or new skips.
8. **Do not install or add dependencies** unless the task says so and a person has created `.agent-allow/deps`.
9. **Do not change agent tooling** (`AGENTS.md`, `CLAUDE.md`, `.claude/`, `.codex/`, `scripts/agents/`,
   `scripts/hooks/`, `scripts/check.py`, `.github/`) unless a person has created `.agent-allow/tooling`.
10. **Only these checks.** From the repository root, this must pass before you hand back:

    ```
    python scripts/check.py
    ```

    It runs the lint, every test, the coordination lint and the scope check. While working you may run
    `python scripts/check.py --fast` (no tests) or one test file with `python -m pytest -q tests/<file>.py`.
    Never run live regressions, load tests or anything that waits on AWS.

## Hand-back

Write it twice: as your final message, and as a file at the path `python scripts/agents/coord.py log-path` prints
(copy `coord/templates/log.md`). Include:

- what changed, by file, in a sentence each;
- the check results (`python scripts/check.py` summary line);
- decisions you made and why (a decision that changes how the system works also gets an ADR, below);
- anything you could not check, and any request you wrote in `coord/requests/`;
- a **hand-test list**: numbered steps a person runs to see the change work, with the expected result of each.

## Decisions and handoffs

- A decision that changes how the system works gets an ADR: a new file `docs/adr/YYYY-MM-DD-<lane>-<slug>.md` from
  `coord/templates/adr.md` (dated names, so two lanes never pick the same number). Status `proposed`; a person
  accepts it.
- A change another lane must make goes in `coord/requests/<from>-to-<to>--<slug>.md` from
  `coord/templates/request.md`, with `status: open`. The other lane's person sets `accepted`, `done` or `declined`.
- Lane names in file names: `tom`, `rj`, `caden`, `joe`, `team`.

## Style

- Python 3.12, standard library first. Match the surrounding code; keep modules loadable by `tests/conftest.py`'s
  `load()`.
- Scripts in `infra/` are PowerShell 5.1 compatible: no `&&`, pass JSON to the AWS CLI with `file://`.
- Shell scripts and git hooks keep LF line endings (`.gitattributes`), so they run on Windows Git Bash too.
