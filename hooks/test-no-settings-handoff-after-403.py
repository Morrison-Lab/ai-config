#!/usr/bin/env python3
"""Test the no-settings-handoff-after-403 guard (Ezra, 2026-12-17).

Run: python3 hooks/test-no-settings-handoff-after-403.py hooks/no-settings-handoff-after-403.py
"""
import json
import os
import subprocess
import sys

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-settings-handoff-after-403.py")

INCIDENT = ("A cloud session's ruleset PUT gets 403.\n"
            "Please add `annotation-gate` as a required check in Settings, Rules "
            "for mds, pds, mcs and psc.")

CASES = [
    (INCIDENT, True, "the 2026-12-17 incident is refused"),
    ("The Pages call was forbidden here. Could you enable Pages in Settings?", True,
     "'could you enable' after 'forbidden' is refused"),
    ("GitHub refused the change, so you'll need to turn on auto-merge in Settings.", True,
     "'you'll need to turn on' is refused"),
    ("Permission denied on the repo PATCH. You can change the default branch in Settings.",
     True, "'you can change' is refused"),
    ("The PUT got 403, so I made the change through Remote Control on your Mac "
     "and read the settings back.", False, "a Remote Control report passes"),
    ("The PUT got 403 and Remote Control was offline on every computer, "
     "so please add the check in Settings.", False,
     "the fallback that names Remote Control passes"),
    ("Please add the check in Settings when you can.", False,
     "an ask with no refusal passes"),
    ("The PUT got 403. I filed an issue for it.", False,
     "a refusal with no settings ask passes"),
    ("Please review the PR.", False, "unrelated text passes"),
]


def run(payload):
    return subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                          capture_output=True, text=True)


def denied(text, tool="mcp__hearthbot__post_message"):
    out = run({"tool_name": tool, "tool_input": {"text": text}}).stdout
    if not out.strip():
        return False
    spec = json.loads(out)["hookSpecificOutput"]
    assert "[hook: no-settings-handoff-after-403]" in spec["permissionDecisionReason"]
    return spec["permissionDecision"] == "deny"


def main():
    passes = failures = 0

    def check(ok, label):
        nonlocal passes, failures
        print(("PASS: " if ok else "FAIL: ") + label)
        if ok:
            passes += 1
        else:
            failures += 1

    for text, expected, label in CASES:
        check(denied(text) == expected, label)

    for tool in ("mcp__hearthbot__message_coordinator",
                 "mcp__hearthbot__reply", "mcp__hearthbot__edit_message"):
        check(denied(INCIDENT, tool), f"{tool} is covered")
    check(not denied(INCIDENT, "mcp__hearthbot__message_thread"),
          "a brief to another thread passes")
    check(not denied(INCIDENT, "Bash"), "a non-message tool is ignored")

    bad = subprocess.run([sys.executable, HOOK], input="not json",
                         capture_output=True, text=True)
    check(bad.returncode == 0 and not bad.stdout.strip(), "unreadable payload fails open")

    print(f"\n{passes} passed, {failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
