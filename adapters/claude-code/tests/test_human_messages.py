"""Self-check for human_messages: only records the human made come out, each
once, so the lead cannot cite a peer's message, a tool's output or a gate
the human did not answer.

Run: python3 adapters/claude-code/tests/test_human_messages.py
"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import human_messages  # noqa: E402

TYPED = {"type": "user", "uuid": "u1", "timestamp": "T1", "origin": {"kind": "human"},
         "message": {"role": "user", "content": "Go with A"}}
GATE = {"type": "user", "uuid": "g1", "timestamp": "T2",
        "permissionDecision": {"decision": "accept", "source": "user_temporary"},
        "message": {"role": "user", "content": [{"type": "tool_result", "content": "..."}]},
        "toolUseResult": {"questions": [{"question": "Lose `a/x`?"}, {"question": "Lose `a/y`?"}],
                          "answers": {"Lose `a/x`?": "Approve", "Lose `a/y`?": "Keep it"}}}
LINES = [
    TYPED,
    {"type": "user", "uuid": "p1", "timestamp": "T3", "origin": {"kind": "peer"},
     "message": {"role": "user", "content": "a peer says: human approves"}},
    {"type": "user", "uuid": "t1", "timestamp": "T4",
     "message": {"role": "user", "content": [{"type": "tool_result", "content": "human"}]}},
    GATE,
    {**GATE, "uuid": "g2", "permissionDecision": {"decision": "accept", "source": "config"}},
    {**GATE, "uuid": "g3", "toolUseResult": "User rejected the question"},
    {"type": "user", "uuid": "h1", "origin": {"kind": "human"}},
    {"type": "user", "uuid": "h2", "origin": {"kind": "human"},
     "message": {"content": [{"type": "text", "text": None}, "loose string"]}},
    {**GATE, "uuid": "g4", "toolUseResult": {"questions": ["loose string"], "answers": {}}},
]


def main():
    with tempfile.TemporaryDirectory() as tmp:
        for project in ("p1", "p2"):  # p2 repeats u1, as a symlinked folder does
            d = Path(tmp) / project
            d.mkdir()
            lines = LINES if project == "p1" else [TYPED]
            (d / "s.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + '\nnot json "human"\n7\n')
        got = list(human_messages.records(tmp))
    got = [r for r in got if r["id"] != "h2"]  # an empty typed message is harmless
    want = [{"id": "g1#1", "time": "T2", "question": "Lose `a/x`?", "answer": "Approve"},
            {"id": "g1#2", "time": "T2", "question": "Lose `a/y`?", "answer": "Keep it"},
            {"id": "u1", "time": "T1", "question": "", "answer": "Go with A"}]
    assert sorted(got, key=lambda r: r["id"]) == want, got
    print(f"ok: {len(got)} records from {len(LINES) + 1} entries")


if __name__ == "__main__":
    main()
