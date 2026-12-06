#!/usr/bin/env python3
"""Derive the traceability matrix of one feature spec and fail on gaps.

Usage:
  trace_check.py SPEC_DIR [--tests DIR]... [--report JUNIT_XML]...
                 [--human-messages FILE] [--base REF]... [--stage N]
                 [--layers FILE] [--test-names LANGUAGE]

Formats read from SPEC_DIR (see tests/fixtures/clean for an example):
  requirements.md  list items `- BR-1: text`. Any `PREFIX-n` id. `NG-` ids
                   (non-goals) need no coverage, but each says what the base
                   does in its area: `(base: file:line and tests | none
                   found: what was searched)`.
  concept.md       a ```yaml block with `invariants:`, each
                   {id, covers: [req ids], tier: formal|property|example,
                   model: path (formal tier only, relative to SPEC_DIR)}.
  design.md        a ```yaml block with `components:`, each
                   {name, layer, owns: [entities], depends_on: [names],
                   realizes: [req or invariant ids], kind, enforces:
                   [invariant ids], ...}. Once components exist, every
                   invariant needs a component that enforces it.
                   With a formal invariant, also `model_cases:`, each
                   {case, model, decision}. A case whose model is not the
                   file:line of an existing line (for example `none`) needs
                   a decision that cites the human.
  tasks.yaml       list of {id, slice, depends_on, covers, tests, ...}.
  adr/*.md         `Status: accepted (user <id>)` cites the human's
                   decision. Any other status (auto, proposed) is not one.
  evidence/base-junit.xml  the full suite's JUnit report on the base. A test
                   that passes there and fails, is skipped or is absent in
                   --report is a gap, unless an accepted ADR cites an answer
                   `approve` to a question that holds the test's `class/name`
                   in backticks and the feature label (SPEC_DIR's name) as a
                   whole token (not part of `a.b`, `a-b` or `a/b`). The
                   report must name every test class of the base commit's
                   --tests files (--test-names).
  evidence/base-commit  the full sha of the commit the base report ran on.
                   It must be HEAD's merge base nearest HEAD among --base, in
                   the repository of the first --tests directory: an older
                   base would miss the tests the base branch added since.
Every --report must be newer than each file outside SPEC_DIR that the
branch changes in the working tree (make's rule; the suite reads no spec).
A deleted file counts by its nearest existing folder, whose mtime the
delete changed.
Tests: Clojure `(deftest ^{:covers [:BR-1 :INV-2]} name ...)` under --tests.
Report: JUnit XML; a test passes if its testcase has no failure, error or
skip.
Citations: every `(user <id>)` in a *.md under SPEC_DIR names a record of
--human-messages: JSON lines {id, time, question, answer}, written by the
adapter from records the human made (a typed message has an empty
question). Ids are unique.

--base may repeat: the remote's and the local default branch can differ.
--stage N fails only on gaps owned by stages 1..N (default 5).
--test-names names the language of the --tests files, a key of TEST_NAMES.
--layers names a YAML file `layers: [names]` and
`forbidden: [[from_layer, to_layer], ...]`.
Records are type-checked (SCHEMAS); a wrong type, missing field or unknown
value exits 2 with every problem listed, so YAML's implicit typing (`no`
read as false, `1.10` as 1.1) fails loudly.
Exit 0 when no gap, 1 on gaps, 2 on unreadable input.
"""
import argparse
import json
import subprocess
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

DEFAULT_LAYERS = Path(__file__).resolve().parents[1] / "packs/backend/layers.yaml"
REQ_ITEM = re.compile(r"^\s*[-*]\s+([A-Z][A-Z0-9]*-\d+)\s*:")
YAML_FENCE = re.compile(r"^```ya?ml\s*\n(.*?)^```", re.M | re.S)
CITE = re.compile(r"\(user ([^\s()]+)\)")
ADR_STATUS = re.compile(r"^Status:(.*)$", re.M)
DEFTEST = re.compile(r"\(deftest\s+\^\{[^}]*:covers\s+\[([^\]]*)\][^}]*\}\s+([^\s()]+)")


ID = re.compile(r"^[A-Z][A-Z0-9]*-\d+$")


def clojure_holds_tests(text):
    """True when text defines a test outside `;` lines and `(comment ...)` forms."""
    text = re.sub(r"(?m)^\s*;.*", "", text)
    # ponytail: counts parens inside strings too; a real reader if that misleads.
    while m := re.search(r"\(comment[\s)]", text):
        depth = 0
        for end in range(m.start(), len(text)):
            depth += {"(": 1, ")": -1}.get(text[end], 0)
            if depth == 0:
                break
        text = text[:m.start()] + text[end + 1:]
    return bool(re.search(r"\((?:[^\s()/]+/)?(?:deftest|defspec)\s", text))


