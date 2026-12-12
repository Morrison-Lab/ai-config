#!/usr/bin/env python3
"""Test require-intake-line.py.

Run:  python3 hooks/test-require-intake-line.py hooks/require-intake-line.py
"""
import json
import os
import subprocess
import sys

HOOK = sys.argv[1]
fails = 0


def verdict(tool, text, env_extra=None, key="instructions"):
    env = dict(os.environ)
    env.pop("ALLOW_NO_INTAKE_LINE", None)
    env.update(env_extra or {})
    payload = {"tool_name": tool, "tool_input": {key: text}}
    r = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                       capture_output=True, encoding="utf-8", env=env)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout) if r.stdout.strip() else {}
    return (out.get("hookSpecificOutput") or {}).get("permissionDecision")


def check(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(("PASS: " if ok else "FAIL: ") + name)


ST = "mcp__hearthbot__start_thread"
MT = "mcp__hearthbot__message_thread"
P1 = ("Fix it.\nIntake: accurate -- the rendered page shows the wrong sign in eq 3; "
      "Filed: Morrison-Lab/lds#3900; Priority: P1")
P2_WHY = ("Fix it.\nIntake: partly accurate -- the caption is stale but the figure is right; "
          "Filed: lds#3901, lds#3902; Priority: P2; Starts-now: nothing open in lds outranks it today")
P2_BARE = ("Fix it.\nIntake: accurate -- the caption is stale on the splines page; "
           "Filed: #3901; Priority: P2")
NOT_ISSUE = "Draft the email.\nIntake: not an issue -- a draft announcement for the class"

check("start_thread without Intake denied", verdict(ST, "Do the thing."), "deny")
check("start_thread with a P1 intake allowed", verdict(ST, P1), None)
check("start_thread with a P2 intake and Starts-now allowed", verdict(ST, P2_WHY), None)
check("start_thread with a P2 intake and no Starts-now denied", verdict(ST, P2_BARE), "deny")
check("not-an-issue intake with a reason allowed", verdict(ST, NOT_ISSUE), None)
check("not-an-issue intake with no reason denied",
      verdict(ST, "x\nIntake: not an issue"), "deny")
check("no issue filed denied",
      verdict(ST, "x\nIntake: accurate -- the page shows the wrong sign; Filed: none; Priority: P1"),
      "deny")
check("an issue URL counts as filed",
      verdict(ST, "x\nIntake: accurate -- the page shows the wrong sign; "
                  "Filed: https://github.com/Morrison-Lab/lds/issues/3900; Priority: P1"), None)
check("inaccurate verdict denied (answer, don't work)",
      verdict(ST, "x\nIntake: inaccurate -- the page already shows the right sign; "
                  "Filed: #1; Priority: P1"), "deny")
check("short evidence denied",
      verdict(ST, "x\nIntake: accurate -- yes; Filed: #1; Priority: P1"), "deny")
check("bad priority denied",
      verdict(ST, "x\nIntake: accurate -- the page shows the wrong sign; Filed: #1; Priority: high"),
      "deny")
check("unknown verdict denied",
      verdict(ST, "x\nIntake: looks fine -- the page shows the wrong sign; Filed: #1; Priority: P1"),
      "deny")
check("message_thread with new work and no Intake denied",
      verdict(MT, "Why-not-new-thread: same PR\nAlso fix the caption.", key="text"), "deny")
check("message_thread with new work and an Intake allowed",
      verdict(MT, "Why-not-new-thread: same PR\n" + P1, key="text"), None)
check("message_thread with No-new-work ignored",
      verdict(MT, "No-new-work: relays the merge sha abc123", key="text"), None)
check("other tools ignored", verdict("Bash", "echo hi", key="command"), None)
check("override allows", verdict(ST, "Do the thing.", {"ALLOW_NO_INTAKE_LINE": "1"}), None)
check("a P3 Starts-now of too few words denied",
      verdict(ST, "x\nIntake: accurate -- the page shows the wrong sign; Filed: #1; "
                  "Priority: P3; Starts-now: idle"), "deny")

r = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, encoding="utf-8")
check("bad stdin fails open", (r.returncode, r.stdout.strip()), (0, ""))

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
