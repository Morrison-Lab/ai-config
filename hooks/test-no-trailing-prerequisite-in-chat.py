#!/usr/bin/env python3
"""Test the no-trailing-prerequisite-in-chat guard.

Run: python3 hooks/test-no-trailing-prerequisite-in-chat.py hooks/no-trailing-prerequisite-in-chat.py
"""
import json
import os
import subprocess
import sys

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-trailing-prerequisite-in-chat.py")
POST = "mcp__hearthbot__post_message"
LIST = "Ready to merge:\n\n- pds#560\n- sds#670\n"

CASES = [
    (LIST + "\nMerge mcs#242 first.", True, "the 2026-12-07 miss is denied"),
    (LIST + "\nNote: mcs#242 has to land first, then these.", True, "land ... first, then is denied"),
    (LIST + "\nFirst, approve the card above.", True, "a line opening with First, is denied"),
    (LIST + "\nDo this before any of these: re-run the check.", True, "before any of these is denied"),
    ("1. pds#560\n2. sds#670\n\nWait for gha#2346 first.", True, "a numbered list counts"),
    ("Merge mcs#242 first, then:\n\n- pds#560\n- sds#670", False, "a prerequisite above the list passes"),
    (LIST + "\nThe first PR merged at 22:40.", False, "an adjective first passes"),
    (LIST + "\nI read the first-parent log.", False, "first-parent passes"),
    ("No list here. Merge mcs#242 first.", False, "no list passes"),
    (LIST + "  continued, merge it first.\n", False, "an indented continuation belongs to the item"),
    (LIST + "\n```\nmerge x first\n```", False, "fenced code is skipped"),
    (LIST + "\n> merge mcs#242 first.", False, "a blockquote is skipped"),
]


def run(text, tool=POST, env=None):
    out = subprocess.run([sys.executable, HOOK], input=json.dumps(
        {"tool_name": tool, "tool_input": {"text": text}}), capture_output=True, text=True,
        env={**os.environ, **(env or {})})
    return "deny" in out.stdout


def main():
    bad = 0
    for text, want, label in CASES:
        if run(text) != want:
            bad += 1
            print(f"FAIL: {label} (wanted deny={want})")
    for tool in ("mcp__hearthbot__message_thread", "mcp__hearthbot__message_coordinator"):
        out = subprocess.run([sys.executable, HOOK], input=json.dumps(
            {"tool_name": tool, "tool_input": {"message": CASES[0][0]}}), capture_output=True, text=True)
        if "deny" not in out.stdout:
            bad += 1
            print(f"FAIL: {tool} carries its body in message and is judged")
    if run(CASES[0][0], "mcp__hearthbot__react"):
        bad += 1
        print("FAIL: a reaction is not judged")
    if run(CASES[0][0], env={"ALLOW_TRAILING_PREREQUISITE": "1"}):
        bad += 1
        print("FAIL: the override must pass")
    out = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True)
    if out.stdout.strip():
        bad += 1
        print("FAIL: bad input must fail open")
    print("ok" if not bad else f"{bad} failed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