# Per language a `check:` entry names in `test_names` (mechanism; the pack says
# which to use): (test file suffixes, text -> holds a test, path under a test
# dir -> the class name a JUnit report gives its tests).
TEST_NAMES = {
    "clojure": ((".clj", ".cljc"), clojure_holds_tests,
                lambda rel: rel.with_suffix("").as_posix().replace("/", ".").replace("_", "-")),
}

# Per record kind: field -> (type, required). "ids" is a list of requirement or
# invariant ids; "names" a list of strings; a set is an allowed-values enum.
SCHEMAS = {
    "invariant": {"id": ("id", True), "covers": ("ids", True),
                  "tier": ({"formal", "property", "example"}, True), "model": ("str", False)},
    "component": {"name": ("str", True), "layer": ("layer", True), "owns": ("names", False),
                  "depends_on": ("names", False), "realizes": ("ids", False),
                  "kind": ({"mechanism", "policy", "glue"}, False), "enforces": ("ids", False)},
    "model_case": {"case": ("str", True), "model": ("str", True), "decision": ("str", False)},
    "record": {"id": ("str", True), "time": ("str", True), "question": ("str", True),
               "answer": ("str", True)},
    "task": {"id": ("str", True), "slice": ("str", False), "depends_on": ("names", False),
             "covers": ("ids", False), "tests": ("names", False)},
    "check": {"repo": ("str", True), "branch": ("str", True), "tests": ("names", False),
              "layers": ("str", False), "test_names": (set(TEST_NAMES), False)},
}


class InputError(Exception):
    """Malformed spec input: wrong types, missing fields, unknown values."""


def validate(kind, records, where, layers):
    """Raise InputError listing every field that breaks SCHEMAS[kind]."""
    if not isinstance(records, list):
        raise InputError(f"{where}: expected a list of {kind}s, got {type(records).__name__}")
    errors = []
    for n, rec in enumerate(records):
        at = f"{where}: {kind} #{n + 1}"
        if not isinstance(rec, dict):
            errors.append(f"{at}: expected a mapping, got {rec!r}")
            continue
        for field, (typ, required) in SCHEMAS[kind].items():
            if field not in rec or rec[field] is None:
                if required:
                    errors.append(f"{at}: missing `{field}`")
                continue
            v = rec[field]
            ok = (isinstance(v, str) and bool(ID.match(v)) if typ == "id" else
                  isinstance(v, str) if typ == "str" else
                  v in layers if typ == "layer" else
                  isinstance(v, list) and all(isinstance(x, str) and (typ == "names" or ID.match(x)) for x in v)
                  if typ in ("ids", "names") else
                  v in typ)
            if not ok:
                want = (f"one of {sorted(layers)}" if typ == "layer" else
                        f"one of {sorted(typ)}" if isinstance(typ, set) else
                        {"id": "an id like BR-1", "str": "a string",
                         "ids": "a list of ids like [BR-1]", "names": "a list of strings"}[typ])
                errors.append(f"{at}: `{field}` is {v!r}; expected {want}")
    if errors:
        raise InputError("\n".join(errors))
    return records


class Gap:
    def __init__(self, stage, kind, detail):
        self.stage, self.kind, self.detail = stage, kind, detail

    def __repr__(self):
        return f"stage {self.stage} {self.kind}: {self.detail}"


def yaml_key(path, key):
    """The value of `key` from the first ```yaml block in `path` that has it."""
    if not path.exists():
        return []
    for block in YAML_FENCE.findall(path.read_text()):
        data = yaml.safe_load(block)
        if isinstance(data, dict) and key in data:
            return data[key] or []
    return []


def read_requirements(path):
    """[(id, text)]; an item's text runs on over its indented lines."""
    if not path.exists():
        return []
    items, in_item = [], False
    for line in path.read_text().splitlines():
        if m := REQ_ITEM.match(line):
            items.append([m.group(1), line])
            in_item = True
        elif in_item and line.startswith((" ", "\t")) and line.strip():
            items[-1][1] += " " + line.strip()
        else:
            in_item = False
    return [tuple(i) for i in items]


