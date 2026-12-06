"""Self-check for trace_check: a clean spec has no gap; each mutation of it
produces exactly the gaps that a reviewer would expect, and no others.

Run: python3 core/scripts/tests/test_trace_check.py
"""
import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import trace_check  # noqa: E402

CLEAN = HERE / "fixtures" / "clean"
TEST_FILE = "test/ingest/core_test.clj"


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


def prepare(tmp, edits=(), label="dedupe"):
    """Copy the clean fixture into folder `label` (the feature label) of a new
    git repository, tag its one commit `base`, write evidence/base-commit,
    then apply {file: edit} edits. An edit is (old, new), None to delete the
    file, or a function(spec) that returns the file's new text."""
    spec = Path(tmp) / label
    shutil.copytree(CLEAN, spec)
    git(tmp, "init", "-q")
    git(tmp, "add", ".")
    git(tmp, "commit", "-qm", "base")
    git(tmp, "tag", "base")
    (spec / "evidence" / "base-commit").write_text(git(spec, "rev-parse", "HEAD") + "\n")
    for name, edit in dict(edits).items():
        f = spec / name
        if edit is None:
            f.unlink()
        elif callable(edit):
            f.write_text(edit(spec))
        else:
            old, new = edit
            text = f.read_text()
            assert old in text, f"fixture edit did not apply: {name}: {old!r}"
            f.write_text(text.replace(old, new, 1))
    return spec


def check(spec, base_refs=("base",)):
    """Gap kinds of the spec at `spec`. A deleted report or message file is
    not passed."""
    report, messages = spec / "report.xml", spec / "human-messages.jsonl"
    _, gaps, _, _ = trace_check.check(spec, [spec / "test"], [report] if report.exists() else [],
                                      records=trace_check.read_records(messages) if messages.exists() else None,
                                      base_refs=base_refs, test_names="clojure")
    return {g.kind for g in gaps}


def run(edits, label="dedupe"):
    """Gap kinds of the clean fixture after edits."""
    with tempfile.TemporaryDirectory() as tmp:
        return check(prepare(tmp, edits, label))


def branch_commit(spec):
    """A commit after the base, as evidence/base-commit's text."""
    git(spec, "commit", "-q", "--allow-empty", "-m", "branch")
    return git(spec, "rev-parse", "HEAD") + "\n"


def base_with(files):
    """An edit of evidence/base-commit: commit {path under SPEC_DIR: text} on
    the base, move the tag `base` there and name it. List it first."""
    def edit(spec):
        for name, text in files.items():
            (spec / name).write_text(text)
        git(spec, "add", "--", *files)
        git(spec, "commit", "-qm", "more base")
        git(spec, "tag", "-f", "base")
        return git(spec, "rev-parse", "HEAD") + "\n"
    return edit


