#!/usr/bin/env python3
"""Run trace-check in Claude Code with inputs the lead does not choose.

Hook: reads the hook's JSON on stdin and acts by its hook_event_name.
- PreToolUse on Bash: when the text of tool_input.command holds a git
  command that makes a commit (COMMIT), anywhere, checks every repo the
  text may run in: `cwd`, and each `cd X` or `-C X` target taken from `cwd`
  or from any target before it. It denies the call on a gap. The text is
  matched, not parsed: parsing shell exactly kept missing commits, and a
  false match only runs the checker, which denies only on an open gap. One
  exception: a command that also switches branch (SWITCH) in a repo that a
  `check:` block names is denied, because the hook sees the branch before
  the switch. A git alias, a script file, or a path it cannot resolve
  (`cd $X`) passes; the Stop handler shows its gaps at the next stop.
- Stop: shows the gaps of the repo at `cwd` as systemMessage. Never blocks.
By hand: `check_hook.py DIR` prints the folders it checked and their gaps of
every stage, each with its stage; exit 1 on gaps. DIR is a repo, or a
feature folder (it holds triage.md), checked with its first `check:` entry
whose repo exists, or with the records only before it has one.

Feature folders: the folders in the repo's docs/specs/ and in each search
folder (ENJINIA_SPECS_ROOTS, adapters/claude-code/operations.md). A folder
is checked when its triage.md `check:` block (core/templates/triage.md) has
an entry for this repo, in any of its worktrees, and this branch. In a repo
that a block names or that has docs/specs/, a branch whose last `/` part is
a folder's name or ends with `-<name>`, with no such entry, is a gap; so is
a detached HEAD in a repo that a block names. A malformed triage.md is a
gap only when its folder is in the repo's docs/specs/ or its name matches
the branch so. No folder matches: no output.
A rebase in progress keeps its branch (rebase-merge/head-name).
Fixed inputs: base refs origin/HEAD and the local default branch; branch
report <folder>/evidence/branch-junit.xml; the human's records from every
transcript under $CLAUDE_CONFIG_DIR/projects (default ~/.claude/projects).
Stage 4 when the branch changes a file outside the folder, else stage 3.
"""
import functools
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "core/scripts")]

# --abort and --quit make no commit, and must stay open while a gap is.
COMMIT = re.compile(r"\bgit\b[^\n;&|]*?\s(?:commit|commit-tree|merge|rebase|cherry-pick|revert|am|pull)"
                    r"(?![\w.-])(?!\s+--(?:abort|quit)\b)")
SWITCH = re.compile(r"\bgit\b[^\n;&|]*?\s(?:checkout|switch)(?![\w.-])")
DIRECTORY = re.compile(r"(?:\bcd|\s-C)\s+(?:\"([^\"]*)\"|'([^']*)'|([^\s;&|()]+))")


def commit_dirs(command, cwd):
    """Directories to check before command runs: none when its text holds no
    commit, else every existing directory it may run in (see the docstring)."""
    if not COMMIT.search(command.replace("\\\n", " ")):
        return []
    out = [Path(cwd)]
    for m in DIRECTORY.finditer(command):
        target = os.path.expanduser(next(g for g in m.groups() if g is not None))
        out += [d for d in {base / target for base in out} if d.is_dir() and d not in out]
    return out


def git(where, *args):
    r = trace_check.git(where, *args)
    return r.stdout.strip() if r.returncode == 0 else None


@functools.cache
def base_refs(top):
    """origin/HEAD's branch and the local default branch, those that exist."""
    remote = git(top, "symbolic-ref", "--short", "-q", "refs/remotes/origin/HEAD")
    names = [remote, remote.split("/", 1)[1]] if remote else ["main", "master"]
    return [r for r in names if git(top, "rev-parse", "-q", "--verify", f"{r}^{{commit}}")]


@functools.cache
def records():
    config = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    return list(human_messages.records(config / "projects"))


def load():
    """Import the checker. Called after commit_dirs, so a missing PyYAML denies
    a commit (the ImportError names it) and lets every other Bash call pass."""
    global human_messages, trace_check
    import human_messages
    import trace_check


