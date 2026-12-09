#!/usr/bin/env python3
"""PANIC team coordination: who owns what, who is working on what, and what changed.

Standard library only, so it runs the same on macOS, Windows and Linux, in a venv or not.
Run from anywhere inside the repo:

    python scripts/agents/coord.py board [--fetch]     every active claim, overlaps, open requests, recent logs
    python scripts/agents/coord.py claim --task "..." --paths "a,b/**" --stage develop [--agent claude]
                                                        write this branch's claim; run again to add paths
    python scripts/agents/coord.py who <path> [...]     owning lane and any claims on a path
    python scripts/agents/coord.py scope [--staged]     changed files this branch's claim does not cover
    python scripts/agents/coord.py review [--base origin/main]   lanes a diff touches: ping these owners
    python scripts/agents/coord.py testguard [--base origin/main] fail on removed tests or added skips
    python scripts/agents/coord.py log-path             where this branch's hand-back log goes
    python scripts/agents/coord.py lint                 format of coord files, AGENTS.md size and paths
    python scripts/agents/coord.py setup                point git at scripts/hooks (once per clone)

`setup` is for people: the agent guard blocks agents from running it. An agent writes its own claim with `claim`
once it knows what the work needs; the claim records `claimed_by: agent` or `claimed_by: person`.
Lane ownership is read from the Owners table in docs/contracts.md, the one place it is written.
"""
from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import os
import re
import subprocess
import sys
from pathlib import Path

CLAIMS = "coord/claims"
LOGS = "coord/log"
REQUESTS = "coord/requests"
ADRS = "docs/adr"
CONTRACTS = "docs/contracts.md"
STAGES = ("define", "data", "prepare", "design", "develop", "evaluate", "deploy", "monitor", "docs")
AGENTS = ("claude", "codex", "human")
CLAIM_KEYS = ("owner", "agent", "claimed_by", "branch", "stage", "issue", "started", "expires", "tests")
TEST_MODES = ("new-only", "add", "modify")
DEFAULT_DAYS = 2
AGENTS_MD_MAX_LINES = 200


# ---------------------------------------------------------------- git and paths

def repo_root(start: str | os.PathLike | None = None) -> Path:
    """Repo root for `start` (default: the current directory)."""
    out = _git(["rev-parse", "--show-toplevel"], cwd=start or os.getcwd(), check=False)
    if out is None or not out.strip():
        here = Path(__file__).resolve().parents[2]
        return here
    return Path(out.strip())


def _git(args: list[str], cwd: str | os.PathLike, check: bool = True) -> str | None:
    try:
        res = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if res.returncode != 0:
        if check:
            raise RuntimeError(f"git {' '.join(args)} failed: {res.stderr.strip()}")
        return None
    return res.stdout


def current_branch(root: Path) -> str:
    out = _git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=root, check=False)
    return (out or "").strip() or "HEAD"


def slug(branch: str) -> str:
    """caden/drills -> caden--drills (claim and log file names)."""
    return re.sub(r"[^A-Za-z0-9._-]+", "-", branch.replace("/", "--")).strip("-")


def rel(path: str, root: Path) -> str:
    """Repo-relative POSIX path, without resolving symlinks (the guard does that)."""
    p = Path(path)
    if not p.is_absolute():
        p = Path(os.getcwd()) / p
    try:
        r = os.path.relpath(os.path.normpath(str(p)), str(root))
    except ValueError:  # another drive on Windows
        return str(p).replace("\\", "/")
    return r.replace("\\", "/")


def matches(path: str, pattern: str) -> bool:
    """Path matches a claim or owner pattern: exact, a directory prefix (`dir/`), or a glob (`dir/**`, `*.ps1`)."""
    path = path.replace("\\", "/")
    if path.startswith("./"):
        path = path[2:]
    pattern = pattern.strip().replace("\\", "/")
    if pattern.startswith("./"):
        pattern = pattern[2:]
    if not pattern:
        return False
    if pattern.endswith("/**"):
        base = pattern[:-3]
        return path == base or path.startswith(base + "/")
    if pattern.endswith("/"):
        return path.startswith(pattern) or path == pattern[:-1]
    if any(ch in pattern for ch in "*?["):
        return fnmatch.fnmatchcase(path, pattern)
    return path == pattern


