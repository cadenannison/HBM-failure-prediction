# Working agreement for coding agents (and people)

This repository is PANIC, a four-person class project for CS 401R. Read `README.md`, `docs/contracts.md`,
`docs/testing-guide.md` and `coord/README.md` before changing anything. Claude Code reads this file through
`CLAUDE.md`; Codex reads it directly. Both run the same guard (`scripts/agents/guard.py`) before every shell command
and edit, so a rule below that the guard enforces will be blocked, not just discouraged.

## Before you start

1. A person makes the branch and gives you the task. Run `git rev-parse --abbrev-ref HEAD`; on `main`, stop and say so.
2. Read the task, this file, `docs/contracts.md` and the code you need. Then you know which files the work touches.
3. Run `python scripts/agents/coord.py board`. If another active claim overlaps a file you need, stop and say which
   claim. Otherwise write your own claim with `python scripts/agents/coord.py claim --task "..." --stage <stage>
   --paths "a,b/**"`. Its `stage` is the AISDLC stage; `--tests` sets what you may do to existing tests.
4. Edit only the claimed paths. If you later need another file, run the board check again, then run `coord.py claim`
   again with the new paths (it adds them), and list the addition in your hand-back. If a path is already claimed by
   someone else, stop and say which claim.
5. You cannot commit, so tell your person to commit and push the claim file on its own (`claim: <task>`) now, so the
   board shows it to everyone.

## Rules

1. **Claim what you touch, and say so.** Any file in any lane may go in your claim, with no approval step. The owner
   table in `docs/contracts.md` says whose lane a path is in: for every file you change in another lane, `coord.py
   claim` prints an FYI line, and you list it in the hand-back under "Touched other lanes". A `coord/requests/` file is
   optional, for a change you want another person to make, not for one you made yourself.
2. **Never commit, push, merge, tag, rebase, switch branches or open a pull request.** Read-only git only (status,
   diff, log, show, blame, fetch). Leave changes in the working tree. A person reviews and commits them, with no AI
   attribution lines.
3. **Never touch the live AWS account.** Do not run `infra/*.ps1`, PowerShell, the AWS CLI, `reliability/` scripts,
   boto3 against real credentials, or anything that creates, changes or deletes cloud resources. Tests fake AWS
   with moto. A read-only look happens only when the task says so and a person has created `.agent-allow/aws-read`.
4. **Contracts are fixed.** S3 prefixes, CSV columns, endpoint names, environment variables and metric names in
   `docs/contracts.md` change only when the task says to change that contract. A contract change needs a person to
   create `.agent-allow/contracts`, tell the lanes that use the contract, and add a line to
   `sources/02-final-project/decisions-log.md`.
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
- **Claim:** the claim file you wrote (`coord/claims/<branch>.md`), any paths you added to it later, and a reminder
  that your person commits and pushes the claim file on its own (`claim: <task>`);
- **Touched other lanes:** every file you changed outside your own lane, with its owner from `docs/contracts.md`
  ("none" if none);
- anything you could not check, and any optional request you wrote in `coord/requests/`;
- a **hand-test list**: numbered steps a person runs to see the change work, with the expected result of each.

## Decisions and handoffs

- A decision that changes how the system works gets an ADR: a new file `docs/adr/YYYY-MM-DD-<lane>-<slug>.md` from
  `coord/templates/adr.md` (dated names, so two lanes never pick the same number). Status `proposed`; a person
  accepts it.
- Optional: a change you want another person to make (not one you made yourself) goes in
  `coord/requests/<from>-to-<to>--<slug>.md` from `coord/templates/request.md`, with `status: open`. The other lane's
  person sets `accepted`, `done` or `declined`.
- Lane names in file names: `tom`, `rj`, `caden`, `joe`, `team`.

## Style

- Python 3.12, standard library first. Match the surrounding code; keep modules loadable by `tests/conftest.py`'s
  `load()`.
- Scripts in `infra/` are PowerShell 5.1 compatible: no `&&`, pass JSON to the AWS CLI with `file://`.
- Shell scripts and git hooks keep LF line endings (`.gitattributes`), so they run on Windows Git Bash too.
