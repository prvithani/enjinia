#!/usr/bin/env python3
"""Print the records the human made in Claude Code, as JSON lines
{id, time, question, answer}, each id once.

Usage: human_messages.py [PROJECTS_DIR] > FILE   (default ~/.claude/projects)

check_hook.py reads records() in memory; the output shows the lead the
id of a record to cite.
- A typed message: an entry `type: user` with `origin.kind: human`. Id is
  the entry's uuid; the question is empty.
- A gate answer (AskUserQuestion): an entry whose `toolUseResult` holds
  `questions` and `answers` and whose `permissionDecision.source` is the
  user's. Id is `<uuid>#<n>` for the n-th question.
Other sessions' messages (`origin.kind: peer`), tool results and gates the
human rejected are not records of the human.
"""
import json
import sys
from pathlib import Path


def entry_records(d):
    if not isinstance(d, dict) or d.get("type") != "user" or "uuid" not in d:
        return
    base = {"time": d.get("timestamp", "")}
    if (d.get("origin") or {}).get("kind") == "human":
        c = (d.get("message") or {}).get("content")
        if isinstance(c, list):
            c = "\n".join(p.get("text") or "" for p in c if isinstance(p, dict) and p.get("type") == "text")
        if isinstance(c, str):
            yield {"id": d["uuid"], **base, "question": "", "answer": c}
        return
    gate = d.get("toolUseResult")
    by_user = str((d.get("permissionDecision") or {}).get("source", "")).startswith("user")
    if by_user and isinstance(gate, dict) and isinstance(gate.get("answers"), dict):
        for n, q in enumerate(gate.get("questions") or [], 1):
            answer = gate["answers"].get(q.get("question")) if isinstance(q, dict) else None
            if isinstance(answer, str):
                yield {"id": f"{d['uuid']}#{n}", **base, "question": q["question"], "answer": answer}


def records(projects):
    seen = set()
    for f in sorted(Path(projects).glob("*/*.jsonl")):
        for line in f.open(errors="replace"):
            if '"human"' not in line and '"answers"' not in line:
                continue
            try:
                d = json.loads(line)
            except json.JSONDecodeError:
                continue
            for r in entry_records(d):
                if r["id"] not in seen:
                    seen.add(r["id"])
                    yield r


if __name__ == "__main__":
    for r in records(sys.argv[1] if len(sys.argv) > 1 else Path.home() / ".claude/projects"):
        print(json.dumps(r))