def specificity(pattern: str) -> int:
    return len(pattern.replace("**", "").replace("*", ""))


# ---------------------------------------------------------------- lanes (docs/contracts.md Owners table)

def lanes(root: Path) -> list[dict]:
    """[{lane, owner, key, patterns}] from the Owners table in docs/contracts.md."""
    f = root / CONTRACTS
    if not f.exists():
        return []
    rows, in_table = [], False
    for line in f.read_text(encoding="utf-8").splitlines():
        if line.strip().lower().startswith("## owners"):
            in_table = True
            continue
        if in_table and line.startswith("## "):
            break
        if not in_table or not line.startswith("|") or set(line.replace("|", "").strip()) <= set("-: "):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 3 or cells[0].lower() == "lane":
            continue
        patterns = [p for p in re.findall(r"`([^`]+)`", cells[2]) if "/" in p or "." in p or "*" in p]
        owner = cells[1]
        rows.append({"lane": cells[0], "owner": owner, "key": owner.split()[0].lower(), "patterns": patterns})
    return rows


def owner_of(path: str, table: list[dict]) -> dict | None:
    """The lane whose most specific pattern matches the path; None means nobody owns it."""
    best, best_len = None, -1
    for row in table:
        for pat in row["patterns"]:
            if matches(path, pat) and specificity(pat) > best_len:
                best, best_len = row, specificity(pat)
    return best


# ---------------------------------------------------------------- claims

def parse_claim(text: str, name: str = "") -> dict:
    claim: dict = {"name": name, "title": "", "paths": [], "cross_lane": [], "problems": []}
    section = None
    for raw in text.splitlines():
        line = raw.rstrip()
        if line.startswith("# "):
            claim["title"] = re.sub(r"^#\s*Claim:\s*", "", line).strip()
            continue
        m = re.match(r"^([a-z_]+):\s*(.*)$", line)
        if m and m.group(1) in (*CLAIM_KEYS, "paths", "cross_lane"):
            key, value = m.group(1), m.group(2).strip()
            if key in ("paths", "cross_lane"):
                section = key
                if value and value != "(none)":
                    claim[key].append(value)
            else:
                section = None
                claim[key] = value
            continue
        m = re.match(r"^\s*-\s+(.+)$", line)
        if m and section:
            item = m.group(1).strip().strip("`")
            if item and item != "(none)":
                claim[section].append(item)
    for key in ("owner", "agent", "branch", "stage", "started", "expires"):
        if not claim.get(key):
            claim["problems"].append(f"missing `{key}:`")
    if claim.get("agent") and claim["agent"] not in AGENTS:
        claim["problems"].append(f"agent must be one of {', '.join(AGENTS)}")
    if claim.get("stage") and claim["stage"] not in STAGES:
        claim["problems"].append(f"stage must be one of {', '.join(STAGES)}")
    if claim.get("tests", "new-only") not in TEST_MODES:
        claim["problems"].append(f"tests must be one of {', '.join(TEST_MODES)}")
    if not claim["paths"]:
        claim["problems"].append("no paths listed")
    for key in ("started", "expires"):
        if claim.get(key):
            try:
                dt.date.fromisoformat(claim[key])
            except ValueError:
                claim["problems"].append(f"`{key}:` is not a YYYY-MM-DD date")
    return claim


def claim_file(root: Path, branch: str | None = None) -> Path:
    return root / CLAIMS / f"{slug(branch or current_branch(root))}.md"


def own_claim(root: Path) -> dict | None:
    f = claim_file(root)
    if not f.exists():
        return None
    return parse_claim(f.read_text(encoding="utf-8"), f.name)


