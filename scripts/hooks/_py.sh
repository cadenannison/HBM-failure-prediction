# Sourced by the git hooks: finds the repo's Python (venv first), works in Git Bash on Windows too.
panic_py() {
  root=$(git rev-parse --show-toplevel)
  for py in "$root/.venv/bin/python" "$root/.venv/Scripts/python.exe" python3 python; do
    if command -v "$py" >/dev/null 2>&1; then echo "$py"; return 0; fi
  done
  return 1
}
panic_agent_refuse() {
  if [ -n "$PANIC_AGENT" ] || [ -n "$CODEX_SANDBOX" ] || [ -n "$CODEX_SANDBOX_NETWORK_DISABLED" ] || [ -n "$CLAUDECODE" ]; then
    echo "PANIC: agents never $1. Leave the change in the working tree for a person to review." >&2
    exit 1
  fi
}