# Each case: edits to the clean fixture -> the exact set of gap kinds.
CASES = {
    "duplicate-id": (
        {"requirements.md": ("- FR-1:", "- BR-1: again\n- FR-1:")},
        {"duplicate-id"}),
    "invariant-covers-unknown": (
        {"concept.md": ("covers: [BR-1]", "covers: [BR-1, BR-9]")},
        {"invariant-covers-unknown"}),
    "formal-without-model": (
        {"concept.md": ("    model: models/ingest.tla\n", "")},
        {"formal-without-model"}),
    "component-unknown-dependency": (
        {"design.md": ("depends_on: [inbox]\n    realizes: [FR-1", "depends_on: [inbox, cache]\n    realizes: [FR-1")},
        {"component-unknown-dependency"}),
    "component-cycle": (
        {"design.md": ("owns: [inbox-row]\n    depends_on: []", "owns: [inbox-row]\n    depends_on: [ingress]")},
        {"component-cycle"}),
    "duplicate-component": (
        {"design.md": ("  - name: applier", "  - name: ingress")},
        {"duplicate-component"}),
    "forbidden-layer-dependency": (
        {"design.md": ("owns: [order]\n    depends_on: [inbox]", "owns: [order]\n    depends_on: [inbox, ingress]")},
        {"forbidden-layer-dependency"}),
    "component-realizes-nothing": (
        {"design.md": ("realizes: [INV-1]", "realizes: []")},
        {"component-realizes-nothing", "requirement-without-component"}),
    "component-realizes-unknown": (
        {"design.md": ("realizes: [INV-1]", "realizes: [INV-1, INV-9]")},
        {"component-realizes-unknown"}),
    "entity-has-several-owners": (
        {"design.md": ("owns: [order]", "owns: [order, inbox-row]")},
        {"entity-has-several-owners"}),
    "ambiguous-test-name": (
        {TEST_FILE: ("(deftest ^{:covers [:FR-1]} accepts-valid", "(deftest ^{:covers [:FR-1]} apply-once")},
        {"ambiguous-test-name", "task-test-missing"}),
    "test-covers-unknown": (
        {TEST_FILE: ("[:FR-1]", "[:FR-1 :FR-9]")},
        {"test-covers-unknown"}),
    "invariant-without-test": (
        {TEST_FILE: ("[:INV-1 :BR-2]", "[:BR-2]")},
        {"invariant-without-test"}),
    "task-unknown-dependency": (
        {"tasks.yaml": ("depends_on: [T1]\n  covers: [FR-1]", "depends_on: [T1, T9]\n  covers: [FR-1]")},
        {"task-unknown-dependency"}),
    "task-cycle": (
        {"tasks.yaml": ("- id: T1\n  slice: S1\n  depends_on: []", "- id: T1\n  slice: S1\n  depends_on: [T2]")},
        {"task-cycle"}),
    "duplicate-task": (
        {"tasks.yaml": ("- id: T3", "- id: T2")},
        {"duplicate-task"}),
    "task-covers-nothing": (
        {"tasks.yaml": ("covers: [FR-1]", "covers: []")},
        {"task-covers-nothing", "requirement-without-task"}),
    "task-covers-unknown": (
        {"tasks.yaml": ("covers: [FR-1]", "covers: [FR-1, FR-9]")},
        {"task-covers-unknown"}),
    "task-test-missing": (
        {"tasks.yaml": ("tests: [accepts-valid]", "tests: [accepts-valid, rejects-bad-sig]")},
        {"task-test-missing"}),
    "invariant-not-enforced": (
        {"design.md": ("    enforces: [INV-1]\n", "")},
        {"invariant-not-enforced"}),
    "component-enforces-unknown": (
        {"design.md": ("enforces: [INV-1]", "enforces: [INV-1, INV-9]")},
        {"component-enforces-unknown"}),
    "requirement-without-component": (
        {"design.md": ("realizes: [FR-1, INV-2]", "realizes: [INV-2]")},
        {"requirement-without-component"}),
    "requirement-without-test": (
        {TEST_FILE: ("(deftest ^{:covers [:FR-1]} accepts-valid (is true))\n", ""),
         "tasks.yaml": ("tests: [accepts-valid]", "tests: []")},
        {"requirement-without-test"}),
    "requirement-without-task": (
        {"tasks.yaml": ("covers: [FR-1]", "covers: [INV-2]")},
        {"requirement-without-task"}),
    "requirement-not-passing (failing test)": (
        {"report.xml": ('name="apply-once"/>', 'name="apply-once"><failure/></testcase>')},
        {"requirement-not-passing", "pinned-test-lost"}),
    "requirement-not-passing (test not run)": (
        {"report.xml": ('<testcase classname="ingest.core-test" name="accepts-valid"/>', "")},
        {"requirement-not-passing", "pinned-test-lost"}),
    "non-goal needs no coverage": (
        {"requirements.md": ("- NG-1:", "- NG-2: Multi-region. (base: none found: searched deploy/)\n- NG-1:")},
        set()),
    # A non-goal must say what the base does in its area, so a non-goal never
    # hides behavior the base already has (IVM: NG-2 and six tests).
    "non-goal base note on a wrapped line": (
        {"requirements.md": ("Ordering across partners. (base:", "Ordering across partners.\n  (base:")},
        set()),
    "non-goal-unchecked": (
        {"requirements.md": (" (base: none found: searched ingest/ for\n  partner order and sequence)", "")},
        {"non-goal-unchecked"}),
    # A design that changes cases a formal model must say whether the model has
    # them; a case the model lacks needs a cited decision of the human.
    "model-coverage-missing": (
        {"design.md": ("model_cases:", "unused_cases:")},
        {"model-coverage-missing"}),
    "model-case-not-decided": (
        {"design.md": ("    decision: (user 0001)\n", "")},
        {"model-case-not-decided"}),
    "model-case-not-decided (not a file:line)": (
        {"design.md": ("model: none\n    decision: (user 0001)\n", "model: n/a\n")},
        {"model-case-not-decided"}),
    "model-case-not-decided (a line past the end)": (
        {"design.md": ("models/ingest.tla:1", "models/ingest.tla:999")},
        {"model-case-not-decided"}),
    "non-goal-unchecked (empty note)": (
        {"requirements.md": ("(base: none found: searched ingest/ for\n  partner order and sequence)", "(base: )")},
        {"non-goal-unchecked"}),
    # Every citation of the human names a record the harness wrote; the lead
    # cannot cite a decision that was never made.
    "record-not-found (ADR)": (
        {"adr/001-dedupe-key.md": ("(user 0002#1)", "(user 0002#9)")},
        {"record-not-found", "pinned-test-lost"}),
    "record-not-found (model case)": (
        {"design.md": ("(user 0001)", "(user 0009)")},
        {"record-not-found"}),
    "record-not-found (an empty records file)": (
        {"human-messages.jsonl": lambda spec: ""},
        {"record-not-found", "pinned-test-lost"}),
    "human-messages-missing": (
        {"human-messages.jsonl": None},
        {"human-messages-missing", "pinned-test-lost"}),
    # A test green on the base and red or gone on the branch is the human's
    # decision. Only an accepted ADR citing an `Approve` answer to a question
    # that names the test's full id clears it. Red on the branch: see the
    # requirement-not-passing cases.
    "pinned-test-lost (the answer is not Approve)": (
        {"human-messages.jsonl": ('"answer": "Approve"', '"answer": "Approve, but later"')},
        {"pinned-test-lost"}),
    "pinned-test-lost (the ADR cites the Keep answer)": (
        {"adr/001-dedupe-key.md": ("(user 0002#1)", "(user 0002#2)")},
        {"pinned-test-lost"}),
    "pinned-test-lost (the question names a longer id)": (
        {"human-messages.jsonl": ("old-dedupe-by-hash`. Approve", "old-dedupe-by-hash-v2`. Approve")},
        {"pinned-test-lost"}),
    "pinned-test-lost (named only in the ADR's prose)": (
        {"human-messages.jsonl": ("loses pinned test `ingest.core-test/old-dedupe-by-hash`.", "loses a pinned test.")},
        {"pinned-test-lost"}),
    "pinned-test-lost (a typed message names it)": (
        {"human-messages.jsonl": ('{"id": "0001"', '{"id": "0003", "time": "2026-12-05T10:09:00Z", "question": "", '
                                  '"answer": "Approve ingest.core-test/old-dedupe-by-hash"}\n{"id": "0001"'),
         "adr/001-dedupe-key.md": ("(user 0002#1)", "(user 0003)")},
        {"pinned-test-lost"}),
    "pinned-test-lost (the question names a longer id after a dot)": (
        {"human-messages.jsonl": ("old-dedupe-by-hash`. Approve", "old-dedupe-by-hash.v2`. Approve")},
        {"pinned-test-lost"}),
    "pinned-test-lost (the id is not in backticks)": (
        {"human-messages.jsonl": ("`ingest.core-test/old-dedupe-by-hash`. Approve",
                                  "ingest.core-test/old-dedupe-by-hash? Approve")},
        {"pinned-test-lost"}),
    "pinned-test-lost (a status that only starts with accepted)": (
        {"adr/001-dedupe-key.md": ("accepted (user 0002#1)", "acceptedNOT (user 0002#1)")},
        {"pinned-test-lost"}),
    "pinned-test-lost (an auto ADR)": (
        {"adr/001-dedupe-key.md": ("accepted (user 0002#1)", "auto 2026-12-05 (user 0002#1)")},
        {"pinned-test-lost"}),
    "pinned-test-lost (skipped on the branch)": (
        {"report.xml": ('name="accepts-valid"/>', 'name="accepts-valid"><skipped/></testcase>')},
        {"pinned-test-lost", "requirement-not-passing"}),
    # An approval holds for the feature its question names, so an Approve
    # given for one feature does not clear the same test in another.
    "pinned-test-lost (approved for another feature)": (
        {"human-messages.jsonl": ("Feature dedupe", "Feature billing")},
        {"pinned-test-lost"}),
    "pinned-test-lost (the label starts a longer label)": (
        {"human-messages.jsonl": ("Feature dedupe", "Feature dedupe-v2")},
        {"pinned-test-lost"}),
    "pinned-test-lost (the label ends a longer label)": (
        {"human-messages.jsonl": ("Feature dedupe", "Feature pre-dedupe")},
        {"pinned-test-lost"}),
    "the label in backticks binds the approval": (
        {"human-messages.jsonl": ("Feature dedupe", "Feature `dedupe`")},
        set()),
    "the label before a period binds the approval": (
        {"human-messages.jsonl": ("Feature dedupe,", "For dedupe.")},
        set()),
    "pinned-test-lost (the label only as part of a dotted name)": (
        {"human-messages.jsonl": ("Feature dedupe", "Feature x.dedupe")},
        {"pinned-test-lost"}),
    "pinned-test-lost (same name, other class)": (
        {"evidence/base-junit.xml": ('<testcase classname="ingest.core-test" name="accepts-valid"/>',
                                     '<testcase classname="ingest.core-test" name="accepts-valid"/>'
                                     '<testcase classname="ingest.other-test" name="accepts-valid"/>')},
        {"pinned-test-lost"}),
    # The base report must come from a commit on the base, not the branch.
    "base-report-unbound (no base commit)": (
        {"evidence/base-commit": None},
        {"base-report-unbound"}),
    "base-report-unbound (a ref name, not a sha)": (
        {"evidence/base-commit": lambda spec: "base\n"},
        {"base-report-unbound"}),
    "base-report-unbound (a branch commit)": (
        {"evidence/base-commit": branch_commit},
        {"base-report-unbound"}),
    # The base must be HEAD's merge base: an older base commit would miss the
    # tests the base branch added since.
    "base-report-unbound (an older base commit)": (
        {"evidence/base-commit": lambda spec: base_with({"NOTES": "x"})(spec) and
         git(spec, "rev-parse", "HEAD~1") + "\n"},
        {"base-report-unbound"}),
    # A base report from part of the suite would hide lost tests.
    "base-report-partial": (
        {"evidence/base-junit.xml": lambda spec: "<testsuites/>"},
        {"base-report-partial"}),
    "base-report-partial (an aliased deftest)": (
        {"evidence/base-commit": base_with({"test/ingest/a_test.clj": "(ns ingest.a-test)\n(t/deftest x 1)\n"})},
        {"base-report-partial"}),
    "base-report-partial (a defspec)": (
        {"evidence/base-commit": base_with({"test/ingest/p_test.clj": "(ns ingest.p-test)\n(defspec p 9 prop)\n"})},
        {"base-report-partial"}),
    # Only a file that defines a test is in the suite: like fixtures.clj, a
    # file that names deftest in a comment holds none.
    "base report needs no file without tests": (
        {"evidence/base-commit": base_with({"test/ingest/helpers.clj": (
            ";; use (deftest name ...)\n(ns ingest.helpers)\n"
            "(comment\n  (deftest scratch (is (= 1 (inc 0)))))\n")})},
        set()),
    # A reporter may name a namespace only as its testsuite, with no testcase.
    "base report names a class as a testsuite": (
        {"evidence/base-commit": base_with({"test/ingest/e_test.clj": "(ns ingest.e-test)\n(deftest e (is 1))\n"}),
         "evidence/base-junit.xml": ("</testsuites>", '<testsuite name="ingest.e-test"/></testsuites>')},
        set()),
    "base-report-missing": (
        {"evidence/base-junit.xml": None},
        {"base-report-missing"}),
    "branch-report-missing": (
        {"report.xml": None},
        {"branch-report-missing", "requirement-not-passing"}),
}