def read_records(path):
    """The human's records in a JSON lines file; None when no file is given."""
    if path is None:
        return None
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def index_records(records):
    """{id: record}; None when no records are given."""
    if records is None:
        return None
    validate("record", records, "human messages", set())
    if dup := duplicates([r["id"] for r in records]):
        raise InputError(f"human messages: duplicate record id {', '.join(dup)}")
    return {r["id"]: r for r in records}


def approved_questions(spec, records):
    """Questions the human answered `approve`, cited by an accepted ADR."""
    out = []
    for f in sorted((spec / "adr").glob("*.md")):
        status = ADR_STATUS.search(f.read_text())
        if status and re.match(r"\s*accepted(\s|\(|$)", status.group(1)):
            out += [records[i]["question"] for i in CITE.findall(status.group(1))
                    if i in records and records[i]["answer"].strip().casefold() == "approve"]
    return out


def git(where, *args):
    return subprocess.run(["git", "-C", str(where), *args], capture_output=True, text=True)


def nearest_base(where, base_refs):
    """HEAD's merge base nearest HEAD among base_refs; None when it has none.
    A local default branch ahead of origin gives a newer base than origin."""
    bases = [b for r in base_refs if (b := git(where, "merge-base", "HEAD", r).stdout.strip())]
    return min(bases, key=lambda b: int(git(where, "rev-list", "--count", f"{b}..HEAD").stdout), default=None)


def base_commit(spec, test_dirs, base_refs):
    """(sha, None) when evidence/base-commit is nearest_base; else (None, why)."""
    f = spec / "evidence" / "base-commit"
    if not f.exists():
        return None, "no evidence/base-commit"
    if not base_refs or not test_dirs:
        return None, "needs --base and --tests"
    sha = f.read_text().strip()
    if not re.fullmatch(r"[0-9a-f]{40}([0-9a-f]{24})?", sha):
        return None, f"evidence/base-commit is not a full commit sha: {sha[:40]!r}"
    base = nearest_base(test_dirs[0], base_refs)
    if sha != base:
        return None, f"{sha} is not the merge base of HEAD and {' or '.join(base_refs)} ({base})"
    return sha, None


def branch_changes(where, base_refs):
    """Files the branch changes in the working tree, from nearest_base or from
    HEAD (a file put back to its base content still differs from HEAD);
    None when it has none. Untracked files count: `git add x && git commit`
    leaves x untracked when a hook runs. A rename counts as a delete and an
    add, because a move keeps the file's mtime."""
    top = Path(git(where, "rev-parse", "--show-toplevel").stdout.strip())
    base = nearest_base(where, base_refs)
    if base is None:
        return None
    names = (git(top, "diff", "-z", "--name-only", "--no-renames", base).stdout +
             git(top, "diff", "-z", "--name-only", "--no-renames", "HEAD").stdout +
             git(top, "ls-files", "-z", "--others", "--exclude-standard").stdout)
    return [top / n for n in dict.fromkeys(names.split("\0")) if n]


def test_classes(sha, test_dirs, test_names):
    """Class names of the test files under test_dirs at commit sha."""
    suffixes, holds_tests, classname = TEST_NAMES[test_names]
    top = Path(git(test_dirs[0], "rev-parse", "--show-toplevel").stdout.strip()).resolve()
    out = set()
    for d in test_dirs:
        rel = Path(d).resolve().relative_to(top)
        tree = git(top, "ls-tree", "-r", "-z", "--name-only", sha, "--", rel.as_posix()).stdout
        names = [n for n in tree.split("\0") if n.endswith(suffixes)]
        out |= {classname(Path(n).relative_to(rel)) for n, text in zip(names, blobs(top, sha, names))
                if holds_tests(text)}
    return out


def blobs(top, sha, names):
    """The text of each file in names at commit sha, read by one git process."""
    data = subprocess.run(["git", "-C", str(top), "cat-file", "--batch"], capture_output=True,
                          input="".join(f"{sha}:{n}\n" for n in names).encode()).stdout
    out, pos = [], 0
    for _ in names:
        head = data.index(b"\n", pos)
        size = int(data[pos:head].split()[2])
        out.append(data[head + 1:head + 1 + size].decode(errors="replace"))
        pos = head + 2 + size
    return out


def mtime(f):
    """f's mtime; for a deleted file, its nearest existing folder's."""
    while not f.exists():
        f = f.parent
    return f.stat().st_mtime


