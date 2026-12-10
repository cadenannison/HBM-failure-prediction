#!/usr/bin/env python3
"""The one check command for people, agents and CI. Same on macOS, Windows and Linux.

    python scripts/check.py            lint, every test, coordination checks (what CI runs)
    python scripts/check.py --fast     lint and coordination checks only (the agents' stop gate)
    python scripts/check.py --base origin/main   also fail on removed tests or new skips (pull requests)

Exit 0 only when every step passes. Steps that need a tool which is not installed fail with the
install line, except bandit, which is skipped locally and always runs in CI.
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LINT_PATHS = ["app", "glue", "lambdas", "ml", "monitoring", "sim", "reliability", "tests", "scripts"]
RUFF_RULES = "E9,F63,F7,F82,F401,F811,F841"
BANDIT_PATHS = ["app", "glue", "lambdas", "ml", "monitoring", "sim", "reliability"]


def run(name: str, cmd: list[str], env: dict | None = None) -> bool:
    print(f"== {name}: {' '.join(cmd)}", flush=True)
    res = subprocess.run(cmd, cwd=str(ROOT), env={**os.environ, **(env or {})})
    ok = res.returncode == 0
    print(f"== {name}: {'ok' if ok else 'FAILED'}\n", flush=True)
    return ok


def have(module: str) -> bool:
    return importlib.util.find_spec(module) is not None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--fast", action="store_true", help="skip the test suite")
    ap.add_argument("--base", help="compare tests against this ref (pull requests)")
    args = ap.parse_args(argv)
    py = sys.executable
    coord = str(ROOT / "scripts" / "agents" / "coord.py")
    agent = os.environ.get("PANIC_AGENT", "")
    results: list[tuple[str, bool]] = []

    if have("ruff"):
        paths = [p for p in LINT_PATHS if (ROOT / p).exists()]
        results.append(("lint", run("lint", [py, "-m", "ruff", "check", "--select", RUFF_RULES, *paths])))
    else:
        print("== lint: ruff is not installed. Run: python -m pip install -r requirements-dev.txt\n")
        results.append(("lint", False))

    results.append(("coord lint", run("coord lint", [py, coord, "lint"])))

    scope_ok = run("scope", [py, coord, "scope"])
    if not scope_ok and not agent:
        print("== scope: people may change files outside a claim; this is a warning for you.\n")
        scope_ok = True
    results.append(("scope", scope_ok))

    if args.base:
        results.append(("testguard", run("testguard", [py, coord, "testguard", "--base", args.base])))

    if not args.fast:
        if have("pytest"):
            results.append(("tests", run("tests", [py, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
                                         env={"PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"})))
        else:
            print("== tests: pytest is not installed. Run: python -m pip install -r requirements-dev.txt\n")
            results.append(("tests", False))
        if have("bandit"):
            results.append(("security lint", run("security lint", [py, "-m", "bandit", "-q", "-r", *BANDIT_PATHS,
                                                                    "-lll", "--skip", "B324"])))
        else:
            print("== security lint: bandit not installed, skipped here (CI runs it)\n")

    print("Summary: " + ", ".join(f"{n} {'ok' if ok else 'FAILED'}" for n, ok in results))
    return 0 if all(ok for _, ok in results) else 1


if __name__ == "__main__":
    sys.exit(main())
