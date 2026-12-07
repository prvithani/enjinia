"""Self-check for check_hook: a commit with a gap is denied whatever way the
lead writes the command, and the inputs come from fixed places, so the lead
cannot pass a check by choosing the base, the records or the run.

Run: python3 adapters/claude-code/tests/test_check_hook.py
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOOK = HERE.parent / "check_hook.py"
CLEAN = HERE.parents[2] / "core/scripts/tests/fixtures/clean"
LABEL = "dedupe"
COMMIT = "git commit -m 'feat: x'"


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


def transcript(tmp, label=LABEL, gate=True):
    """Write the fixture's records as Claude Code transcript entries; the
    gate's first question names the feature `label`."""
    recs = [json.loads(line) for line in (CLEAN / "human-messages.jsonl").read_text().splitlines()]
    entries = [{"type": "user", "uuid": r["id"], "timestamp": r["time"], "origin": {"kind": "human"},
                "message": {"role": "user", "content": r["answer"]}} for r in recs if not r["question"]]
    asked = [r for r in recs if r["question"]]
    qs = [r["question"].replace(f"Feature {LABEL},", f"Feature {label},") for r in asked]
    if gate:
        entries.append({"type": "user", "uuid": asked[0]["id"].split("#")[0], "timestamp": asked[0]["time"],
                        "permissionDecision": {"decision": "accept", "source": "user_temporary"},
                        "toolUseResult": {"questions": [{"question": q} for q in qs],
                                          "answers": {q: r["answer"] for q, r in zip(qs, asked)}}})
    d = Path(tmp) / "claude/projects/p"
    d.mkdir(parents=True, exist_ok=True)
    (d / "s.jsonl").write_text("\n".join(json.dumps(e) for e in entries) + "\n")


def setup(tmp, ahead=False):
    """Repo `mojart`: master holds the code, the tests and the feature folder;
    origin/master is master, or one commit behind when `ahead`. Branch
    `dedupe` changes the code; every check input is in place and clean."""
    r = Path(tmp) / "mojart"
    spec = r / "docs/specs" / LABEL
    shutil.copytree(CLEAN, spec, ignore=shutil.ignore_patterns("test", "report.xml", "human-messages.jsonl"))
    shutil.copytree(CLEAN / "test", r / "test")
    (r / "src").mkdir()
    (r / "src/core.clj").write_text("(ns core)\n")
    (spec / "triage.md").write_text(f"# Triage: {LABEL}\n\n```yaml\ncheck:\n"
                                    f"  - repo: ../../..\n    branch: {LABEL}\n    tests: [test]\n"
                                    "    test_names: clojure\n```\n")
    git(r, "init", "-q", "-b", "master")
    git(r, "add", ".")
    git(r, "commit", "-qm", "base")
    git(tmp, "clone", "-q", "--bare", str(r), "origin.git")
    git(r, "remote", "add", "origin", "../origin.git")
    git(r, "fetch", "-q", "origin")
    git(r, "remote", "set-head", "origin", "master")
    if ahead:
        (r / "NOTES").write_text("local\n")
        git(r, "add", "NOTES")
        git(r, "commit", "-qm", "local only")
    git(r, "checkout", "-qb", LABEL)
    (spec / "evidence/base-commit").write_text(git(r, "rev-parse", "HEAD") + "\n")
    (r / "src/core.clj").write_text("(ns core)\n(def x 1)\n")
    git(r, "commit", "-qam", "change")
    shutil.copy(CLEAN / "report.xml", spec / "evidence/branch-junit.xml")
    fresh(r)
    transcript(tmp)
    return r


def fresh(r):
    """Make the branch report newer than every other file."""
    for f in r.rglob("*"):
        if f.is_file():
            os.utime(f, (time.time() - 100,) * 2)
    os.utime(r / "docs/specs" / LABEL / "evidence/branch-junit.xml")


