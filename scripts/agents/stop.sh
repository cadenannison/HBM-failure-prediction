#!/bin/sh
# Stop hook: runs the fast checks before an agent hands back. Same Python lookup as guard.sh.
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(CDPATH= cd -- "$here/../.." && pwd)
for py in "$root/.venv/bin/python" "$root/.venv/Scripts/python.exe" python3 python py; do
  if command -v "$py" >/dev/null 2>&1; then
    if [ "$py" = py ]; then exec py -3 "$here/stop_gate.py" "$@"; fi
    exec "$py" "$here/stop_gate.py" "$@"
  fi
done
echo "PANIC stop gate: no Python found; run python scripts/check.py --fast by hand." >&2
exit 0