# Each case: edits that break a type rule -> text the error must contain.
INVALID = {
    "implicit boolean (YAML `no`)": ({"concept.md": ("tier: property", "tier: no")}, "`tier` is False"),
    "covers not a list": ({"concept.md": ("covers: [BR-1]", "covers: BR-1")}, "`covers` is 'BR-1'"),
    "malformed id": ({"concept.md": ("id: INV-2", "id: inv two")}, "`id` is 'inv two'"),
    "missing required field": ({"concept.md": ("    tier: property\n", "")}, "missing `tier`"),
    "unknown layer": ({"design.md": ("layer: domain", "layer: domian")}, "`layer` is 'domian'"),
    "number read from 1.10": ({"tasks.yaml": ("slice: S2", "slice: 1.10")}, "`slice` is 1.1"),
    "unknown component kind": ({"design.md": ("kind: policy", "kind: service")}, "`kind` is 'service'"),
    "record not a mapping": ({"tasks.yaml": ("- id: T3", "- T3\n- id: T4")}, "expected a mapping"),
    "message id not a string": ({"human-messages.jsonl": ('{"id": "0001"', '{"id": 1')}, "`id` is 1"),
    "duplicate record id": ({"human-messages.jsonl": ('{"id": "0002#2"', '{"id": "0002#1"')}, "duplicate record id"),
    "message line not a mapping": ({"human-messages.jsonl": ('{"id": "0001"', '7\n{"id": "0001"')}, "expected a mapping"),
}