def expired(claim: dict, today: dt.date | None = None) -> bool:
    try:
        return dt.date.fromisoformat(claim.get("expires", "")) < (today or dt.date.today())
    except ValueError:
        return False


def _refs(root: Path) -> list[str]:
    out = _git(["for-each-ref", "--format=%(refname:short)", "refs/heads", "refs/remotes/origin"], cwd=root, check=False)
    return [r for r in (out or "").split() if r not in ("origin", "origin/HEAD")]


def _merged(root: Path, ref: str, base: str) -> bool:
    res = subprocess.run(["git", "merge-base", "--is-ancestor", ref, base], cwd=str(root), capture_output=True)
    return res.returncode == 0


def all_claims(root: Path) -> list[dict]:
    """Claims on this working tree plus every local and origin branch not yet merged into main.

    A claim on main itself is stale (its work merged) and is reported by `lint`, not counted here.
    """
    seen: dict[str, dict] = {}
    base = "origin/main" if _git(["rev-parse", "--verify", "-q", "origin/main"], cwd=root, check=False) else "main"
    for ref in _refs(root):
        if ref in ("main", "origin/main") or _merged(root, ref, base):
            continue
        listing = _git(["ls-tree", "--name-only", f"{ref}:{CLAIMS}"], cwd=root, check=False) or ""
        for name in listing.split():
            if not name.endswith(".md"):
                continue
            text = _git(["show", f"{ref}:{CLAIMS}/{name}"], cwd=root, check=False) or ""
            claim = parse_claim(text, name)
            claim["seen_on"] = ref
            # a claim belongs to the branch it names; prefer the copy on that branch
            if name not in seen or ref.endswith(claim.get("branch", "\0")):
                seen[name] = claim
    own = claim_file(root)
    if own.exists():  # this branch's claim as it is now, committed or not
        claim = parse_claim(own.read_text(encoding="utf-8"), own.name)
        claim["seen_on"] = "working tree"
        seen[own.name] = claim
    return [c for _, c in sorted(seen.items())]


def overlaps(a: dict, b: dict) -> list[str]:
    out = []
    for pa in a["paths"] + a["cross_lane"]:
        for pb in b["paths"] + b["cross_lane"]:
            if matches(pa, pb) or matches(pb, pa) or _glob_overlap(pa, pb):
                out.append(pa if specificity(pa) >= specificity(pb) else pb)
    return sorted(set(out))


def _glob_overlap(a: str, b: str) -> bool:
    """Two patterns could name the same file (cheap test: one's fixed prefix starts the other's)."""
    fa = re.split(r"[*?\[]", a)[0]
    fb = re.split(r"[*?\[]", b)[0]
    if not (any(c in a for c in "*?[") or any(c in b for c in "*?[")):
        return False
    return fa.startswith(fb) or fb.startswith(fa)


def covered(path: str, claim: dict | None, root: Path) -> bool:
    """A changed file is in scope: claimed, this branch's own log, or a new request or ADR file."""
    if claim and any(matches(path, p) for p in claim["paths"] + claim["cross_lane"]):
        return True
    if claim and matches(path, f"{CLAIMS}/{claim['name']}"):
        return True
    own = slug(current_branch(root))
    if fnmatch.fnmatchcase(path, f"{LOGS}/*{own}*.md"):
        return True
    for d in (REQUESTS, ADRS):
        if fnmatch.fnmatchcase(path, f"{d}/*.md") and not tracked(root, path):
            return True
    return False


def tracked(root: Path, path: str) -> bool:
    res = subprocess.run(["git", "ls-files", "--error-unmatch", path], cwd=str(root), capture_output=True)
    return res.returncode == 0


