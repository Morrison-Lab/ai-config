#!/usr/bin/env python3
"""Tests for hooks/no-packed-sentences-in-chat.py; optional arg: hook path."""
import json
import os
import subprocess
import sys

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-packed-sentences-in-chat.py")
POST = "mcp__hearthbot__post_message"


def run(text, tool=POST, env=None):
    p = subprocess.run([sys.executable, HOOK], input=json.dumps(
        {"tool_name": tool, "tool_input": {"text": text}}),
        capture_output=True, text=True, timeout=20, env={**os.environ, **(env or {})})
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else {}
    return out.get("permissionDecision") == "deny", out.get("permissionDecisionReason", "")


CASES = [
    # The founding shape (Ezra, 2026-12-02): two sentences on one line.
    ("two sentences on a line deny",
     "Opened [#6342](https://github.com/o/r/pull/6342). It adds the audit.", True, {}),
    ("a question and its answer deny", "Is it merged? Yes.", True, {}),
    ("a bullet with two sentences denies", "- First point. Second point.", True, {}),
    ("a numbered item with two sentences denies", "1. Merged it. Then slid the tag.", True, {}),
    ("the second paragraph is checked",
     "All three are open.\n\nThe first is clean. The second waits on CI.", True, {}),
    ("edit_message is checked", "Done. Next is the gate.", True,
     {"tool": "mcp__hearthbot__edit_message"}),
    ("one sentence per line passes",
     "Opened [#6342](https://github.com/o/r/pull/6342).\nIt adds the audit.", False, {}),
    ("paragraph breaks pass", "First sentence.\n\nSecond sentence.", False, {}),
    ("an abbreviation passes", "It adds a section, e.g. for merge lists.", False, {}),
    ("a plural abbreviation before a numeral passes",
     "sds also has Bickel & Doksum Vols. I and II.", False, {}),
    ("a plural abbreviation before a number passes", "It redraws Figs. 3 and 4.", False, {}),
    ("a plural abbreviation that ends a sentence denies", "I read both Vols. Then I wrote it up.", True, {}),
    ("a plural abbreviation before the word I denies", "I added the Refs. I will push next.", True, {}),
    ("a plural abbreviation before CI denies", "I checked the Eqs. CI is green.", True, {}),
    ("a version and a time pass", "Checked v1.2.3 at 01:30 PT.", False, {}),
    ("a link target with dots passes", "See [the doc](https://x.y/a.b.md) for the rule.", False, {}),
    ("a code span passes", "Run `a.py. b.py` before pushing.", False, {}),
    ("a fenced block passes", "Type this:\n\n```\nmwc. ai-config#1. abc1234\n```", False, {}),
    ("a blockquote passes", "> Do this. Then that.\n\nDone.", False, {}),
    ("a quoted phrase passes", 'Ezra wrote "why? fix it." on the PR.', False, {}),
    ("a curly-quoted phrase passes", "He asked \u201cwhy? fix it.\u201d today.", False, {}),
    ("a table row passes", "| PR | State |\n| --- | --- |\n| #1 | Open. Clean. |", False, {}),
    ("a heading passes", "## Done. Next.\n\nAll merged.", False, {}),
    ("message_coordinator is not checked", "Done. Next is the gate.", False,
     {"tool": "mcp__hearthbot__message_coordinator"}),
    ("another tool is not checked", "Done. Next.", False, {"tool": "Bash"}),
    ("the override passes", "Done. Next.", False, {"env": {"ALLOW_PACKED_SENTENCES": "1"}}),
]


def main():
    failed = 0
    for name, text, want, kw in CASES:
        got, _ = run(text, **kw)
        if got != want:
            failed += 1
            print(f"FAIL: {name}: denied={got}, want {want}")
    denied, reason = run("Done. Next is the gate.\nOne. Two.")
    if not (denied and "Line 1" in reason and "1 more line" in reason and "ai-config#6332" in reason):
        failed += 1
        print(f"FAIL: the reason names the first line and counts the rest: {reason!r}")
    p = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True, timeout=20)
    if p.returncode != 0 or p.stdout.strip():
        failed += 1
        print("FAIL: bad input must fail open")
    total = len(CASES) + 2
    print(f"{total - failed}/{total} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
