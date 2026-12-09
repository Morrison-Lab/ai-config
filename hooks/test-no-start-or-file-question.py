#!/usr/bin/env python3
"""Tests for hooks/no-start-or-file-question.py; optional arg: hook path."""
import json
import os
import subprocess
import sys

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-start-or-file-question.py")
POST = "mcp__hearthbot__post_message"
CARD = "mcp__hearthbot__request_decision"


def run(tool_input, tool=POST, env=None):
    p = subprocess.run([sys.executable, HOOK], input=json.dumps(
        {"tool_name": tool, "tool_input": tool_input}),
        capture_output=True, text=True, timeout=20, env={**os.environ, **(env or {})})
    assert p.returncode == 0, p.stderr
    return '"permissionDecision": "deny"' in p.stdout


def opts(*labels):
    return [{"label": x, "consequence": "c"} for x in labels]


CASES = [
    ("the founding ask", {"text": "Want me to make that change now, or file it for later?"}, POST, True),
    ("start now or file", {"text": "Should I start it now or file an issue?"}, POST, True),
    ("second sentence", {"text": "Done with the fix. Do you want me to start now or file?"}, POST, True),
    ("or file for later", {"text": "I recommend the hook. Or should I file it for later?"}, POST, True),
    ("now or later", {"text": "Shall I do it now or later?"}, POST, True),
    ("coordinator relay", {"text": "Should I start now or file it?"}, "mcp__hearthbot__message_coordinator", True),
    ("card with both options", {"question": "What next?", "options": opts("Start now", "File it for later")}, CARD, True),
    ("card question only", {"question": "Start now or file for later?", "options": opts("Yes", "No")}, CARD, True),
    ("announcing the choice", {"text": "I recommend the hook, so I'm starting it now."}, POST, False),
    ("announcing a filing", {"text": "I filed it as an issue for later."}, POST, False),
    ("statement not question", {"text": "Now or never, the hook is in."}, POST, False),
    ("past-tense question about filing", {"text": "Did we decide to file this later?"}, POST, False),
    ("unrelated question",{"text": "Which file holds the rule?"}, POST, False),
    ("fenced quote", {"text": "The old line was:\n```\nstart now or file?\n```\nIt is gone."}, POST, False),
    ("unrelated card", {"question": "Which hook name?", "options": opts("a-hook", "b-hook")}, CARD, False),
    ("other tool", {"text": "Start now or file?"}, "Bash", False),
]


def main():
    failed = 0
    for name, ti, tool, want in CASES:
        if run(ti, tool) != want:
            failed += 1
            print(f"FAIL: {name}: want deny={want}")
    if run({"text": "Start now or file?"}, env={OVERRIDE_ENV: "1"}):
        failed += 1
        print("FAIL: override")
    p = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True)
    if p.returncode or p.stdout:
        failed += 1
        print("FAIL: bad stdin")
    print(f"{len(CASES) + 2 - failed}/{len(CASES) + 2} passed")
    return 1 if failed else 0


OVERRIDE_ENV = "ALLOW_START_OR_FILE_ASK"

if __name__ == "__main__":
    sys.exit(main())