def changed_files(root: Path, staged: bool = False, base: str | None = None) -> list[str]:
    if staged:
        out = _git(["diff", "--cached", "--name-only", "--diff-filter=ACMRD"], cwd=root, check=False) or ""
        return sorted(set(out.split()))
    files = set()
    out = _git(["status", "--porcelain", "--untracked-files=all"], cwd=root, check=False) or ""
    for line in out.splitlines():
        name = line[3:]
        if " -> " in name:
            name = name.split(" -> ", 1)[1]
        files.add(name.strip().strip('"'))
    if base:
        mb = (_git(["merge-base", base, "HEAD"], cwd=root, check=False) or "").strip()
        if mb:
            files.update((_git(["diff", "--name-only", mb, "HEAD"], cwd=root, check=False) or "").split())
    return sorted(f for f in files if f)


# ---------------------------------------------------------------- commands

def cmd_claim(args, root: Path) -> int:
    """Write this branch's claim. Any path in any lane may be claimed; other lanes only get an FYI line.

    Run again on the same branch to add paths: they are merged into the existing claim. An agent (PANIC_AGENT
    set) is refused, and nothing is written, when another active claim covers one of the paths.
    """
    branch = current_branch(root)
    if branch in ("main", "master", "HEAD"):
        print("Make a branch or worktree first (git switch -c <you>/<task>); claims never live on main.")
        return 1
    by_agent = bool(os.environ.get("PANIC_AGENT"))
    paths = [p.strip() for p in args.paths.split(",") if p.strip()]
    table = lanes(root)
    me = args.owner or branch.split("/")[0].lower()
    f = claim_file(root, branch)
    existing = parse_claim(f.read_text(encoding="utf-8"), f.name) if f.exists() else None
    keep = existing is not None and not expired(existing) and existing.get("branch") == branch
    merged = (existing["paths"] if keep else []) + [p for p in paths if not keep or p not in existing["paths"]]
    today = dt.date.today()
    started = existing.get("started") if keep and existing.get("started") else today.isoformat()
    text = "\n".join([
        f"# Claim: {args.task}",
        "",
        f"owner: {me}",
        f"agent: {args.agent}",
        f"claimed_by: {'agent' if by_agent else 'person'}",
        f"branch: {branch}",
        f"stage: {args.stage}",
        f"issue: {args.issue or '(none)'}",
        f"started: {started}",
        f"expires: {(today + dt.timedelta(days=args.days)).isoformat()}",
        f"tests: {args.tests}",
        "paths:",
        *[f"- {p}" for p in merged],
        "",
    ])
    mine = parse_claim(text, f.name)
    problems = 0
    for other in all_claims(root):
        if other["name"] == f.name or expired(other):
            continue
        hit = overlaps(mine, other)
        if hit:
            problems += 1
            print(f"OVERLAP with {other.get('owner')} on {other.get('branch')} ({other.get('title')}, "
                  f"claim {other['name']}): {', '.join(hit)}")
    if problems and by_agent:
        print("Not written: another active claim covers those paths. Stop and tell your person which claim it is.")
        return 1
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")
    print(f"Wrote {rel(str(f), root)}")
    for p in paths:
        row = owner_of(p.rstrip("*").rstrip("/") or p, table)
        if row and row["key"] not in (me, "team"):
            print(f"FYI: {p} is {row['owner']}'s ({row['lane']}). Say so in the hand-back and the PR.")
    print("Next: a person commits and pushes this claim file on its own (`claim: <task>`) so the board shows it.")
    return 1 if problems else 0


