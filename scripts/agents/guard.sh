#!/bin/sh
# Runs scripts/agents/guard.py with the repo's Python. Used by Claude Code and Codex PreToolUse hooks.
# If no Python is found the call is blocked (exit 2), so a missing interpreter never turns the guard off.
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(CDPATH= cd -- "$here/../.." && pwd)
for py in "$root/.venv/bin/python" "$root/.venv/Scripts/python.exe" python3 python py; do
  if command -v "$py" >/dev/null 2>&1; then
    if [ "$py" = py ]; then exec py -3 "$here/guard.py" "$@"; fi
    exec "$py" "$here/guard.py" "$@"
  fi
done
echo "PANIC guard: no Python found (looked for .venv, python3, python, py), so the call is blocked." >&2
exit 2