def hook(tmp, event, roots="", **env):
    """The hook's stdout as JSON, or None when it prints nothing."""
    env = {**os.environ, "HOME": str(tmp), "CLAUDE_CONFIG_DIR": str(Path(tmp) / "claude"),
           "ENJINIA_SPECS_ROOTS": roots, **env}
    p = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(event), env=env,
                       capture_output=True, text=True)
    assert p.returncode == 0, f"exit {p.returncode}: {p.stderr}"
    return json.loads(p.stdout) if p.stdout.strip() else None


def commit(tmp, cwd, command=COMMIT, roots="", **extra):
    """The deny reason for a Bash call, or None when the hook allows it."""
    out = hook(tmp, {"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": str(cwd),
                     "tool_input": {"command": command}, **extra}, roots)
    if out is None:
        return None
    spec = out["hookSpecificOutput"]
    assert spec["permissionDecision"] == "deny", out
    return spec["permissionDecisionReason"]


def case(name, mutate, want, command=COMMIT, cwd=None, ahead=False, roots=lambda tmp: ""):
    """Run one case on a fresh repo: mutate(tmp, repo), then a commit.
    want: None for no output, else a text the deny reason must contain."""
    with tempfile.TemporaryDirectory() as tmp:
        r = setup(tmp, ahead)
        mutate(tmp, r)
        reason = commit(tmp, cwd(tmp, r) if cwd else r, command, roots=roots(tmp))
        if want is None:
            assert reason is None, f"{name}: want no output, got {reason}"
        else:
            assert reason and want in reason, f"{name}: want {want!r} in {reason!r}"


def spec_of(r):
    return r / "docs/specs" / LABEL


def nothing(tmp, r):
    pass


def branch_commit(tmp, r):
    git(r, "commit", "-q", "--allow-empty", "-m", "on branch")
    (spec_of(r) / "evidence/base-commit").write_text(git(r, "rev-parse", "HEAD") + "\n")


def hand_records(tmp, r):
    transcript(tmp, gate=False)
    shutil.copy(CLEAN / "human-messages.jsonl", spec_of(r) / "human-messages.jsonl")


def tests_only(tmp, r):
    git(r, "reset", "-q", "--hard", "master")
    (spec_of(r) / "evidence/branch-junit.xml").unlink(missing_ok=True)
    (r / "test/ingest/new_test.clj").write_text("(ns ingest.new-test)\n")


def spec_only(tmp, r):
    git(r, "reset", "-q", "--hard", "master")
    (spec_of(r) / "evidence/branch-junit.xml").unlink(missing_ok=True)
    (spec_of(r) / "adr/002-more.md").write_text("# ADR 002\n\nStatus: auto\n")


def partial(tmp, r):
    f = spec_of(r) / "evidence/base-junit.xml"
    f.write_text(re.sub(r"<testsuite .*</testsuite>", "", f.read_text(), flags=re.S))
    fresh(r)


def no_block(tmp, r):
    (spec_of(r) / "triage.md").write_text(f"# Triage: {LABEL}\n")


def bad_block(tmp, r):
    (spec_of(r) / "triage.md").write_text("```yaml\ncheck: {repo: x}\n```\n")


def second_folder(tmp, r):
    other = Path(tmp) / "specs/other"
    other.mkdir(parents=True)
    (other / "triage.md").write_text(f"```yaml\ncheck:\n  - repo: {r}\n    branch: {LABEL}\n```\n")
    (other / "requirements.md").write_text("- BR-1: something\n")


def plain_repo(tmp, r):
    shutil.rmtree(r / "docs")


def rename(branch):
    def m(tmp, r):
        git(r, "branch", "-m", branch)
    return m


def deleted(tmp, r):
    (r / "src/core.clj").unlink()
    os.utime(spec_of(r) / "evidence/branch-junit.xml", (time.time() - 50,) * 2)


def restored(tmp, r):
    """A changed file put back to its base content after the suite ran: the
    report covers code the commit no longer holds."""
    (r / "src/core.clj").write_text("(ns core)\n")
    os.utime(r / "src/core.clj", (time.time() + 10,) * 2)