def cmd_board(args, root: Path) -> int:
    if args.fetch:
        _git(["fetch", "--quiet", "--prune", "origin"], cwd=root, check=False)
    claims = all_claims(root)
    today = dt.date.today()
    print(f"## PANIC board, {today.isoformat()}\n")
    print("### Active claims\n")
    if not claims:
        print("None.\n")
    else:
        print("| Owner | Agent | Claimed by | Branch | Stage | Task | Paths | Expires |")
        print("|---|---|---|---|---|---|---|---|")
        for c in claims:
            flag = " (EXPIRED)" if expired(c, today) else ""
            print(f"| {c.get('owner','?')} | {c.get('agent','?')} | {c.get('claimed_by','?')} | {c.get('branch','?')} | {c.get('stage','?')} | "
                  f"{c.get('title','')} | {', '.join(c['paths'] + c['cross_lane'])} | {c.get('expires','?')}{flag} |")
        print()
    clashes = []
    for i, a in enumerate(claims):
        for b in claims[i + 1:]:
            hit = overlaps(a, b)
            if hit:
                clashes.append(f"- {a.get('branch')} and {b.get('branch')}: {', '.join(hit)}")
    print("### Overlaps\n")
    print("\n".join(clashes) if clashes else "None.")
    print("\n### Open requests between lanes\n")
    reqs = []
    for f in sorted((root / REQUESTS).glob("*.md")) if (root / REQUESTS).is_dir() else []:
        text = f.read_text(encoding="utf-8")
        status = (re.search(r"^status:\s*(\S+)", text, re.M) or [None, "open"])[1]
        due = (re.search(r"^due:\s*(.+)$", text, re.M) or [None, "?"])[1]
        if status in ("open", "accepted"):
            title = (re.search(r"^#\s*(.+)$", text, re.M) or [None, f.stem])[1]
            reqs.append(f"- {f.stem}: {title} (status {status}, due {due})")
    print("\n".join(reqs) if reqs else "None.")
    print("\n### Latest hand-backs\n")
    logs = sorted((root / LOGS).glob("*.md"), reverse=True)[:8] if (root / LOGS).is_dir() else []
    for f in logs:
        first = next((ln[2:] for ln in f.read_text(encoding="utf-8").splitlines() if ln.startswith("# ")), f.stem)
        print(f"- {f.stem}: {first}")
    if not logs:
        print("None.")
    return 0


def cmd_who(args, root: Path) -> int:
    table, claims = lanes(root), all_claims(root)
    for p in args.paths:
        r = rel(p, root) if os.path.exists(p) else p
        row = owner_of(r, table)
        owner = f"{row['owner']} ({row['lane']})" if row else "nobody (shared: claim it first)"
        holders = [f"{c.get('owner')} on {c.get('branch')}" for c in claims
                   if any(matches(r, x) for x in c["paths"] + c["cross_lane"])]
        print(f"{r}: owned by {owner}; claimed by {', '.join(holders) or 'nobody'}")
    return 0


def cmd_scope(args, root: Path) -> int:
    claim = own_claim(root)
    files = changed_files(root, staged=args.staged)
    outside = [f for f in files if not covered(f, claim, root)]
    if not claim:
        print(f"No claim for branch {current_branch(root)}: write one with `coord.py claim` (people only).")
        return 1 if files else 0
    if outside:
        print("Changed but not in this branch's claim:")
        for f in outside:
            print(f"  {f}")
        print("Either undo them, or add them to the claim (`coord.py board`, then `coord.py claim ...` again) and"
              " list them in the hand-back.")
        return 1
    print(f"scope ok: {len(files)} changed file(s), all inside the claim for {claim.get('branch')}")
    return 0


def cmd_review(args, root: Path) -> int:
    table = lanes(root)
    files = changed_files(root, base=args.base)
    touched: dict[str, list[str]] = {}
    for f in files:
        row = owner_of(f, table)
        touched.setdefault(f"{row['owner']} ({row['lane']})" if row else "shared / unowned", []).append(f)
    for who, fs in sorted(touched.items()):
        print(f"{who}: {len(fs)} file(s): {', '.join(fs[:8])}{' ...' if len(fs) > 8 else ''}")
    if CONTRACTS in files:
        print(f"{CONTRACTS} changed: tell the lanes that use the contract, and add a line to"
              " sources/02-final-project/decisions-log.md.")
    owners = [k for k in touched if not k.startswith("shared")]
    if owners:
        print(f"Ping these owners in the team chat before merging: {', '.join(sorted(owners))}."
              " Any teammate may review.")
    return 0


