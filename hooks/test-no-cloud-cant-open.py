#!/usr/bin/env python3
"""Tests for hooks/no-cloud-cant-open.py.

Run: python3 hooks/test-no-cloud-cant-open.py [hooks/no-cloud-cant-open.py]
"""
import json
import os
import subprocess
import sys
import tempfile

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(__file__), "no-cloud-cant-open.py")
POST = "mcp__hearthbot__post_message"
RC = "mcp__hearthbot__start_remote_control"

RC_CALL = json.dumps({"message": {"content": [
    {"type": "tool_use", "name": RC, "input": {"folder": "/home/morri313/Documents/GitHub"}}]}})
OTHER_CALL = json.dumps({"message": {"content": [
    {"type": "tool_use", "name": "mcp__hearthbot__list_devices", "input": {}}]}})

# (name, text, transcript lines, should_deny)
CASES = [
    ("cant open from cloud", "I can't open the ACM page from the cloud.", [], True),
    ("cannot reach from session", "I cannot reach stat.umn.edu from this cloud session.", [], True),
    ("proxy blocks", "The cloud proxy blocks reuters.com, so the article is unavailable.", [], True),
    ("403 from cloud", "The page returns 403 from the cloud, so I could not read it.", [], True),
    ("unable to fetch, sandbox", "I was unable to fetch the PDF from the sandbox.", [], True),
    ("list_devices alone is not an attempt", "I can't open that page from the cloud.", [OTHER_CALL], True),
    ("rc attempted", "I can't open the ACM page from the cloud.", [RC_CALL], False),
    ("reports its own attempt", "I can't open it from the cloud, so I fetched it on cf463-02 instead.", [], False),
    ("used the mac", "The cloud proxy blocks that host; I used the MacBook and read it there.", [], False),
    ("quoted", 'Ezra wrote "you can\'t open that from the cloud" earlier.', [], False),
    ("fenced", "Example:\n```\nI can't open the page from the cloud\n```\nDone.", [], False),
    ("backticks", "The rule bans saying `can't open it from the cloud`.", [], False),
    ("unrelated cloud", "The cloud session finished the render.", [], False),
    ("cant without cloud", "I can't open the file because the path is wrong.", [], False),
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
    if run("mcp__hearthbot__react", "I can't open the page from the cloud.", []):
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
