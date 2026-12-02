#!/usr/bin/env python3
"""Tests for hooks/no-one-branch-limit-claim.py; optional arg: hook path."""
import json
import os
import subprocess
import sys

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-one-branch-limit-claim.py")
POST = "mcp__hearthbot__post_message"


def run(text, tool=POST, env=None):
    p = subprocess.run([sys.executable, HOOK], input=json.dumps(
        {"tool_name": tool, "tool_input": {"text": text}}),
        capture_output=True, text=True, timeout=20, env={**os.environ, **(env or {})})
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else {}
    return out.get("permissionDecision") == "deny"


CASES = [
    # The founding claim's shape (bias-variance thread, 2026-12-01).
    ("the founding claim denies", "This conversation can only push one branch, so I put it on the PR's branch.", True, {}),
    ("the founding sentence verbatim denies", "This conversation can push only one branch", True, {}),
    ("can push only to its own branch denies", "I can push only to its own branch here.", True, {}),
    ("one branch per thread denies", "Threads get one branch per thread, so this waits.", True, {}),
    ("limited to the assigned branch denies", "I'm limited to the assigned branch.", True, {}),
    ("can't create another branch denies", "I can't create another branch from here.", True, {}),
    ("curly apostrophe denies", "I can\u2019t push to a second branch.", True, {}),
    ("asking permission for a second branch denies", "I need your permission to create a second branch.", True, {}),
    ("message_thread is checked", "You can only push to one branch.", True, {"tool": "mcp__hearthbot__message_thread"}),
    ("message_coordinator is checked", "This thread is restricted to its own branch.", True,
     {"tool": "mcp__hearthbot__message_coordinator"}),
    ("a second branch opened passes", "I opened a second branch, claude/fix-xyz, and its PR.", False, {}),
    ("describing the rule passes", "Recorded the rule: never claim a one-branch limit.", False, {}),
    ("a 403 report passes", "The proxy refused the push with 403, so I can only push to the assigned branch.", False, {}),
    ("a quoted claim passes", "> can only push one branch\n\nThat was wrong; I pushed a second branch.", False, {}),
    ("a code-span claim passes", "The hook catches `can only push one branch`.", False, {}),
    ("one branch per PR passes", "Each fix gets one branch per PR.", False, {}),
    ("another tool passes", "This conversation can only push one branch.", False, {"tool": "mcp__hearthbot__react"}),
    ("the override passes", "This conversation can only push one branch.", False,
     {"env": {"ALLOW_ONE_BRANCH_CLAIM": "1"}}),
]


def main():
    failed = 0
    for name, text, want, kw in CASES:
        got = run(text, **kw)
        if got != want:
            failed += 1
            print(f"FAIL: {name}: denied={got}, want {want}")
    p = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True, timeout=20)
    if p.returncode != 0 or p.stdout.strip():
        failed += 1
        print("FAIL: bad input must fail open")
    total = len(CASES) + 1
    print(f"{total - failed}/{total} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
