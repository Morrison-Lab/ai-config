#!/usr/bin/env python3
"""Test the no-unspecified-wait-on-user guard.

Run: python3 hooks/test-no-unspecified-wait-on-user.py hooks/no-unspecified-wait-on-user.py
"""
import json
import os
import subprocess
import sys

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-unspecified-wait-on-user.py")

TOOL = "mcp__hearthbot__post_message"
CASES = [
    ("Waiting on you for mds#960 and pds#569.", True, "the 2026-12-04 incident is denied"),
    ("The Hammond thread is waiting on you.", True, "a bare 'waiting on you' is denied"),
    ("Both PRs are awaiting your review.", True, "'awaiting your' is denied"),
    ("It is waiting for you.", True, "'waiting for you' is denied"),
    ("Waiting on you: type `merge mds#960` in that PR's thread.", False, "a merge word passes"),
    ("This thread is waiting on you; tap the decision card.", False, "a card passes"),
    ("It is waiting on you to answer whether to split the page.", False, "answer passes"),
    ("The Hammond thread is not waiting on you.", False, "a negation passes"),
    ("Nothing is waiting on you.", False, "'nothing is waiting on you' passes"),
    ("No one is waiting on you.", False, "'no one is waiting on you' passes"),
    ("Waiting on you for mds#960 (see the card list).", True, "a bare 'card' is no action"),
    ("Waiting on you. Reply is pending on CI.", True, "a bare 'reply' is no action"),
    ("Waiting on you to review it.", True, "'review it' names no preview"),
    ("The thread is waiting on your input.", True, "'on your' is a waiting phrase"),
    ("This thread is waiting\non you.", True, "a single newline inside the phrase is allowed"),
    ("Waiting on you: look at https://example.com/preview.html and say whether it is right.",
     False, "a named page URL passes"),
    ("Notes:\n```\na\n\nWaiting on you.\n```\nDone.", False,
     "a fence holding a blank line is code throughout"),
    ("Both are waiting on you:\n- mds#960: type `merge mds#960` in its thread.\n"
     "- pds#569: tap the option on the decision card.", False,
     "a colon-ended lead-in is judged with its first item"),
    ("- mds#960: type `merge mds#960` in its thread.\n- pds#569: waiting on you.", True,
     "an action on one list item does not excuse another"),
    ("Waiting on you to review the preview at pr-preview/pr-12/x.html.", False,
     "a named preview passes"),
    ('Ezra wrote "waiting on you" earlier.', False, "quoted words pass"),
    ("The PR is waiting on CI.", False, "waiting on something else passes"),
    ("Done.\n\nIt is waiting on you.\n\nType `merge x#1` elsewhere.", True,
     "an action in another paragraph does not count"),
]


def run(text, tool=TOOL):
    out = subprocess.run([sys.executable, HOOK], input=json.dumps(
        {"tool_name": tool, "tool_input": {"text": text}}), capture_output=True, text=True)
    return "deny" in out.stdout


def main():
    bad = 0
    for text, want, label in CASES:
        if run(text) != want:
            bad += 1
            print(f"FAIL: {label} (wanted deny={want})")
    if run("Waiting on you.", tool="Bash"):
        bad += 1
        print("FAIL: a non-hearthbot tool passes")
    out = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True)
    if out.stdout.strip():
        bad += 1
        print("FAIL: bad input must fail open")
    print("ok" if not bad else f"{bad} failed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
