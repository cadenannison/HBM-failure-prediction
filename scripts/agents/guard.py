#!/usr/bin/env python3
"""PANIC agent guard: one PreToolUse hook for Claude Code and Codex.

Reads the hook's JSON on stdin. Exit 0 lets the tool call run; exit 2 blocks it and the
message on stderr goes back to the agent so it can change course.

    sh scripts/agents/guard.sh claude      (Claude Code: Bash, Edit, Write, MultiEdit, NotebookEdit)
    sh scripts/agents/guard.sh codex       (Codex: Bash / shell and apply_patch)

What it enforces, in one place for both agents (details in coord/README.md):
- shell: no git writes, no hook bypass, no GitHub writes, no live AWS, no infra/*.ps1, no `coord.py setup`,
  no commands built from variables, no writes to protected files, no reading .env;
- edits: only inside this branch's claim (coord/claims/), never on main, protected tooling and contracts need a
  person's opt-in file in .agent-allow/, and tracked tests follow the claim's `tests:` mode;
- claims: an agent writes its own branch's claim (`coord.py claim`, or a direct edit of that one file) after
  `coord.py board` shows no overlap. It never edits another branch's claim and never deletes one.

Fails closed: if the guard itself errors, the tool call is blocked.
Standard library only.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import coord  # noqa: E402

BASH_TOOLS = {"bash", "shell", "local_shell", "exec_command", "container.exec", "unified_exec"}
EDIT_TOOLS = {"edit", "write", "multiedit", "notebookedit"}
PATCH_TOOLS = {"apply_patch"}

# Paths agents never change, even with an opt-in file.
NEVER = [
    ".git/**", ".env", ".env.*", "*.pem", "*.key", "**/.env", "**/.env.*",
    "sources/01-course-material/**", "sources/03-dataset/**",
    "coord/claims/**", ".agent-allow/**", ".claude/settings.local.json",
]
NEVER_EXCEPT = [".env.example", "**/.env.example"]
# Agent tooling and team-wide config: a person creates .agent-allow/tooling to let an agent change these.
TOOLING = [
    "AGENTS.md", "CLAUDE.md", ".claude/**", ".codex/**", "scripts/agents/**", "scripts/hooks/**",
    "scripts/check.py", ".github/**", ".gitattributes", ".gitignore", "coord/README.md", "coord/templates/**",
]
CONTRACT_FILES = ["docs/contracts.md"]  # .agent-allow/contracts
DEPS = ["requirements*.txt", "**/requirements*.txt", "pyproject.toml"]  # .agent-allow/deps
# Files any agent may create (logs, lane requests, ADRs). Existing request files may also be edited.
FREE_NEW = ["coord/log/*.md", "coord/requests/*.md", "docs/adr/*.md"]
FREE_EDIT = ["coord/requests/*.md"]

SAFE_GIT = {
    "status", "diff", "log", "show", "blame", "grep", "ls-files", "ls-tree", "rev-parse", "cat-file",
    "for-each-ref", "merge-base", "fetch", "describe", "shortlog", "show-ref", "name-rev", "rev-list",
    "whatchanged", "count-objects", "check-ignore", "var", "help", "version", "--version",
}
GIT_WRITES = ("commit", "push", "merge", "rebase", "reset", "tag", "checkout", "switch", "restore", "clean", "am",
              "cherry-pick", "revert", "stash", "filter-branch", "filter-repo", "update-ref", "branch", "add", "rm",
              "mv", "apply", "pull", "worktree", "remote", "config", "notes", "gc", "prune", "replace", "submodule")
GH_READ = {("pr", "view"), ("pr", "list"), ("pr", "diff"), ("pr", "checks"), ("pr", "status"), ("issue", "view"),
           ("issue", "list"), ("issue", "status"), ("run", "view"), ("run", "list"), ("repo", "view"),
           ("search", "issues"), ("search", "prs"), ("search", "code")}
BRANCH_LIST = {"-a", "-r", "-v", "-vv", "-l", "--list", "--all", "--remotes", "--show-current", "--merged",
               "--no-merged", "--contains", "--no-contains", "--sort", "--format", "--points-at"}
BRANCH_WRITE = {"-d", "-D", "-m", "-M", "-c", "-C", "-f", "-u", "--delete", "--move", "--copy", "--force",
                "--set-upstream-to", "--unset-upstream", "--edit-description", "--track"}
AWS_READ_VERBS = re.compile(r"^(describe|get|list|head)-|^(ls|wait)$")
WRAPPERS = {"sudo", "env", "command", "builtin", "time", "nohup", "nice", "timeout", "stdbuf", "xargs", "exec",
            "doas", "caffeinate", "watch"}
SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "fish", "busybox"}
INTERPRETERS = {"python", "python3", "py", "node", "perl", "ruby", "deno", "bun"}
WRITERS = {"tee", "cp", "mv", "rm", "rmdir", "touch", "ln", "chmod", "chown", "truncate", "install", "rsync",
           "mkdir", "unlink", "shred", "patch"}
READERS = {"cat", "less", "more", "head", "tail", "bat", "nl", "od", "xxd", "strings", "grep", "rg", "awk", "sed",
           "cut", "sort", "source", ".", "type", "get-content", "gc"}
INLINE_GIT = re.compile(
    r"""(\bgit\s+(-[^\s]+\s+)*(commit|push|merge|rebase|reset|tag|checkout|switch|restore|clean|cherry-pick|revert|"""
    r"""filter-branch|update-ref|am|pull|stash|config\s+--global)\b)|"""
    r"""(['"]git['"]\s*,\s*(['"]-[^'"]*['"]\s*,\s*)*['"](commit|push|merge|rebase|reset|tag|checkout|switch|restore|"""
    r"""clean|cherry-pick|revert|update-ref|am|pull|stash)['"])""")
INLINE_AWS = re.compile(r"""(\baws\s+\w)|(['"]aws['"]\s*,)|\bboto3\.(client|resource|Session)\(""")


class Blocked(Exception):
    pass


# ---------------------------------------------------------------- helpers

def root_dir(cwd: str | None) -> Path:
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env and Path(env).is_dir():
        return Path(env).resolve()
    return coord.repo_root(cwd or os.getcwd()).resolve()


def allowed(root: Path, name: str) -> bool:
    return (root / ".agent-allow" / name).exists()


def any_match(path: str, patterns: list[str]) -> bool:
    for pat in patterns:
        if coord.matches(path, pat):
            return True
        if pat.startswith("**/") and coord.matches(path.rsplit("/", 1)[-1], pat[3:]):
            return True
        if "/" not in pat and any(ch in pat for ch in "*?[") and coord.matches(path.rsplit("/", 1)[-1], pat):
            return True
    return False


def repo_path(raw: str, cwd: str, root: Path) -> str | None:
    """Repo-relative POSIX path for a file an agent wants to touch; None when outside the repo."""
    p = Path(os.path.expanduser(raw))
    if not p.is_absolute():
        p = Path(cwd) / p
    real = Path(os.path.realpath(str(p)))
    try:
        return real.relative_to(root).as_posix()
    except ValueError:
        pass
    try:  # also accept the unresolved path (repo reached through a symlink)
        return Path(os.path.normpath(str(p))).relative_to(root).as_posix()
    except ValueError:
        return None


def outside_ok(raw: str, cwd: str) -> bool:
    p = Path(os.path.realpath(str(Path(cwd) / os.path.expanduser(raw))))
    tmp = Path(os.path.realpath(tempfile.gettempdir()))
    if os.name == "nt" and raw.startswith("/tmp/"):
        slash_tmp = Path(os.path.realpath(str(Path(cwd) / "/tmp")))
        return slash_tmp in p.parents
    return p == tmp or tmp in p.parents or str(p).startswith(("/tmp/", "/private/tmp/", "/var/folders/"))


# ---------------------------------------------------------------- edit policy

def check_claim_edit(root: Path, p: str, kind: str, change: dict | None) -> None:
    """An agent may write only its own branch's claim, and only when no other active claim overlaps it."""
    branch = coord.current_branch(root)
    if branch in ("main", "master", "HEAD"):
        raise Blocked(f"You are on {branch}. Claims never live on main; a person makes a branch first.")
    own = f"{coord.CLAIMS}/{coord.slug(branch)}.md"
    if p != own:
        raise Blocked(f"{p} is not this branch's claim. Agents write only their own claim ({own}) and never edit"
                      " another branch's claim.")
    if kind == "delete":
        raise Blocked("Agents never delete a claim. A person removes it in the last commit before merging.")
    f = root / p
    old = f.read_text(encoding="utf-8") if f.exists() else ""
    if old and coord.parse_claim(old).get("branch") != branch:
        raise Blocked(f"{p} names another branch in its `branch:` line. Agents do not edit it.")
    change = change or {}
    if "old" in change and "new" in change:
        if change["old"] not in old:
            return  # the edit tool will fail on its own
        text = old.replace(change["old"], change["new"], 1)
    elif "new" in change:
        text = change["new"]
    else:
        raise Blocked(f"Write the claim with `python scripts/agents/coord.py claim ...` (it checks the board for"
                      f" overlaps), not with {kind} on {p}.")
    claim = coord.parse_claim(text, f.name)
    if claim.get("branch") != branch:
        raise Blocked(f"The claim must say `branch: {branch}`. Prefer `python scripts/agents/coord.py claim ...`.")
    if claim["problems"]:
        raise Blocked(f"The claim is not valid ({'; '.join(claim['problems'])}). Prefer"
                      " `python scripts/agents/coord.py claim ...`.")
    for other in coord.all_claims(root):
        if other["name"] == f.name or coord.expired(other):
            continue
        hit = coord.overlaps(claim, other)
        if hit:
            raise Blocked(f"This claim overlaps {other.get('owner')}'s claim on {other.get('branch')}"
                          f" ({other.get('title')}, {other['name']}): {', '.join(hit)}. Stop and tell your person"
                          " which claim it is.")


def check_path(root: Path, rel_path: str, kind: str, change: dict | None = None) -> None:
    """kind: 'edit' (file exists or not, read from disk), 'add', 'delete'. change: {'old', 'new', 'minus'} for tests."""
    p = rel_path
    exists = (root / p).exists()
    if coord.matches(p, "coord/claims/*.md"):
        check_claim_edit(root, p, kind, change)
        return
    if any_match(p, NEVER) and not any_match(p, NEVER_EXCEPT):
        raise Blocked(f"{p} is never changed by an agent (git internals, secrets, course material, dataset, claims or"
                      " opt-in files). Describe the change in your hand-back instead.")
    if any_match(p, TOOLING):
        if allowed(root, "tooling"):
            return
        raise Blocked(f"{p} is shared agent tooling or team config. A person must create .agent-allow/tooling to let"
                      " an agent change it. Stop and describe the change in your hand-back.")
    if any_match(p, CONTRACT_FILES):
        if not allowed(root, "contracts"):
            raise Blocked(f"{p} is the contract file: changing it breaks other lanes. A person must create"
                          " .agent-allow/contracts first, and tell the lanes that use the contract.")
    if any_match(p, DEPS) and not allowed(root, "deps"):
        raise Blocked(f"{p} changes dependencies. A person must create .agent-allow/deps first.")
    if (not exists and kind != "delete" and any_match(p, FREE_NEW)) or (exists and any_match(p, FREE_EDIT)):
        return
    branch = coord.current_branch(root)
    if branch in ("main", "master", "HEAD"):
        raise Blocked(f"You are on {branch}. Agents never change files on main. A person makes a branch or worktree"
                      " (git switch -c <lane>/<task>) first, then the agent claims its files.")
    own_log = coord.slug(branch)
    if coord.matches(p, "coord/log/*.md") and own_log in p:
        return
    claim = coord.own_claim(root)
    if claim is None:
        raise Blocked(f"Branch {branch} has no claim in coord/claims/ yet. Run `python scripts/agents/coord.py board`"
                      " to see who claimed what; if no active claim overlaps the files you need, run"
                      " `python scripts/agents/coord.py claim --task ... --stage ... --paths ...`, then edit.")
    if coord.expired(claim):
        raise Blocked(f"The claim for {branch} expired on {claim.get('expires')}. Run `coord.py board`, then"
                      " `coord.py claim ...` again to renew it before you continue.")
    is_test = bool(coord.TEST_FILE.search(p))
    tracked = exists and coord.tracked(root, p)
    if is_test and not tracked and kind != "delete" and p.startswith("tests/"):
        return  # new test files are always welcome
    if not any(coord.matches(p, x) for x in claim["paths"] + claim["cross_lane"]):
        table = coord.lanes(root)
        row = coord.owner_of(p, table)
        who = f"{row['owner']}'s lane ({row['lane']})" if row else "no lane (shared)"
        raise Blocked(f"{p} is outside this branch's claim ({claim.get('title')}); it is in {who}. If the task needs it,"
                      " run `coord.py board`: if no other claim overlaps, add the path with `coord.py claim ...` and"
                      " list it under 'Touched other lanes' in your hand-back, or ask your person to add the path to"
                      " the claim. Do not edit it before it is claimed.")
    if is_test and tracked:
        mode = claim.get("tests", "new-only")
        if kind == "delete":
            raise Blocked(f"Deleting {p} removes tests. Agents never delete tracked tests.")
        if mode == "modify" and allowed(root, "tests"):
            return
        if mode == "add" and change is not None and _only_adds(root, p, change):
            return
        if mode == "modify":
            raise Blocked(f"The claim lets tests change, but a person must also create .agent-allow/tests for {p}.")
        raise Blocked(f"{p} is an existing test file and this claim's tests mode is `{mode}`. Add new tests in a new"
                      " file under tests/, or only append to this file when the mode is `add`. Never weaken a test to"
                      " make code pass.")


def _only_adds(root: Path, p: str, change: dict) -> bool:
    if "minus" in change:
        return change["minus"] == 0
    old, new = change.get("old"), change.get("new")
    if old is not None and new is not None:  # Edit: old text must survive inside the new text
        return bool(old) and old in new
    if new is not None:  # Write: every existing line must survive, in order
        try:
            before = (root / p).read_text(encoding="utf-8").splitlines()
        except OSError:
            return False
        it = iter(new.splitlines())
        return all(any(line == other for other in it) for line in before)
    return False


def edits_from_claude(tool: str, ti: dict, cwd: str) -> list[tuple[str, str, dict | None]]:
    raw = ti.get("file_path") or ti.get("notebook_path") or ti.get("path") or ""
    if not raw:
        raise Blocked("Edit without a file path.")
    if tool == "write":
        return [(raw, "edit", {"new": ti.get("content", "")})]
    if tool == "edit":
        return [(raw, "edit", {"old": ti.get("old_string", ""), "new": ti.get("new_string", "")})]
    if tool == "multiedit":
        out = [(raw, "edit", {"old": e.get("old_string", ""), "new": e.get("new_string", "")})
               for e in ti.get("edits") or []]
        return out or [(raw, "edit", None)]
    return [(raw, "edit", None)]  # NotebookEdit


def edits_from_patch(text: str) -> list[tuple[str, str, dict | None]]:
    out, current, minus = [], None, 0
    rows: list[list] = []
    for line in text.splitlines():
        m = re.match(r"^\*\*\* (Add|Update|Delete) File:\s*(.+?)\s*$", line)
        if m:
            current = [m.group(2), {"Add": "add", "Update": "edit", "Delete": "delete"}[m.group(1)], 0]
            rows.append(current)
            continue
        m = re.match(r"^\*\*\* Move to:\s*(.+?)\s*$", line)
        if m and current:
            rows.append([m.group(1), "add", 0])
            current[1] = "delete"
            continue
        if current and line.startswith("-") and not line.startswith("---"):
            current[2] += 1
    for path, kind, minus in rows:
        out.append((path, kind, {"minus": minus}))
    if not out:
        raise Blocked("apply_patch with no file headers; use the standard *** Update File: format.")
    return out


def check_edits(root: Path, edits: list[tuple[str, str, dict | None]], cwd: str) -> None:
    for raw, kind, change in edits:
        p = repo_path(raw, cwd, root)
        if p is None:
            if outside_ok(raw, cwd):
                continue
            raise Blocked(f"{raw} is outside the repository. Agents only write inside the repo or the temp folder.")
        if p.startswith("../"):
            raise Blocked(f"{raw} is outside the repository.")
        check_path(root, p, kind, change)


# ---------------------------------------------------------------- shell policy

def split_segments(cmd: str) -> list[str]:
    """Split a shell line on ; && || | & and newlines, outside quotes. Pulls out $(...) and `...` bodies too."""
    subs = re.findall(r"\$\(([^()]*(?:\([^()]*\)[^()]*)*)\)", cmd) + re.findall(r"`([^`]*)`", cmd)
    segs, buf, quote, i = [], [], None, 0
    while i < len(cmd):
        ch = cmd[i]
        if quote:
            buf.append(ch)
            if ch == "\\" and quote == '"' and i + 1 < len(cmd):
                buf.append(cmd[i + 1])
                i += 1
            elif ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
            buf.append(ch)
        elif ch == "\\" and i + 1 < len(cmd):
            buf.append(cmd[i:i + 2])
            i += 1
        elif ch in ";\n|&":
            if ch == "&" and i + 1 < len(cmd) and cmd[i + 1] == ">":
                buf.append(ch)
            elif ch == "&" and buf and buf[-1] in "<>":
                buf.append(ch)
            else:
                segs.append("".join(buf))
                buf = []
        else:
            buf.append(ch)
        i += 1
    segs.append("".join(buf))
    out = [s.strip() for s in segs if s.strip()]
    for s in subs:
        out.extend(split_segments(s))
    return out


def tokens(seg: str) -> list[str]:
    try:
        return shlex.split(seg, posix=True)
    except ValueError:
        return seg.split()


def redirect_targets(seg: str) -> list[str]:
    out = []
    for m in re.finditer(r"(?<![<\d&])(?:\d?>>?|&>>?|>\|)\s*([^\s;&|<>]+)", seg):
        t = m.group(1).strip("'\"")
        if t and not t.startswith("&") and t not in ("/dev/null", "/dev/stderr", "/dev/stdout"):
            out.append(t)
    return out


def strip_prefix(tok: list[str]) -> list[str]:
    """Drop VAR=value assignments and wrappers like sudo/env/time, keep the real command."""
    i = 0
    while i < len(tok):
        t = tok[i]
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", t):
            i += 1
            continue
        base = os.path.basename(t)
        if base in WRAPPERS:
            i += 1
            while i < len(tok) and tok[i].startswith("-"):
                i += 1
                if base in ("timeout",) and i < len(tok) and re.match(r"^\d", tok[i]):
                    i += 1
            if base == "timeout" and i < len(tok) and re.match(r"^\d", tok[i]):
                i += 1
            continue
        break
    return tok[i:]


def check_git(args: list[str], root: Path) -> None:
    i = 0
    while i < len(args) and args[i].startswith("-"):
        a = args[i]
        if a in ("-c",) or a.startswith(("--git-dir", "--work-tree", "--exec-path", "--config-env", "--namespace")):
            raise Blocked(f"`git {a}` overrides git's config or location. Not allowed for agents.")
        if a in ("-C",):
            i += 2
            continue
        i += 1
    if i >= len(args):
        return
    sub, rest = args[i], args[i + 1:]
    joined = " ".join(rest)
    if "--no-verify" in rest or "core.hooksPath" in joined:
        raise Blocked("Skipping or rerouting git hooks is not allowed for agents.")
    if sub in SAFE_GIT:
        if sub == "fetch" and any(r.startswith(("--upload-pack", "--prune-tags")) for r in rest):
            raise Blocked("Unusual git fetch options are not allowed.")
        return
    if sub == "branch" and (not rest or (rest[0] in BRANCH_LIST and not any(r in BRANCH_WRITE for r in rest))):
        return
    if sub == "remote" and (not rest or rest in (["-v"], ["--verbose"]) or rest[0] in ("show", "get-url")):
        return
    if sub == "worktree" and rest[:1] == ["list"]:
        return
    if sub == "stash" and rest[:1] in (["list"], ["show"]):
        return
    if sub == "config" and rest and rest[0] in ("--get", "--get-all", "--list", "-l", "--get-regexp"):
        return
    raise Blocked(f"`git {sub}` changes the repository. Agents only read git (status, diff, log, show, fetch...)."
                  " Leave changes in the working tree; a person reviews, commits and pushes.")


def check_gh(args: list[str]) -> None:
    pair = tuple(a for a in args if not a.startswith("-"))[:2]
    if pair in GH_READ:
        return
    if pair and pair[0] in ("auth", "--version", "help"):
        if pair[:2] == ("auth", "status"):
            return
    raise Blocked(f"`gh {' '.join(args[:2])}` can change GitHub (or is not on the read-only list). Agents only use gh"
                  " to view pull requests, issues and runs. A person opens and merges pull requests.")


def check_aws(args: list[str], root: Path) -> None:
    pos = [a for a in args if not a.startswith("-")]
    if not allowed(root, "aws-read"):
        raise Blocked("Agents do not call AWS. Tests fake AWS with moto. If this task needs a read-only look at the"
                      " live account, a person creates .agent-allow/aws-read for this session.")
    if len(pos) >= 2 and pos[0] in ("configure", "iam") and pos[1] not in ("list-roles", "get-role", "list-policies"):
        raise Blocked("`aws configure` and IAM changes are people-only.")
    verb = pos[1] if len(pos) >= 2 else ""
    if pos[:2] == ["sts", "get-caller-identity"] or AWS_READ_VERBS.search(verb):
        return
    raise Blocked(f"`aws {' '.join(pos[:2])}` is not a read. Even with aws-read allowed, agents only describe, get"
                  " and list.")


def check_paths_written(paths: list[str], root: Path, cwd: str, what: str) -> None:
    for raw in paths:
        if raw.startswith("-"):
            continue
        p = repo_path(raw, cwd, root)
        if p is None:
            if outside_ok(raw, cwd):
                continue
            raise Blocked(f"{what} writes {raw}, outside the repository.")
        if any_match(p, NEVER) and not any_match(p, NEVER_EXCEPT):
            raise Blocked(f"{what} would change {p}, which agents never change.")
        if any_match(p, TOOLING) and not allowed(root, "tooling"):
            raise Blocked(f"{what} would change {p} (agent tooling). A person must create .agent-allow/tooling first.")
        if any_match(p, CONTRACT_FILES) and not allowed(root, "contracts"):
            raise Blocked(f"{what} would change {p}, the contract file.")
        if p.startswith("tests/") and (root / p).exists() and coord.tracked(root, p) and what.split()[0] in (
                "rm", "mv", "unlink", "truncate", "shred"):
            raise Blocked(f"{what} would remove or overwrite the existing test {p}.")


def check_inline(code: str, root: Path) -> None:
    if INLINE_GIT.search(code):
        raise Blocked("Inline code that runs git writes is not allowed. Agents never commit or push.")
    if INLINE_AWS.search(code) and not allowed(root, "aws-read"):
        raise Blocked("Inline code that calls AWS is not allowed. Use the moto-backed tests instead.")


def check_segment(seg: str, root: Path, cwd: str, depth: int = 0) -> None:
    if depth > 4:
        raise Blocked("Command nests too deeply to check.")
    if re.search(r"(^|\s)--no-verify\b", seg) or "core.hooksPath" in seg or "core.hookspath" in seg.lower():
        raise Blocked("Skipping or rerouting git hooks is not allowed for agents.")
    if re.search(r"(^|[\s;&|(])PANIC_AGENT=", seg):
        raise Blocked("PANIC_AGENT marks this session as an agent (claims, hooks). Do not set or clear it.")
    for t in redirect_targets(seg):
        check_paths_written([t], root, cwd, f"redirect > {t}")
    tok = strip_prefix(tokens(seg))
    if not tok:
        return
    head = tok[0]
    name = os.path.basename(head).lower()
    if name.endswith(".exe"):
        name = name[:-4]
    if head.startswith("$") or head.startswith("`") or "$(" in head:
        raise Blocked("Commands built from variables ($X ...) cannot be checked. Write the command out.")
    if name in ("eval", "source", ".", "alias", "trap"):
        raise Blocked(f"`{name}` runs code the guard cannot see. Write the command out.")
    args = tok[1:]
    if any(re.search(r"(^|/)\.env(\.|$)", a) and not a.endswith(".env.example") and os.path.isfile(
            os.path.join(cwd, a)) for a in args) and (
            name in READERS or name in INTERPRETERS or name in ("cp", "mv", "scp", "curl")):
        raise Blocked(".env files hold secrets. Agents do not read or copy them.")
    if name in SHELLS:
        if "-c" in args or any(a.startswith("-") and "c" in a[1:] and not a.startswith("--") for a in args):
            idx = next(i for i, a in enumerate(args) if a == "-c" or (a.startswith("-") and "c" in a[1:]
                                                                       and not a.startswith("--")))
            if idx + 1 < len(args):
                for s in split_segments(args[idx + 1]):
                    check_segment(s, root, cwd, depth + 1)
            return
        script = next((a for a in args if not a.startswith("-")), "")
        if script.endswith(".ps1"):
            raise Blocked("infra/*.ps1 scripts change the live AWS account. People run them.")
        if script.startswith("scripts/hooks/") or "/scripts/hooks/" in script:
            return
        return
    if name in ("powershell", "pwsh") or head.endswith(".ps1"):
        raise Blocked("PowerShell and infra/*.ps1 scripts change the live AWS account. People run them.")
    if name == "git":
        check_git(args, root)
        return
    if name == "gh":
        check_gh(args)
        return
    if name in ("aws", "sam", "cdk", "terraform", "tofu", "eksctl"):
        if name != "aws":
            raise Blocked(f"`{name}` changes cloud infrastructure. People run it.")
        check_aws(args, root)
        return
    if name in INTERPRETERS or re.match(r"^python3(\.\d+)?$", name):
        for flag in ("-c", "-e", "--eval"):
            if flag in args and args.index(flag) + 1 < len(args):
                check_inline(args[args.index(flag) + 1], root)
        script = next((a for a in args if not a.startswith("-")), "")
        mod = args[args.index("-m") + 1] if "-m" in args and args.index("-m") + 1 < len(args) else ""
        target = (script or "").replace("\\", "/")
        if (target.startswith("reliability/") or "/reliability/" in target or mod.startswith("reliability")) and \
                not allowed(root, "aws-read"):
            raise Blocked("reliability/ scripts read the live AWS account. A person runs them, or creates"
                          " .agent-allow/aws-read for a read-only task.")
        if target.endswith("scripts/agents/coord.py") or mod == "scripts.agents.coord":
            sub = next((a for a in args[args.index(script) + 1:] if not a.startswith("-")), "") if script else ""
            if sub == "setup":
                raise Blocked("`coord.py setup` changes the repository's git config. It is for people.")
        if mod in ("pip", "ensurepip") and any(a in ("install", "uninstall") for a in args) \
                and not allowed(root, "deps"):
            raise Blocked("Installing packages is not part of an agent task. A person creates .agent-allow/deps first.")
        return
    if name in ("pip", "pip3", "uv", "poetry", "conda", "npm", "pnpm", "yarn", "brew", "apt", "apt-get", "choco",
                "winget"):
        if any(a in ("install", "add", "uninstall", "remove", "upgrade", "update", "i") for a in args) \
                and not allowed(root, "deps"):
            raise Blocked(f"`{name} {' '.join(args[:1])}` changes installed packages. A person creates"
                          " .agent-allow/deps first.")
        return
    if name in ("curl", "wget") and any(a in ("-T", "--upload-file", "-d", "--data", "-F", "--form", "-X")
                                         for a in args):
        raise Blocked("Sending data to a web service is not part of an agent task.")
    if name in WRITERS:
        targets = [a for a in args if not a.startswith("-")]
        if name in ("cp", "mv", "install", "rsync", "ln") and targets:
            targets = targets[-1:] + ([targets[0]] if name == "mv" else [])
        check_paths_written(targets, root, cwd, f"{name} {' '.join(args)}"[:120])
        return
    if name == "sed" and any(a == "-i" or a.startswith("-i") or a == "--in-place" for a in args):
        files = [a for a in args if not a.startswith("-")][1:]
        check_paths_written(files, root, cwd, "sed -i")
        return
    if name == "dd":
        check_paths_written([a[3:] for a in args if a.startswith("of=")], root, cwd, "dd")
        return
    if name in ("find",) and ("-delete" in args or "-exec" in args):
        if "-exec" in args:
            check_segment(" ".join(args[args.index("-exec") + 1:]).rstrip(";\\+ "), root, cwd, depth + 1)
        else:
            check_paths_written([a for a in args if not a.startswith("-")][:1], root, cwd, "find -delete")
        return


def check_bash(cmd: str, root: Path, cwd: str) -> None:
    if not cmd.strip():
        return
    if re.search(r"<<-?\s*['\"]?\w+", cmd):  # heredoc bodies: check the writer line, then scan the body
        first, _, body = cmd.partition("\n")
        for seg in split_segments(first):
            check_segment(seg, root, cwd)
        check_inline(body, root)
        return
    for seg in split_segments(cmd):
        check_segment(seg, root, cwd)


# ---------------------------------------------------------------- entry point

def decide(payload: dict, agent: str) -> str | None:
    """None to allow, or the reason to block."""
    tool = str(payload.get("tool_name") or payload.get("tool") or "").lower()
    ti = payload.get("tool_input") or payload.get("input") or {}
    if isinstance(ti, str):
        ti = {"command": ti}
    cwd = payload.get("cwd") or os.getcwd()
    root = root_dir(cwd)
    try:
        if tool in BASH_TOOLS or (tool == "" and "command" in ti and agent == "codex"):
            cmd = ti.get("command") or ti.get("cmd") or ""
            if isinstance(cmd, list):
                cmd = cmd[-1] if len(cmd) >= 3 and os.path.basename(cmd[0]) in SHELLS else shlex.join(cmd)
            if "*** Begin Patch" in cmd:
                check_edits(root, edits_from_patch(cmd), ti.get("workdir") or cwd)
            else:
                check_bash(cmd, root, ti.get("workdir") or cwd)
        elif tool in PATCH_TOOLS:
            text = ti.get("command") or ti.get("patch") or ti.get("input") or ""
            if isinstance(text, list):
                text = "\n".join(text)
            check_edits(root, edits_from_patch(text), cwd)
        elif tool in EDIT_TOOLS:
            check_edits(root, edits_from_claude(tool, ti, cwd), cwd)
    except Blocked as e:
        return str(e)
    return None


def main(argv: list[str]) -> int:
    agent = argv[1] if len(argv) > 1 else os.environ.get("PANIC_AGENT", "claude")
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        print("PANIC guard: could not read the hook input, so the call is blocked.", file=sys.stderr)
        return 2
    try:
        reason = decide(payload, agent)
    except Exception as e:  # fail closed
        print(f"PANIC guard error ({type(e).__name__}: {e}); blocking to be safe. Tell a person.", file=sys.stderr)
        return 2
    if reason:
        print(f"PANIC guard blocked this: {reason}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