def read_tests(dirs):
    """{test name: [covered ids]} from Clojure deftest metadata."""
    tests = {}
    for d in dirs:
        for f in sorted(Path(d).rglob("*.clj*")):
            for covers, name in DEFTEST.findall(f.read_text()):
                ids = [t.lstrip(":") for t in covers.split()]
                tests.setdefault(name, []).append(ids)
    return tests


def read_report(files, by_class=False):
    """{test name: passed} from JUnit XML; keys are "class/name" when by_class.
    A skipped test has not passed."""
    result = {}
    for f in files:
        for case in ET.parse(f).getroot().iter("testcase"):
            failed = any(case.find(t) is not None for t in ("failure", "error", "skipped"))
            name = f"{case.get('classname')}/{case.get('name')}" if by_class else case.get("name")
            result[name] = result.get(name, True) and not failed
    return result


def topo_layers(deps):
    """Layers of a {node: [deps]} graph; raises ValueError naming a cycle's nodes."""
    remaining = {n: set(ds) for n, ds in deps.items()}
    layers = []
    while remaining:
        ready = sorted(n for n, ds in remaining.items() if not ds & remaining.keys())
        if not ready:
            raise ValueError(sorted(remaining))
        layers.append(ready)
        for n in ready:
            del remaining[n]
    return layers


def duplicates(ids):
    seen, dup = set(), set()
    for i in ids:
        (dup if i in seen else seen).add(i)
    return sorted(dup)


def check_graph(stage, what, deps):
    """Unknown references and cycles in a {node: [deps]} graph."""
    gaps = [Gap(stage, f"{what}-unknown-dependency", f"{n} -> {d}")
            for n, ds in deps.items() for d in ds if d not in deps]
    known = {n: [d for d in ds if d in deps] for n, ds in deps.items()}
    layers = []
    try:
        layers = topo_layers(known)
    except ValueError as e:
        gaps.append(Gap(stage, f"{what}-cycle", ", ".join(e.args[0])))
    return gaps, layers


