#!/usr/bin/env python3
"""Stop hook: before an agent hands back, run `scripts/check.py --fast`.

Claude Code and Codex both read exit 2 (reason on stderr) as "keep working". To avoid a loop it
blocks at most 3 times per session, and never when the hook says it is already re-running.
Nothing is printed to stdout, because Codex expects JSON there for Stop hooks.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAX_BLOCKS = 3


def main(argv: list[str]) -> int:
    agent = argv[1] if len(argv) > 1 else "claude"
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        payload = {}
    res = subprocess.run([sys.executable, str(ROOT / "scripts" / "check.py"), "--fast"], cwd=str(ROOT),
                         capture_output=True, text=True, env={**os.environ, "PANIC_AGENT": agent})
    if res.returncode == 0:
        return 0
    tail = "\n".join((res.stdout + res.stderr).strip().splitlines()[-25:])
    if payload.get("stop_hook_active"):
        print(f"PANIC fast checks failed:\n{tail}", file=sys.stderr)
        return 0
    counter = ROOT / ".git" / "panic-stop-blocks.json"
    try:
        counts = json.loads(counter.read_text()) if counter.exists() else {}
    except (OSError, json.JSONDecodeError):
        counts = {}
    sid = str(payload.get("session_id", "unknown"))
    counts[sid] = counts.get(sid, 0) + 1
    try:
        counter.write_text(json.dumps(dict(list(counts.items())[-20:])))
    except OSError:
        pass
    if counts[sid] > MAX_BLOCKS:
        print(f"PANIC fast checks still fail after {MAX_BLOCKS} tries; say so in the hand-back:\n{tail}",
              file=sys.stderr)
        return 0
    print("Before handing back, fix these (from python scripts/check.py --fast), or say in the hand-back why"
          f" you cannot:\n{tail}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