def renamed(tmp, r):
    """A move keeps the file's mtime; the old path counts as deleted."""
    git(r, "mv", "src/core.clj", "src/core2.clj")
    os.utime(spec_of(r) / "evidence/branch-junit.xml", (time.time() - 50,) * 2)


def docs_only_folder(tmp, r):
    """A docs/specs folder with no triage.md is not a feature folder."""
    git(r, "checkout", "-qb", "feature/auth")
    (r / "docs/specs/auth").mkdir()
    (r / "docs/specs/auth/design.md").write_text("# Auth\n")


def subshell_cd(tmp, r):
    no_block(tmp, r)
    (Path(tmp) / "other").mkdir()


def spaced_dir(tmp, r):
    no_block(tmp, r)
    os.symlink(r, Path(tmp) / "my dir")


def detached(tmp, r):
    git(r, "checkout", "-q", "--detach")


def master_moved(tmp, r):
    """The base branch gains a commit after the branch starts: the base commit
    is still the merge base."""
    git(r, "checkout", "-q", "master")
    git(r, "commit", "-q", "--allow-empty", "-m", "later")
    git(r, "push", "-q", "origin", "master")
    git(r, "fetch", "-q", "origin")
    git(r, "checkout", "-q", LABEL)
    fresh(r)


def rebased(tmp, r):
    """After a rebase onto a newer base, the old base commit is an ancestor
    but not the merge base: tests the base added since would go unchecked."""
    master_moved(tmp, r)
    git(r, "rebase", "-q", "master")


def origin_base(tmp, r):
    """Local master is ahead of origin, so origin's merge base is older than
    the branch's fork point: tests on local master would go unchecked."""
    (spec_of(r) / "evidence/base-commit").write_text(git(r, "rev-parse", "origin/master") + "\n")


def mid_rebase(tmp, r):
    """A rebase in progress detaches HEAD; the branch it will update counts."""
    transcript(tmp, gate=False)
    git(r, "checkout", "-q", "--detach")
    (r / ".git/rebase-merge").mkdir()
    (r / ".git/rebase-merge/head-name").write_text(f"refs/heads/{LABEL}\n")


def no_remote(tmp, r):
    git(r, "remote", "remove", "origin")


def worktree(entry_branch, wt_branch):
    """The feature folder outside the repo names the main checkout; the
    commit runs in a worktree of it on wt_branch."""
    def m(tmp, r):
        transcript(tmp, gate=False)
        ext = Path(tmp) / "specs" / LABEL
        ext.parent.mkdir()
        shutil.move(str(spec_of(r)), str(ext))
        (ext / "triage.md").write_text(f"```yaml\ncheck:\n  - repo: {r}\n    branch: {entry_branch}\n"
                                       "    tests: [test]\n    test_names: clojure\n```\n")
        git(r, "commit", "-qam", "move spec out")
        git(r, "worktree", "add", "-q", "-b", wt_branch, str(Path(tmp) / "wt"))
    return m


def other_repo(tmp, r):
    """A repo no `check:` block names and with no docs/specs, on a branch named
    like a feature folder; a malformed triage.md sits in a search folder."""
    o = Path(tmp) / "other"
    o.mkdir()
    git(o, "init", "-q", "-b", f"fix/{LABEL}")
    ext = Path(tmp) / "specs"
    ext.mkdir()
    shutil.move(str(spec_of(r)), str(ext / LABEL))
    (ext / "half-done").mkdir()
    (ext / "half-done/triage.md").write_text("```yaml\ncheck:\n  - repo: [unclosed\n```\n")


def bad_labelled(tmp, r):
    """A malformed triage.md in a search folder whose name the branch ends with."""
    git(r, "branch", "-m", f"pv-{LABEL}-x")
    folder = Path(tmp) / f"specs/{LABEL}-x"
    folder.mkdir(parents=True)
    (folder / "triage.md").write_text("```yaml\ncheck:\n  - repo: [unclosed\n```\n")


SPECS = {"roots": lambda tmp: str(Path(tmp) / "specs")}