TEST_FILE = re.compile(r"(^|/)tests/|(^|/)test_[^/]*\.py$|_test\.py$")
SKIP = re.compile(r"^\+.*(pytest\.mark\.(skip|xfail)|pytest\.skip\(|pytest\.importorskip\(|@unittest\.skip)")
REMOVED_TEST = re.compile(r"^-\s*(async\s+)?def\s+test_\w*")


def cmd_testguard(args, root: Path) -> int:
    if os.environ.get("PANIC_TESTS_CHANGED_OK") == "1":
        print("testguard: skipped (tests-modified label or PANIC_TESTS_CHANGED_OK=1)")
        return 0
    mb = (_git(["merge-base", args.base, "HEAD"], cwd=root, check=False) or "").strip()
    if not mb:
        print(f"testguard: cannot find a merge base with {args.base}; fetch it first")
        return 1
    diff = _git(["diff", "-U0", mb, "--", "tests"], cwd=root, check=False) or ""
    added_defs = set(re.findall(r"^\+\s*(?:async\s+)?def\s+(test_\w*)", diff, re.M))
    bad, current = [], ""
    for line in diff.splitlines():
        if line.startswith("+++ ") or line.startswith("--- "):
            current = line[6:] if line.startswith("+++ b/") else current
            continue
        if SKIP.search(line):
            bad.append(f"{current}: adds a skip or xfail: {line[1:].strip()}")
        m = REMOVED_TEST.search(line)
        if m:
            name = m.group(0).split("def", 1)[1].strip()
            if name not in added_defs:
                bad.append(f"{current}: removes {name}")
    if bad:
        print("testguard: this branch weakens tests:")
        print("\n".join(f"  {b}" for b in bad))
        print("If that is intended, a person adds the `tests-modified` label to the pull request.")
        return 1
    print("testguard: no removed tests and no new skips")
    return 0


def cmd_log_path(args, root: Path) -> int:
    print(f"{LOGS}/{dt.date.today().isoformat()}-{slug(current_branch(root))}.md")
    return 0


def cmd_lint(args, root: Path) -> int:
    problems: list[str] = []
    warnings: list[str] = []
    d = root / CLAIMS
    on_main = set()
    for base in ("origin/main", "main"):
        if _git(["rev-parse", "--verify", "-q", base], cwd=root, check=False):
            on_main = set((_git(["ls-tree", "--name-only", f"{base}:{CLAIMS}"], cwd=root, check=False) or "").split())
            break
    for f in sorted(d.glob("*.md")) if d.is_dir() else []:
        c = parse_claim(f.read_text(encoding="utf-8"), f.name)
        problems += [f"{CLAIMS}/{f.name}: {p}" for p in c["problems"]]
        if c.get("branch") and f.name != f"{slug(c['branch'])}.md":
            problems.append(f"{CLAIMS}/{f.name}: file name should be {slug(c['branch'])}.md")
        if f.name in on_main:
            warnings.append(f"{CLAIMS}/{f.name} is on main: its work merged, so a person deletes it")
    for f in sorted((root / LOGS).glob("*.md")) if (root / LOGS).is_dir() else []:
        if not re.match(r"^\d{4}-\d{2}-\d{2}-.+\.md$", f.name):
            problems.append(f"{LOGS}/{f.name}: name must start with YYYY-MM-DD-")
        text = f.read_text(encoding="utf-8")
        for need in ("## Changed", "## Checks", "## Hand-test"):
            if need not in text:
                problems.append(f"{LOGS}/{f.name}: missing section '{need}'")
    for f in sorted((root / REQUESTS).glob("*.md")) if (root / REQUESTS).is_dir() else []:
        text = f.read_text(encoding="utf-8")
        if not re.search(r"^status:\s*(open|accepted|done|declined)\s*$", text, re.M):
            problems.append(f"{REQUESTS}/{f.name}: needs `status: open|accepted|done|declined`")
        if not re.match(r"^[a-z]+-to-[a-z]+--.+\.md$", f.name):
            problems.append(f"{REQUESTS}/{f.name}: name must be <from>-to-<to>--<slug>.md")
    for f in sorted((root / ADRS).glob("*.md")) if (root / ADRS).is_dir() else []:
        if f.name.lower() == "template.md":
            continue
        if not re.search(r"^-?\s*Status:\s*\S+", f.read_text(encoding="utf-8"), re.M | re.I):
            problems.append(f"{ADRS}/{f.name}: needs a Status line")
    agents = root / "AGENTS.md"
    if agents.exists():
        lines = agents.read_text(encoding="utf-8").splitlines()
        if len(lines) > AGENTS_MD_MAX_LINES:
            problems.append(f"AGENTS.md has {len(lines)} lines (max {AGENTS_MD_MAX_LINES})")
        for p in sorted(set(re.findall(r"`([A-Za-z0-9_.-]+/[A-Za-z0-9_./-]*)`", "\n".join(lines)))):
            if any(ch in p for ch in "*<") or p.startswith(("http", ".agent-allow/")):
                continue
            if not (root / p.split(" ")[0]).exists():
                problems.append(f"AGENTS.md names a missing path: {p}")
    table = lanes(root)
    if not table:
        problems.append(f"{CONTRACTS}: no Owners table found")
    for row in table:
        for pat in row["patterns"]:
            if not any(ch in pat for ch in "*?[") and not (root / pat.rstrip("/")).exists():
                problems.append(f"{CONTRACTS} Owners: {row['owner']} owns `{pat}`, which does not exist")
    for w in warnings:
        print(f"coord lint warning: {w}")
    if problems:
        print("coord lint:")
        print("\n".join(f"  {p}" for p in problems))
        return 1
    print("coord lint: ok")
    return 0


