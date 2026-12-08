@AGENTS.md

## Claude Code notes

- `.claude/settings.json` runs `scripts/agents/guard.sh` before every Bash call and edit, and
  `python scripts/check.py --fast` when you stop. A block from the guard is a rule, not an error to work around:
  read its message, do what it says, or stop and explain in the hand-back.
- Subagents in `.claude/agents/`: `explorer` (find code, read-only), `test-runner` (runs one test file and reports),
  `reviewer` (reviews the working-tree diff against AGENTS.md and `docs/contracts.md`, read-only). Use the reviewer
  before you hand back on anything larger than one file.
- Personal settings go in `.claude/settings.local.json` or `CLAUDE.local.md` (both git-ignored), never here.