def check(spec, test_dirs=(), reports=(), layers_file=DEFAULT_LAYERS, records=None, base_refs=(),
          test_names=None):
    """Return (rows, gaps, task_layers, cited). Rows are matrix rows, one per
    requirement; records are the human's (read_records), None when not given;
    cited are the records the spec cites."""
    spec = Path(spec)
    req_items = read_requirements(spec / "requirements.md")
    reqs = [r for r, _ in req_items]
    invs = yaml_key(spec / "concept.md", "invariants")
    comps = yaml_key(spec / "design.md", "components")
    model_cases = yaml_key(spec / "design.md", "model_cases")
    tasks_path = spec / "tasks.yaml"
    tasks = (yaml.safe_load(tasks_path.read_text()) or []) if tasks_path.exists() else []
    tests = read_tests(test_dirs)
    report = read_report(reports)
    rules = yaml.safe_load(Path(layers_file).read_text()) or {}
    layer_names = set(rules.get("layers", []))
    forbidden = {tuple(e) for e in rules.get("forbidden", [])}
    validate("invariant", invs, "concept.md", layer_names)
    validate("component", comps, "design.md", layer_names)
    validate("model_case", model_cases, "design.md", layer_names)
    validate("task", tasks, "tasks.yaml", layer_names)

    gaps = []
    inv_ids = [i["id"] for i in invs]
    known_ids = set(reqs) | set(inv_ids)
    gaps += [Gap(1, "duplicate-id", i) for i in duplicates(reqs + inv_ids)]
    gaps += [Gap(1, "non-goal-unchecked", r) for r, text in req_items
             if r.startswith("NG-") and not re.search(r"\(base:\s*[^\s)]", text)]

    # Stage 1 on: every citation of the human names a record the human made.
    records = index_records(records)
    cites = [(f.relative_to(spec), i) for f in sorted(spec.rglob("*.md")) for i in CITE.findall(f.read_text())]
    if records is None:
        records = {}
        if cites:
            gaps.append(Gap(1, "human-messages-missing", f"{len(cites)} citation(s), no --human-messages"))
    else:
        gaps += [Gap(1, "record-not-found", f"{f}: {i}") for f, i in cites if i not in records]
    cited = [records[i] for i in sorted({i for _, i in cites}) if i in records]

    # Stage 2: invariants.
    covers_of = {i["id"]: i.get("covers") or [] for i in invs}
    for i in invs:
        gaps += [Gap(2, "invariant-covers-unknown", f"{i['id']} -> {r}")
                 for r in covers_of[i["id"]] if r not in reqs]
        if i.get("tier") == "formal" and not (i.get("model") and (spec / i["model"]).exists()):
            gaps.append(Gap(2, "formal-without-model", i["id"]))

    def expand(ids):
        """Requirement ids reached by `ids` directly or through invariants."""
        out = set()
        for x in ids:
            out.add(x)
            out.update(covers_of.get(x, []))
        return out

    # Stage 3: components and tests.
    comp_deps = {c["name"]: c.get("depends_on") or [] for c in comps}
    graph_gaps, _ = check_graph(3, "component", comp_deps)
    gaps += graph_gaps
    gaps += [Gap(3, "duplicate-component", n) for n in duplicates([c["name"] for c in comps])]
    layer_of = {c["name"]: c.get("layer") for c in comps}
    for c in comps:
        for d in c.get("depends_on") or []:
            if (layer_of[c["name"]], layer_of.get(d)) in forbidden:
                gaps.append(Gap(3, "forbidden-layer-dependency",
                                f"{c['name']} ({layer_of[c['name']]}) -> {d} ({layer_of.get(d)})"))
        realizes = c.get("realizes") or []
        if not realizes:
            gaps.append(Gap(3, "component-realizes-nothing", c["name"]))
        gaps += [Gap(3, "component-realizes-unknown", f"{c['name']} -> {r}")
                 for r in realizes if r not in known_ids]
    owners = {}
    for c in comps:
        for e in c.get("owns") or []:
            owners.setdefault(e, []).append(c["name"])
    gaps += [Gap(3, "entity-has-several-owners", f"{e}: {', '.join(cs)}")
             for e, cs in sorted(owners.items()) if len(cs) > 1]
    gaps += [Gap(3, "ambiguous-test-name", n) for n, v in tests.items() if len(v) > 1]
    test_covers = {n: sorted({i for ids in v for i in ids}) for n, v in tests.items()}
    for n, ids in test_covers.items():
        gaps += [Gap(3, "test-covers-unknown", f"{n} -> {i}") for i in ids if i not in known_ids]
    for i in inv_ids:
        if not any(i in ids for ids in test_covers.values()):
            gaps.append(Gap(3, "invariant-without-test", i))
    enforced = {i for c in comps for i in c.get("enforces") or []}
    if comps:
        gaps += [Gap(3, "invariant-not-enforced", i) for i in inv_ids if i not in enforced]
    for c in comps:
        gaps += [Gap(3, "component-enforces-unknown", f"{c['name']} -> {i}")
                 for i in c.get("enforces") or [] if i not in inv_ids]

    def in_model(where):
        """True when `where` is file:line of an existing line under SPEC_DIR."""
        m = re.fullmatch(r"(.+):(\d+)", where)
        f = m and spec / m.group(1)
        return bool(f and f.is_file() and 1 <= int(m.group(2)) <= len(f.read_text().splitlines()))

    if comps and any(i.get("tier") == "formal" for i in invs) and not model_cases:
        gaps.append(Gap(3, "model-coverage-missing", "design.md has no model_cases"))
    gaps += [Gap(3, "model-case-not-decided", c["case"]) for c in model_cases
             if not in_model(c["model"]) and not CITE.search(c.get("decision") or "")]

    # Stage 4: tests pinned on the base.
    base_path = spec / "evidence" / "base-junit.xml"
    if not base_path.exists():
        gaps.append(Gap(4, "base-report-missing", str(base_path.relative_to(spec))))
    elif not reports:
        gaps.append(Gap(4, "branch-report-missing", "a base report but no --report"))
    else:
        sha, why = base_commit(spec, test_dirs, base_refs)
        if why:
            gaps.append(Gap(4, "base-report-unbound", why))
        else:
            root = ET.parse(base_path).getroot()
            in_base = ({c.get("classname") for c in root.iter("testcase")} |
                       {s.get("name") for s in root.iter("testsuite")})
            missing = (sorted(test_classes(sha, test_dirs, test_names) - in_base) if test_names else
                       ["no --test-names, so the test files are unknown"])
            gaps += [Gap(4, "base-report-partial", c) for c in missing]
            oldest = min(Path(r).stat().st_mtime for r in reports)
            inputs = {Path(r).resolve() for r in reports}
            gaps += [Gap(4, "branch-report-stale", str(f)) for f in branch_changes(test_dirs[0], base_refs) or []
                     if f.resolve() not in inputs and spec.resolve() not in f.resolve().parents
                     and mtime(f) > oldest]
        # The label binds an approval to this feature. A test id or namespace
        # may hold it as a part (`ingest.core-test`), which does not count.
        label = re.compile(rf"(?<![\w./-]){re.escape(spec.resolve().name)}(?![\w/-]|\.\w)")
        questions = approved_questions(spec, records)
        def cleared(test_id):
            return any(f"`{test_id}`" in q and label.search(q) for q in questions)
        branch = read_report(reports, by_class=True)
        gaps += [Gap(4, "pinned-test-lost", n) for n, ok in sorted(read_report([base_path], by_class=True).items())
                 if ok and not branch.get(n) and not cleared(n)]

    # Stage 4: tasks.
    task_deps = {t["id"]: t.get("depends_on") or [] for t in tasks}
    task_gaps, task_layers = check_graph(4, "task", task_deps)
    gaps += task_gaps
    gaps += [Gap(4, "duplicate-task", n) for n in duplicates([t["id"] for t in tasks])]
    for t in tasks:
        covers = t.get("covers") or []
        if not covers:
            gaps.append(Gap(4, "task-covers-nothing", t["id"]))
        gaps += [Gap(4, "task-covers-unknown", f"{t['id']} -> {c}") for c in covers if c not in known_ids]
        gaps += [Gap(4, "task-test-missing", f"{t['id']} -> {n}")
                 for n in t.get("tests") or [] if n not in tests]

    # Matrix rows; per-requirement gaps for stages 3-5.
    rows = []
    for r in reqs:
        row_invs = [i for i in inv_ids if r in covers_of[i]]
        row_comps = [c["name"] for c in comps if r in expand(c.get("realizes") or [])]
        row_tests = sorted(n for n, ids in test_covers.items() if r in expand(ids))
        row_tasks = [t["id"] for t in tasks if r in expand(t.get("covers") or [])]
        missing = [n for n in row_tests if n not in report]
        failing = [n for n in row_tests if report.get(n) is False]
        evidence = ("fail: " + ", ".join(failing) if failing else
                    "missing: " + ", ".join(missing) if missing else
                    "pass" if row_tests else "")
        rows.append([r, row_invs, row_comps, row_tests, row_tasks, evidence])
        if r.startswith("NG-"):
            continue
        if not row_comps:
            gaps.append(Gap(3, "requirement-without-component", r))
        if not row_tests:
            gaps.append(Gap(3, "requirement-without-test", r))
        if not row_tasks:
            gaps.append(Gap(4, "requirement-without-task", r))
        if row_tests and evidence != "pass":
            gaps.append(Gap(5, "requirement-not-passing", f"{r}: {evidence}"))
    return rows, gaps, task_layers, cited


