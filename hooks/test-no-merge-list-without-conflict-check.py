#!/usr/bin/env python3
"""Tests for hooks/no-merge-list-without-conflict-check.py; optional arg: hook path."""
import json
import os
import subprocess
import sys
import tempfile

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-merge-list-without-conflict-check.py")
POST = "mcp__hearthbot__post_message"
TWO_READY = (
    "### MERGE ORDER\n\n"
    "1. [ai-config#6342](https://github.com/Morrison-Lab/ai-config/pull/6342) is ready for merge.\n"
    "2. [ai-config#6344](https://github.com/Morrison-Lab/ai-config/pull/6344) is ready for merge.\n"
)


def user(text):
    return {"type": "user", "message": {"role": "user", "content": text}}


def call(cid, command):
    return {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": cid, "name": "Bash", "input": {"command": command}}]}}


def result(cid, text="ok", error=False):
    return {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": cid, "content": text, "is_error": error}]}}


def transcript(*records):
    fh = tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8")
    with fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")
    return fh.name


def run(text, records=(), tool=POST, env=None):
    path = transcript(user("list the merge order"), *records)
    try:
        p = subprocess.run([sys.executable, HOOK], input=json.dumps(
            {"tool_name": tool, "tool_input": {"text": text}, "transcript_path": path}),
            capture_output=True, text=True, timeout=20, env={**os.environ, **(env or {})})
    finally:
        os.unlink(path)
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else {}
    return out.get("permissionDecision") == "deny", out.get("permissionDecisionReason", "")


OVERLAP = (call("c1", "python3 scripts/pr-overlap.py -R Morrison-Lab/ai-config"), result("c1"))
CASES = [
    ("two PRs listed with no comparison deny", TWO_READY, (), True, {}),
    ("two ready PRs in prose deny",
     "ai-config#6342 is ready for merge, and ai-config#6344 is ready for merge too.", (), True, {}),
    ("a merge list heading with two bare refs denies",
     "Merge list: #6342 then #6344.", (), True, {}),
    ("message_coordinator is checked", TWO_READY, (), True, {"tool": "mcp__hearthbot__message_coordinator"}),
    ("an overlap run for the repo passes", TWO_READY, OVERLAP, False, {}),
    ("an overlap run with no -R passes", TWO_READY,
     (call("c1", "python3 scripts/pr-overlap.py"), result("c1")), False, {}),
    ("a pairwise merge-tree passes", TWO_READY,
     (call("c1", "git merge-tree --write-tree origin/a origin/b"), result("c1")), False, {}),
    ("an overlap run for another repo denies", TWO_READY,
     (call("c1", "python3 scripts/pr-overlap.py -R Morrison-Lab/lds"), result("c1")), True, {}),
    ("an overlap run that errored denies", TWO_READY,
     (call("c1", "python3 scripts/pr-overlap.py -R Morrison-Lab/ai-config"), result("c1", "boom", True)),
     True, {}),
    ("an overlap run before the user's last message denies", TWO_READY,
     (*OVERLAP, user("and now?")), True, {}),
    ("one PR is not a list",
     "[ai-config#6342](https://github.com/Morrison-Lab/ai-config/pull/6342) is ready for merge.",
     (), False, {}),
    ("the same PR named twice is one PR",
     "ai-config#6342 is ready for merge. Link: [#6342](https://github.com/x/ai-config/pull/6342) is ready for merge.",
     (), False, {}),
    ("unverified states pass",
     "ai-config#6342 and ai-config#6344 are ready for merge, cross-PR conflicts unverified.", (), False, {}),
    ("two PRs named without merge wording pass", "I opened #6342 and #6344 today.", (), False, {}),
    ("a negated claim passes", "#6342 and #6344 are not ready for merge yet.", (), False, {}),
    ("one PR linked under a URL of another repo name is still one PR",
     "[ai-config#6342](https://github.com/o/r/pull/6342) is ready for merge.", (), False, {}),
    ("a code span passes", "The hook catches `#6342 is ready for merge, #6344 is ready for merge`.", (), False, {}),
    ("another tool passes", TWO_READY, (), False, {"tool": "Bash"}),
    ("the override passes", TWO_READY, (), False,
     {"env": {"ALLOW_MERGE_LIST_WITHOUT_CONFLICT_CHECK": "1"}}),
]


def main():
    failed = 0
    for name, text, records, want, kw in CASES:
        got, _ = run(text, records, **kw)
        if got != want:
            failed += 1
            print(f"FAIL: {name}: denied={got}, want {want}")
    denied, reason = run(TWO_READY)
    if not (denied and "ai-config#6342" in reason and "pr-overlap.py" in reason and "ai-config#6330" in reason):
        failed += 1
        print(f"FAIL: the reason names the PRs and the fix: {reason!r}")
    p = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True, timeout=20)
    if p.returncode != 0 or p.stdout.strip():
        failed += 1
        print("FAIL: bad input must fail open")
    total = len(CASES) + 2
    print(f"{total - failed}/{total} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