CASES = [
    ("clean feature", nothing, None, {}),
    ("repo with no feature folder", plain_repo, None, {}),
    ("not a commit: git status", no_block, None, {"command": "git status"}),
    ("text that only mentions a commit is checked too", no_block, "no `check:` entry",
     {"command": 'echo "git commit"'}),
    ("not a commit: git log --grep", no_block, None, {"command": "git log --grep=commit"}),
    ("lost test, no approval", lambda tmp, r: transcript(tmp, gate=False), "pinned-test-lost", {}),
    ("approval only in a hand-written file", hand_records, "pinned-test-lost", {}),
    ("approval under another feature", lambda tmp, r: transcript(tmp, label="billing"), "pinned-test-lost", {}),
    ("base-commit on the branch", branch_commit, "base-report-unbound", {}),
    ("code newer than the branch report", lambda tmp, r: os.utime(r / "src/core.clj", (time.time() + 10,) * 2),
     "branch-report-stale", {}),
    ("tests-only first commit, no branch report", tests_only, "branch-report-missing", {}),
    ("spec-only branch: through stage 3", spec_only, None, {}),
    ("spec-only branch: the merge base nearest HEAD", spec_only, None, {"ahead": True}),
    ("code deleted after the suite ran", deleted, "branch-report-stale", {}),
    ("base branch moved on after the branch started", master_moved, None, {}),
    ("base commit left behind by a rebase", rebased, "base-report-unbound", {}),
    ("no remote: the local default branch is the base", no_remote, None, {}),
    ("detached HEAD in a checked repo", detached, "detached HEAD", {}),
    ("branch ends with -label, no check block", rename(f"pv/clj-1-{LABEL}"), "no `check:` entry", {}),
    ("branch only starts with the label", rename(f"{LABEL}-2"), None, {}),
    ("worktree of the named repo, lost test", worktree("wt", "wt"), "pinned-test-lost",
     {"cwd": lambda tmp, r: Path(tmp) / "wt", **SPECS}),
    ("worktree of the named repo on another branch", worktree("other", "wt"), None,
     {"cwd": lambda tmp, r: Path(tmp) / "wt", **SPECS}),
    ("unrelated repo: no label guard, malformed folder skipped", other_repo, None,
     {"cwd": lambda tmp, r: Path(tmp) / "other", **SPECS}),
    ("malformed folder the branch names", bad_labelled, "while parsing", SPECS),
    ("approval under a label ending in the label", lambda tmp, r: transcript(tmp, label=f"pre-{LABEL}"),
     "pinned-test-lost", {}),
    ("partial base report", partial, "base-report-partial", {}),
    ("feature-named branch, no check block", no_block, "no `check:` entry", {}),
    ("malformed check block", bad_block, "expected a list", {}),
    ("two folders, one with a gap", second_folder, "other: stage 3 requirement-without-component",
     {"roots": lambda tmp: str(Path(tmp) / "specs")}),
    ("base commit only on local master", nothing, None, {"ahead": True}),
    ("base commit is origin's merge base, local master is nearer", origin_base, "base-report-unbound",
     {"ahead": True}),
    ("a rebase in progress keeps its branch", mid_rebase, "pinned-test-lost", {}),
    ("cd x && git commit", no_block, "no `check:` entry",
     {"command": f"cd mojart && {COMMIT}", "cwd": lambda tmp, r: tmp}),
    ("cd chain: each cd from the one before", lambda tmp, r: (no_block(tmp, r), (Path(tmp) / "x").mkdir()),
     "no `check:` entry", {"command": "cd .. && cd mojart && git commit -m x", "cwd": lambda tmp, r: Path(tmp) / "x"}),
    ("git -C x commit", no_block, "no `check:` entry",
     {"command": "git -C mojart commit -m x", "cwd": lambda tmp, r: tmp}),
    ("a heredoc message", no_block, "no `check:` entry",
     {"command": "git commit -m \"$(cat <<'EOF'\nfeat: x\n\nit's done\nEOF\n)\""}),
    ("unbalanced quotes", no_block, "no `check:` entry",
     {"command": "echo $'it\\'s'; git commit -m x"}),
    ("a quote in an earlier heredoc body", no_block, "no `check:` entry",
     {"command": "cat > m <<'EOF'\nit's\nEOF\ngit add f && git commit -q -F - <<'EOF'\n"
                 "fix: the draft's (number) # 5\nEOF"}),
    ("# inside a word", no_block, "no `check:` entry", {"command": "curl http://h/#x && git commit -m x"}),
    ("a comment with a quote before the commit", no_block, "no `check:` entry",
     {"command": "ls\n# it's here\ngit commit -m x\n# that's all"}),
    ("a commit inside sh -c", no_block, "no `check:` entry", {"command": "sh -c 'git commit -m x'"}),
    ("a commit inside a bash heredoc", no_block, "no `check:` entry",
     {"command": "bash <<EOF\ngit commit -m x\nEOF"}),
    ("backslash-newline", no_block, "no `check:` entry", {"command": "git \\\ncommit -m x"}),
    ("a cd inside a subshell", no_block, "no `check:` entry", {"command": "(cd / && true); git commit -m x"}),
    ("a wrapper before git", no_block, "no `check:` entry", {"command": "rtk git commit -m x"}),
    ("env before git", no_block, "no `check:` entry", {"command": "env A=1 git -c a=b commit -m x"}),
    ("no repo: nothing to check", nothing, None,
     {"command": "grep -rn 'git commit' . ; git -C nowhere commit -m x", "cwd": lambda tmp, r: tmp}),
    ("a quoted option value", no_block, "no `check:` entry", {"command": "git -c user.name='A B' commit -m x"}),
    ("git -C a quoted dir with a space", spaced_dir, "no `check:` entry",
     {"command": 'git -C "my dir" commit -m x', "cwd": lambda tmp, r: tmp}),
    ("a cd inside a subshell, cwd not a repo", subshell_cd, "no `check:` entry",
     {"command": "(cd other && make); cd mojart && git commit -m x", "cwd": lambda tmp, r: tmp}),
    ("switch branch and commit in one call", lambda tmp, r: git(r, "checkout", "-q", "master"),
     "switches branch", {"command": f"git checkout {LABEL} && git commit -m x"}),
    ("git pull can make a merge", no_block, "no `check:` entry", {"command": "git pull --no-rebase origin master"}),
    ("code put back to base after the suite ran", restored, "branch-report-stale", {}),
    ("code renamed after the suite ran", renamed, "branch-report-stale", {}),
    ("code renamed and committed after the suite ran",
     lambda tmp, r: (renamed(tmp, r), git(r, "commit", "-qm", "move")), "branch-report-stale", {}),
    ("docs/specs folder with no triage.md", docs_only_folder, None, {}),
]