def render(rows):
    head = ["Requirement", "Invariants", "Components", "Tests", "Tasks", "Evidence"]
    cell = lambda v: (", ".join(v) if isinstance(v, list) else v) or "-"
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    lines += ["| " + " | ".join(cell(v) for v in row) + " |" for row in rows]
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("spec")
    p.add_argument("--tests", action="append", default=[])
    p.add_argument("--report", action="append", default=[])
    p.add_argument("--human-messages")
    p.add_argument("--base", action="append", default=[])
    p.add_argument("--stage", type=int, default=5, choices=range(1, 6))
    p.add_argument("--layers", default=DEFAULT_LAYERS)
    p.add_argument("--test-names", choices=sorted(TEST_NAMES))
    a = p.parse_args(argv)
    try:
        rows, gaps, layers, cited = check(a.spec, a.tests, a.report, a.layers, read_records(a.human_messages),
                                          a.base, a.test_names)
    except InputError as e:
        print(f"trace-check: invalid input:\n{e}", file=sys.stderr)
        return 2
    except (OSError, UnicodeDecodeError, yaml.YAMLError, ET.ParseError, json.JSONDecodeError) as e:
        print(f"trace-check: cannot read input: {e!r}", file=sys.stderr)
        return 2
    print(render(rows))
    if layers:
        print("\nTask layers:")
        for n, layer in enumerate(layers):
            print(f"  {n}: {', '.join(layer)}")
    if cited:
        print("\nDecisions of the human cited here (check them at the next gate):")
        for r in cited:
            print(f"  {r['id']} {r['time']}: {r['question'] or '(typed)'} -> {r['answer']}")
    active = [g for g in gaps if g.stage <= a.stage]
    print(f"\n{len(active)} gap(s) through stage {a.stage}.")
    for g in sorted(active, key=lambda g: (g.stage, g.kind, g.detail)):
        print(f"  {g!r}")
    return 1 if active else 0


if __name__ == "__main__":
    sys.exit(main())
