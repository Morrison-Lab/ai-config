#!/usr/bin/env python3
"""Tests for hooks/no-single-computer-blocker.py.

Run: python3 hooks/test-no-single-computer-blocker.py [hooks/no-single-computer-blocker.py]
"""
import json
import os
import subprocess
import sys
import tempfile

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(__file__), "no-single-computer-blocker.py")
POST = "mcp__hearthbot__post_message"
RC = "mcp__hearthbot__start_remote_control"


def rc_call(folder):
    return json.dumps({"message": {"content": [
        {"type": "tool_use", "name": RC, "input": {"folder": folder}}]}})


MAC = rc_call("/Users/ezramorrison/Documents/GitHub")
CF = rc_call("/home/morri313/Documents/GitHub")

# (name, text, transcript lines, should_deny)
CASES = [
    ("blocker after a quoted line", "> earlier note\n\nThe Mac is offline. Waiting on it before I continue.", [], True),
    ("blocker only inside a quoted line", "> The Mac is offline. Waiting on it.\n\nThe run finished.", [], False),
    ("mac closed, waiting", "The MacBook app is closed, so I'm waiting for it to come back online.", [], True),
    ("mac closed, one device tried", "The Mac is offline. Waiting on it before I continue.", [MAC], True),
    ("wait in next sentence", "cf463-02 is unreachable. I will wait until it reconnects.", [], True),
    ("asks to reopen", "The desktop app is closed. Please open the Claude app on the Mac.", [], True),
    ("two devices tried", "The MacBook is offline, waiting on it.", [MAC, CF], False),
    ("no wait", "The MacBook is offline, so I used cf463-02 instead.", [], False),
    ("quoted", 'Ezra wrote "the Mac is offline, waiting for it" earlier.', [], False),
    ("blocker report", "Blocked: the XPS did not pick up, so this is parked.", [], True),
    ("names fallback", "The Mac is offline, blocked there; I fell back to cf463-02 and it served.", [], False),
    ("no other computer", "The Mac is offline and no other computer can run this step; I am blocked.", [], False),
    ("used elsewhere does not bypass", "The Mac is offline and I'm waiting on it. CI used the cached build.", [], True),
    ("generic preview app", "The preview app is closed, waiting for CI.", [], False),
    ("unrelated", "The preview is closed and I am waiting for CI.", [], False),
    ("fenced", "Example:\n```\nThe Mac is offline, waiting on it\n```\nDone.", [], False),
]


def run(tool, text, lines):
    with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
        path = handle.name
    try:
        payload = {"tool_name": tool, "tool_input": {"text": text}, "transcript_path": path}
        result = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                                capture_output=True, text=True, check=False)
    finally:
        os.unlink(path)
    return '"deny"' in result.stdout


def main() -> int:
    failures = 0
    for name, text, lines, want in CASES:
        got = run(POST, text, lines)
        if got != want:
            failures += 1
            print(f"FAIL {name}: expected deny={want}, got {got}")
    if run("mcp__hearthbot__react", "The Mac is offline, waiting on it.", []):
        failures += 1
        print("FAIL other tool denied")
    bad = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True, check=False)
    if bad.stdout or bad.returncode:
        failures += 1
        print("FAIL parse trouble should fail open")
    print(f"{len(CASES) + 2 - failures}/{len(CASES) + 2} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