@functools.cache
def repo_id(path):
    """The git common dir of the repo at path, one for all its worktrees; None when no repo."""
    d = git(path, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return d and Path(d).resolve()


def rebasing(top):
    """The branch a rebase in progress at top will update, or ""."""
    for d in ("rebase-merge", "rebase-apply"):
        f = top / (git(top, "rev-parse", "--git-path", f"{d}/head-name") or "-")
        if f.is_file():
            return f.read_text().strip().removeprefix("refs/heads/")
    return ""


def folder_gaps(folder, stage, top=None, entry=None):
    """Gap lines of one feature folder through stage, with the inputs of its
    `check:` entry for the repo at top; with neither, the records only."""
    entry = entry or {}
    report = folder / "evidence/branch-junit.xml"
    layers = top / entry["layers"] if entry.get("layers") else trace_check.DEFAULT_LAYERS
    _, found, _, _ = trace_check.check(folder, [top / t for t in entry.get("tests") or []],
                                       [report] if report.exists() else [], layers, records(),
                                       base_refs(top) if top else [], entry.get("test_names"))
    return [f"{folder.name}: {g!r}" for g in sorted(found, key=lambda g: (g.stage, g.kind, g.detail))
            if g.stage <= stage]


def check_entries(folder):
    """The `check:` entries of folder's triage.md; InputError or YAMLError when malformed."""
    triage = folder / "triage.md"
    return trace_check.validate("check", trace_check.yaml_key(triage, "check"), str(triage), set())


def gaps(where, stage_cap=None, every_malformed=False, switching=False):
    """(folders checked, gap lines) for the repo and branch at `where`, through
    stage_cap or the stage the branch's changes call for; LookupError when no
    repo. every_malformed: also each malformed triage.md that cannot match.
    switching: the command also switches branch (SWITCH)."""
    load()
    top = git(where, "rev-parse", "--show-toplevel")
    if top is None:
        raise LookupError(f"cannot find a git repo at {where}")
    top, repo = Path(top).resolve(), repo_id(where)
    branch = git(top, "symbolic-ref", "--short", "-q", "HEAD") or rebasing(top)
    roots = [Path(p) for p in os.environ.get("ENJINIA_SPECS_ROOTS", "").split(":") if p] + [top / "docs/specs"]
    blocks = {}
    for folder in sorted({f.resolve() for r in roots if r.is_dir() for f in r.iterdir()
                          if (f / "triage.md").is_file()}):
        try:
            entries = check_entries(folder)
            blocks[folder] = [(e, repo_id(folder / os.path.expanduser(e["repo"])) == repo) for e in entries]
        except (trace_check.InputError, trace_check.yaml.YAMLError) as e:
            blocks[folder] = e
    named = sorted(f.name for f, es in blocks.items() if isinstance(es, list) and any(here for _, here in es))
    if named and switching:
        return [], [f"{top}: switches branch and commits in one call in a repo that `check:` names "
                    f"({', '.join(named)}); switch first, then commit"]
    if named and not branch:
        return [], [f"{top}: detached HEAD in a repo that `check:` names ({', '.join(named)}); check out its branch"]
    last = branch.rsplit("/", 1)[-1]
    guarded = bool(named) or (top / "docs/specs").is_dir()
    checked, out, changed = [], [], None
    for folder, entries in blocks.items():
        labelled = guarded and (last == folder.name or last.endswith("-" + folder.name))
        if isinstance(entries, Exception):
            if labelled or folder.parent == top / "docs/specs" or every_malformed:
                out.append(f"{folder.name}: {entries}")
            continue
        mine = [e for e, here in entries if here and e["branch"] == branch]
        if not mine:
            if labelled:
                out.append(f"{folder.name}: no `check:` entry for {top} {branch} in {folder / 'triage.md'}")
            continue
        checked.append(folder)
        changed = changed or trace_check.branch_changes(top, base_refs(top))
        stage = stage_cap or (3 if changed is not None and all(folder in f.resolve().parents for f in changed)
                              else 4)
        out += folder_gaps(folder, stage, top, mine[0])
    return checked, out


def main():
    event = None if len(sys.argv) > 1 else json.load(sys.stdin)
    if event is None:
        arg = Path(sys.argv[1]).resolve()
        if (arg / "triage.md").exists():
            load()
            entry = next((e for e in check_entries(arg) if repo_id(arg / os.path.expanduser(e["repo"]))), None)
            top = entry and Path(git(arg / os.path.expanduser(entry["repo"]), "rev-parse", "--show-toplevel"))
            checked, lines = [arg], folder_gaps(arg, 5, top, entry)
        else:
            checked, lines = gaps(arg, stage_cap=5)
        print("checked: " + (", ".join(map(str, checked)) or "no feature folder names this repo and branch"))
        print("\n".join(lines) or "no gaps")
        return 1 if lines else 0
    if event.get("hook_event_name") == "Stop":
        try:
            lines = gaps(Path(event.get("cwd") or "."), every_malformed=True)[1]
        except LookupError:
            return 0
        except Exception as e:
            lines = [f"cannot check: {e!r}"]
        if lines:
            print(json.dumps({"systemMessage": "Enjinia trace-check gaps:\n" + "\n".join(lines)}))
        return 0
    command = (event.get("tool_input") or {}).get("command") or ""
    lines, switching = [], bool(SWITCH.search(command))
    for where in commit_dirs(command, event.get("cwd") or "."):
        try:
            lines += gaps(where, switching=switching)[1]
        except LookupError:  # not a repo, so no commit lands there
            pass
        except Exception as e:  # a gap we cannot see is a gap
            lines.append(f"cannot check {where}: {e}")
    if lines:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny",
            "permissionDecisionReason": "Enjinia trace-check gaps:\n" + "\n".join(lines)}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