def cmd_setup(args, root: Path) -> int:
    _git(["config", "core.hooksPath", "scripts/hooks"], cwd=root)
    for name in ("pre-commit", "pre-push"):
        f = root / "scripts" / "hooks" / name
        if f.exists():
            f.chmod(f.stat().st_mode | 0o111)
    print("git hooks on (core.hooksPath=scripts/hooks). Run this once in every clone and worktree's main clone.")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="coord.py", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("claim", help="(people) claim paths for this branch")
    c.add_argument("--task", required=True)
    c.add_argument("--paths", required=True, help="comma-separated paths or globs, e.g. 'infra/12-drills.ps1,docs/evidence/**'")
    c.add_argument("--stage", required=True, choices=STAGES)
    c.add_argument("--agent", default="claude", choices=AGENTS)
    c.add_argument("--owner", help="lane key (default: first part of the branch name)")
    c.add_argument("--issue", help="GitHub issue number")
    c.add_argument("--days", type=int, default=DEFAULT_DAYS)
    c.add_argument("--tests", default="new-only", choices=TEST_MODES,
                   help="new-only: new test files only; add: append to listed test files; modify: a person allows changes")
    b = sub.add_parser("board")
    b.add_argument("--fetch", action="store_true", help="git fetch origin first (read-only for your files)")
    w = sub.add_parser("who")
    w.add_argument("paths", nargs="+")
    s = sub.add_parser("scope")
    s.add_argument("--staged", action="store_true")
    r = sub.add_parser("review")
    r.add_argument("--base", default="origin/main")
    t = sub.add_parser("testguard")
    t.add_argument("--base", default="origin/main")
    sub.add_parser("log-path")
    sub.add_parser("lint")
    sub.add_parser("setup")
    args = p.parse_args(argv)
    root = repo_root()
    return {
        "claim": cmd_claim, "board": cmd_board, "who": cmd_who, "scope": cmd_scope, "review": cmd_review,
        "testguard": cmd_testguard, "log-path": cmd_log_path, "lint": cmd_lint, "setup": cmd_setup,
    }[args.cmd](args, root)


if __name__ == "__main__":
    sys.exit(main())
