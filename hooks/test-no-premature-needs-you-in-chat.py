#!/usr/bin/env python3
"""Test the no-premature-needs-you-in-chat guard.

Run: python3 hooks/test-no-premature-needs-you-in-chat.py hooks/no-premature-needs-you-in-chat.py
"""
import json
import os
import subprocess
import sys

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-premature-needs-you-in-chat.py")
POST = "mcp__hearthbot__post_message"

CASES = [
    ("**Needs you**\n- sds#688 is rerunning checks before your merge.", True,
     "the 2026-12-08 miss is denied"),
    ("## Needs you\n\n- pds#560: merge once it's clean.", True, "once it's clean is in flight"),
    ("Needs you:\n- lds#3700, CI still running", True, "a colon label counts"),
    ("lds#3700 needs your merge word after the checks finish.", True, "a single line counts"),
    ("Waiting on you: mds#960 (waiting on review)", True, "a label line that is itself in flight"),
    ("**Needs you**\n- sds#688 is clean and ready for your merge word.\n\n**Still working**\n- pds#560 checks running.",
     False, "running under Still working passes"),
    ("**Needs you**\n- Answer the card above.", False, "an actionable item passes"),
    ("pds#560 checks are still running; I'll merge it myself.", False, "in flight with no needs-you passes"),
    ("**Needs you**\n- sds#688 merge word\n\n```\nrunning\n```", False, "fenced code is skipped"),
    ("The render check is still queued, so there is nothing for you to do yet.", False,
     "nothing for the user to do"),
    ("Checks are running and nothing is waiting on you.", False, "nothing waits on the user"),
    ("Checks are running and there is nothing else for you to do.", False,
     "one filler word: the second optional one gives `for` back"),
    ("Checks are running and there is nothing more left for you to do.", False, "two filler words"),
    ("Checks are running, and nothing but the merge needs you.", True, "nothing but X is something"),
    ("There is nothing for you to do on pds#1, but sds#2 needs you once it's clean.", True,
     "a second item still needs the user"),
    ("> needs you, still running", False, "a blockquote is skipped"),
    ("**Needs you**\n- A decision card is pending for you: pick A or B.", False,
     "a pending decision card is actionable"),
    ("**Needs you**\n- pds#560 checks pending.", True, "pending checks are in flight"),
]


def run(text, tool=POST, env=None):
    out = subprocess.run([sys.executable, HOOK], input=json.dumps(
        {"tool_name": tool, "tool_input": {"text": text}}), capture_output=True, text=True,
        env={**os.environ, **(env or {})})
    return "deny" in out.stdout


def run_message(text, tool):
    out = subprocess.run([sys.executable, HOOK], input=json.dumps(
        {"tool_name": tool, "tool_input": {"message": text}}), capture_output=True, text=True)
    return "deny" in out.stdout


def main():
    bad = 0
    for text, want, label in CASES:
        if run(text) != want:
            bad += 1
            print(f"FAIL: {label} (wanted deny={want})")
    for tool in ("mcp__hearthbot__message_thread", "mcp__hearthbot__message_coordinator"):
        if not run_message(CASES[0][0], tool):
            bad += 1
            print(f"FAIL: {tool} carries its body in message and is judged")
    if run(CASES[0][0], "mcp__hearthbot__react"):
        bad += 1
        print("FAIL: a reaction is not judged")
    if run(CASES[0][0], env={"ALLOW_PREMATURE_NEEDS_YOU": "1"}):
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