def run_invalid(edits):
    """Apply edits to a copy of the clean fixture; return the InputError text."""
    with tempfile.TemporaryDirectory() as tmp:
        spec = prepare(tmp, edits)
        messages = spec / "human-messages.jsonl"
        try:
            trace_check.check(spec, [spec / "test"], [spec / "report.xml"],
                              records=trace_check.read_records(messages))
        except trace_check.InputError as e:
            assert cli([str(spec), "--human-messages", str(messages)]) == 2, "invalid input must exit 2"
            return str(e)
        raise AssertionError("invalid input was accepted")


def cli(args):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return trace_check.main(args)


def main():
    assert run({}) == set(), f"clean fixture has gaps: {run({})}"
    gap_kinds = {k.split(" (")[0] for k, (_, want) in CASES.items() if want}
    for name, (edits, want) in CASES.items():
        got = run(edits)
        assert got == want, f"{name}: want {sorted(want)}, got {sorted(got)}"

    assert run({}, label="ingest") == {"pinned-test-lost"}, \
        "a label found only inside the test id does not bind the approval"
    assert run({"human-messages.jsonl": ("Feature dedupe,", "Feature billing (namespace `ingest.core-test`),")},
               label="ingest") == {"pinned-test-lost"}, "a label found only inside a backticked namespace"
    _, _, layers, _ = trace_check.check(CLEAN, [CLEAN / "test"], [CLEAN / "report.xml"])
    assert layers == [["T1"], ["T2", "T3"]], f"task layers: {layers}"

    with tempfile.TemporaryDirectory() as tmp:
        spec = prepare(tmp)
        base = [str(spec), "--tests", str(spec / "test"), "--human-messages", str(spec / "human-messages.jsonl")]
        full = base + ["--report", str(spec / "report.xml"), "--base", "base", "--test-names", "clojure"]
        assert cli(full) == 0, "clean spec must exit 0"
        assert cli(full[:-2]) == 1, "with no --test-names, the base report cannot be shown full"
        assert cli(base + ["--base", "base"]) == 1, "missing evidence is a stage 5 gap"
        assert cli(base + ["--base", "base", "--stage", "3"]) == 0, "--stage 3 ignores stage 4 and 5 gaps"
        assert cli(base + ["--base", "base", "--stage", "4"]) == 1, \
            "with a base report, a run with no branch report is a gap"
        assert cli(base + ["--report", str(spec / "report.xml"), "--stage", "4"]) == 1, \
            "with no --base, the base report is unbound"
        (spec / "human-messages.jsonl").write_bytes(b'{"id": "\xff"}\n')
        assert cli(full) == 2, "a file that is not UTF-8 is unreadable input, not gaps"

    # The base may be the remote's default branch or a local one ahead of it.
    with tempfile.TemporaryDirectory() as tmp:
        spec = prepare(tmp, {"evidence/base-commit": branch_commit})
        git(spec, "branch", "ahead")
        assert check(spec, ["base", "ahead"]) == set(), "a base commit on either base ref is bound"

    # Make's rule: a code change after the suite run makes the branch report
    # stale; a spec edit (an ADR written after the run) does not.
    with tempfile.TemporaryDirectory() as tmp:
        spec = prepare(tmp)
        os.utime(spec / "report.xml", (1, 1))
        assert check(spec) == set(), "files in the feature folder are not the suite's inputs"
        (Path(tmp) / "core.clj").write_text("(ns core)\n")
        assert check(spec) == {"branch-report-stale"}, "an untracked code file newer than the report"

    # Two reports outside the feature folder: the run is as old as its older
    # report, and a report is not an input of its own run.
    with tempfile.TemporaryDirectory() as tmp:
        spec = prepare(tmp)
        reports = [Path(tmp) / "r1.xml", Path(tmp) / "r2.xml"]
        for t, f in zip((100, 300), reports):
            shutil.copy(spec / "report.xml", f)
            os.utime(f, (t, t))
        (Path(tmp) / "core.clj").write_text("(ns core)\n")
        os.utime(Path(tmp) / "core.clj", (200, 200))
        _, gaps, _, _ = trace_check.check(spec, [spec / "test"], reports, base_refs=["base"], test_names="clojure")
        stale = [Path(g.detail).name for g in gaps if g.kind == "branch-report-stale"]
        assert stale == ["core.clj"], f"stale: {stale}"

    # A file deleted after the run changed the code the run saw.
    with tempfile.TemporaryDirectory() as tmp:
        spec = prepare(tmp, {"evidence/base-commit": base_with({"../core.clj": "(ns core)\n"})})
        os.utime(spec / "report.xml", (1, 1))
        (Path(tmp) / "core.clj").unlink()
        assert "branch-report-stale" in check(spec), "a deleted file newer than the report"

    with tempfile.TemporaryDirectory() as tmp:
        bad = Path(tmp) / "spec"
        shutil.copytree(CLEAN, bad)
        (bad / "tasks.yaml").write_text("- id: [unclosed\n")
        assert cli([str(bad)]) == 2, "unreadable input must exit 2, not report gaps"

    for name, (edits, want) in INVALID.items():
        got = run_invalid(edits)
        assert want in got, f"{name}: want {want!r} in error, got {got!r}"

    print(f"ok: clean spec, {len(CASES)} mutations covering {len(gap_kinds)} gap kinds, "
          f"{len(INVALID)} invalid inputs, CLI exit codes")


if __name__ == "__main__":
    main()