def main():
    for name, mutate, want, opts in CASES:
        case(name, mutate, want, **opts)

    # Every git command that makes a commit is checked; leaving a rebase is not.
    sys.path.insert(0, str(HERE.parent))
    from check_hook import commit_dirs
    for cmd in ["git commit-tree t -m x", "git merge --no-ff -m m t", "git rebase --continue",
                "git cherry-pick a", "git revert a", "git am p.patch"]:
        assert commit_dirs(cmd, "/r") == [Path("/r")], cmd
    assert commit_dirs("git rebase --abort", "/r") == [], "an abort makes no commit"

    # Without PyYAML a commit is denied, naming it; other calls pass in silence.
    with tempfile.TemporaryDirectory() as tmp:
        r = setup(tmp)
        (Path(tmp) / "noyaml/yaml").mkdir(parents=True)
        (Path(tmp) / "noyaml/yaml/__init__.py").write_text("raise ModuleNotFoundError(\"No module named 'yaml'\")\n")
        pre = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": str(r)}
        env = {"PYTHONPATH": str(Path(tmp) / "noyaml")}
        assert hook(tmp, {**pre, "tool_input": {"command": "git status"}}, **env) is None
        out = hook(tmp, {**pre, "tool_input": {"command": COMMIT}}, **env)
        assert "No module named 'yaml'" in out["hookSpecificOutput"]["permissionDecisionReason"], out

    # By hand: every stage of a repo; a feature folder with the records only.
    with tempfile.TemporaryDirectory() as tmp:
        r = setup(tmp)
        transcript(tmp, gate=False)
        env = {**os.environ, "HOME": tmp, "CLAUDE_CONFIG_DIR": str(Path(tmp) / "claude"), "ENJINIA_SPECS_ROOTS": ""}
        p = subprocess.run([sys.executable, str(HOOK), str(r)], env=env, capture_output=True, text=True)
        assert p.returncode == 1 and "stage 4 pinned-test-lost" in p.stdout, p.stdout + p.stderr
        p = subprocess.run([sys.executable, str(HOOK), str(spec_of(r))], env=env, capture_output=True, text=True)
        assert "stage 4 pinned-test-lost" in p.stdout and "base-report-unbound" not in p.stdout, \
            "a feature folder by hand uses its check: entry\n" + p.stdout
        transcript(tmp)
        no_block(tmp, r)
        p = subprocess.run([sys.executable, str(HOOK), str(spec_of(r))], env=env, capture_output=True, text=True)
        assert f"checked: {spec_of(r).resolve()}" in p.stdout and "requirement-without-test" in p.stdout, p.stdout
        assert "record-not-found" not in p.stdout and "human-messages-missing" not in p.stdout, p.stdout

    # A subagent's commit is checked like the lead's.
    with tempfile.TemporaryDirectory() as tmp:
        r = setup(tmp)
        no_block(tmp, r)
        assert "no `check:` entry" in commit(tmp, r, agent_id="a1", agent_type="general-purpose")

    # Stop shows the gaps and never blocks; a clean feature shows nothing.
    with tempfile.TemporaryDirectory() as tmp:
        r = setup(tmp)
        assert hook(tmp, {"hook_event_name": "Stop", "cwd": str(r)}) is None
        no_block(tmp, r)
        out = hook(tmp, {"hook_event_name": "Stop", "cwd": str(r)})
        assert set(out) == {"systemMessage"} and "no `check:` entry" in out["systemMessage"], out
        assert hook(tmp, {"hook_event_name": "Stop", "cwd": tmp}) is None, "no repo at cwd"
        (spec_of(r) / "triage.md").write_text(f"```yaml\ncheck:\n  - repo: ../../..\n    branch: {LABEL}\n```\n")
        (spec_of(r) / "evidence/branch-junit.xml").write_text("<not xml")
        out = hook(tmp, {"hook_event_name": "Stop", "cwd": str(r)})
        assert "cannot check" in out["systemMessage"], out

    # A malformed triage.md that cannot match: a commit skips it, Stop shows it.
    with tempfile.TemporaryDirectory() as tmp:
        r = setup(tmp)
        (Path(tmp) / "specs/half-done").mkdir(parents=True)
        (Path(tmp) / "specs/half-done/triage.md").write_text("```yaml\ncheck:\n  - repo: [unclosed\n```\n")
        roots = str(Path(tmp) / "specs")
        assert commit(tmp, r, roots=roots) is None
        out = hook(tmp, {"hook_event_name": "Stop", "cwd": str(r)}, roots=roots)
        assert out and "half-done" in out["systemMessage"], out

    # A hook that crashes or times out must block the commit, not pass it.
    hooks = json.loads((HERE.parent / "hooks.json").read_text())["hooks"]
    pre = hooks["PreToolUse"][0]
    assert pre["matcher"] == "Bash" and pre["hooks"][0]["onFailure"] == "block", pre
    assert "check_hook.py" in hooks["Stop"][0]["hooks"][0]["command"]
    plugin = json.loads((HERE.parents[2] / ".claude-plugin/plugin.json").read_text())
    assert (HERE.parents[2] / plugin["hooks"]).resolve() == (HERE.parent / "hooks.json").resolve()

    print(f"ok: {len(CASES)} commit cases, commit commands, no PyYAML, by hand, a subagent's commit, Stop, "
          "hooks.json")


if __name__ == "__main__":
    main()
