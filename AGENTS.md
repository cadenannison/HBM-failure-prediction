# Working agreement for coding agents (and people)

This repository is PANIC, a four-person class project for CS 401R. Read `README.md`, `docs/contracts.md` and
`docs/testing-guide.md` before changing anything.

## Rules

1. **Stay in your lane.** The owner table in `docs/contracts.md` says who owns which paths. Change only the paths your
   task names. If the task needs a change in another lane, stop and describe the change instead of making it.
2. **Never commit, push, merge, tag or open a pull request.** Leave changes in the working tree. A person reviews and
   commits them.
3. **Never touch the live AWS account.** Do not run `infra/*.ps1`, the AWS CLI, boto3 against real credentials, or
   anything that creates, changes or deletes cloud resources, unless the task says so in those words and names the
   resource. Reading with `--profile panic` is allowed only when the task says so. Tests fake AWS with moto.
4. **Contracts are fixed.** S3 prefixes, CSV columns, endpoint names, environment variables and metric names in
   `docs/contracts.md` change only when the task says to change that contract.
5. **No secrets in the repo.** No keys, tokens, account passwords or `.env` files. CI runs a secret scan.
6. **Keep teardown honest.** A new AWS resource goes into both `infra/rebuild.ps1` and `infra/teardown.ps1`.
7. **Only these checks**, from the repository root, both must pass before you hand back:

   ```
   ruff check --select E9,F63,F7,F82,F401,F811,F841 app glue lambdas ml sim reliability tests
   python -m pytest -q
   ```

   Do not install other tools or add dependencies unless the task says so.

## Hand-back

End with:

- what changed, by file, in a sentence each;
- the two check results;
- anything you could not check;
- a **hand-test list**: numbered steps a person runs to see the change work, with the expected result of each.

## Style

- Python 3.12, standard library first. Match the surrounding code; keep modules loadable by `tests/conftest.py`'s
  `load()`.
- Scripts in `infra/` are PowerShell 5.1 compatible: no `&&`, pass JSON to the AWS CLI with `file://`.
- Decisions that change how the system works get an ADR in `docs/adr/` (copy the format of `0001`).
