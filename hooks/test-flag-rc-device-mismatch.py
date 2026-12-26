#!/usr/bin/env python3
"""Tests for hooks/flag-rc-device-mismatch.py."""
import json
import os
import subprocess
import sys

HOOK = os.path.join(os.path.dirname(os.path.realpath(__file__)), "flag-rc-device-mismatch.py")
TOOL = "mcp__hearthbot__start_remote_control"
failures = []


def run(event, tool_input, response=None, tool=TOOL):
    payload = {"hook_event_name": event, "tool_name": tool, "tool_input": tool_input}
    if response is not None:
        payload["tool_response"] = response
    out = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                         capture_output=True, text=True)
    return out.returncode, json.loads(out.stdout) if out.stdout.strip() else None


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f" {detail}"))
    if not cond:
        failures.append(name)


HEAD_RULE = (" If this is a head node, only submit jobs to the queue with condor_submit, "
             "or get an interactive session on a compute node.")
mac_brief = "On Ezra's Mac, run claude plugin update ai-config@Morrison-Lab."

rc, out = run("PreToolUse", {"instructions": mac_brief, "folder": "/home/morri313/Documents"})
check("mac brief with a linux folder is denied",
      out and out["hookSpecificOutput"]["permissionDecision"] == "deny", out)

rc, out = run("PreToolUse", {"instructions": mac_brief, "folder": "/Users/ezra/Documents"})
check("mac brief with a mac folder passes", out is None, out)

rc, out = run("PreToolUse", {"instructions": "On cf463-02, run the tests." + HEAD_RULE,
                             "folder": "/home/morri313/Documents/GitHub"})
check("cf463-02 brief with a linux folder passes", out is None, out)

rc, out = run("PreToolUse", {"instructions": "On cf463-02, run it.", "folder": "/Users/ezra"})
check("linux brief with a mac folder is denied", out is not None, out)

# A Linux box named only as an ssh destination is reached from the Mac (#7148).
for brief in ["ssh to cf463-02 and run condor_q.", "Run `ssh cf463-02 hostname`.",
              "ssh -t morri313@cf463-02 and update the runner.", "SSH on to `cf463-01`, then stop.",
              "Reach cf463-02 over ssh and read the log."]:
    rc, out = run("PreToolUse", {"instructions": brief, "folder": "/Users/ezra"})
    check(f"ssh destination passes from the mac: {brief}", out is None, out)
rc, out = run("PostToolUse", {"instructions": "ssh to cf463-02 and run condor_q."},
              {"status": "started", "device": "DEM MBP 02"})
check("landing on the mac for an ssh brief is silent", out is None, out)
for brief in ["On cf463-02, set up ssh keys.", "ssh to cf463-01, then work on cf463-02 itself.",
              "Fix ssh. Run the tests on cf463-02."]:
    rc, out = run("PreToolUse", {"instructions": brief, "folder": "/Users/ezra"})
    check(f"a box the session should run on is still denied: {brief}", out is not None, out)
rc, out = run("PreToolUse", {"instructions": "On the Mac, ssh to cf463-02." + HEAD_RULE, "folder": "/home/x"})
check("an ssh brief for the mac with a linux folder is still denied", out is not None, out)

rc, out = run("PreToolUse", {"instructions": mac_brief})
check("no folder is left to the approval card", out is None, out)

rc, out = run("PreToolUse", {"instructions": "Run the tests." + HEAD_RULE, "folder": "/home/x"})
check("brief naming no computer passes", out is None, out)

# Ezra, 2026-12-23: a session on a login node only submits jobs (ai-config#7110).
for label, tool_input in [
        ("a /home folder", {"instructions": "Clone the repo.", "folder": "/home/x"}),
        ("cf463-02 and a /home folder", {"instructions": "On cf463-02, run it.", "folder": "/home/x"}),
        ("no folder and no computer", {"instructions": "Run the tests."}),
        ("a head named without the queue", {"instructions": "On csci-lab-head, run the tests."})]:
    rc, out = run("PreToolUse", tool_input)
    check(f"brief with {label} and no head rule is denied",
          out and "condor_submit" in out["hookSpecificOutput"]["permissionDecisionReason"], out)

for brief in ["On the head node, clone the repo, run the tests, and submit a PR.",
              "On the head node, clone and push; then the merge queue will take it.",
              "On csci-lab-head, clone the repo. Submit the PR once CI jobs pass."]:
    rc, out = run("PreToolUse", {"folder": "/home/x", "instructions": brief})
    check(f"not a job submission: {brief}", out is not None, out)

for rule in ["On a cluster head, use srun --pty or salloc.", "On a login node, submit it as a job."]:
    rc, out = run("PreToolUse", {"instructions": rule, "folder": "/home/x"})
    check(f"brief passes: {rule}", out is None, out)

rc, out = run("PostToolUse", {"instructions": "Not on csci-lab-head."},
              {"branch": "fix-over-head", "device": "cf463-02", "brief": "Not on csci-lab-head."})
check("a branch name or an echoed brief is not a head", out is None, out)

rc, out = run("PreToolUse", {"instructions": "Run it.", "folder": "/Users/ezra"})
check("a mac folder needs no head rule", out is None, out)

rc, out = run("PreToolUse", {"folder": "/home/x"})
check("a call with no brief passes", out is None, out)

rc, out = run("PostToolUse", {"instructions": "Run it."},
              {"status": "started", "device": "csci-lab-head"})
note = out["hookSpecificOutput"]["additionalContext"] if out else ""
check("landing on a head is flagged", "login" in note and "NOT done" not in note, out)

rc, out = run("PostToolUse", {"instructions": "On cf463-02, run it."},
              {"status": "started", "device": "csci-lab-head"})
note = out["hookSpecificOutput"]["additionalContext"] if out else ""
check("landing on a head for a cf463-02 brief is also a mismatch",
      "login" in note and "NOT done" in note, out)

rc, out = run("PostToolUse", {"instructions": mac_brief},
              {"status": "started", "device": "cf463-02 (GitHub)"})
check("landing on cf463-02 for a mac brief is flagged",
      out and "NOT done" in out["hookSpecificOutput"]["additionalContext"], out)

rc, out = run("PostToolUse", {"instructions": mac_brief},
              {"status": "started", "device": "DEM MBP 02"})
check("landing on the mac is silent", out is None, out)

rc, out = run("PostToolUse", {"instructions": mac_brief}, {"status": "asked"})
check("an answer naming no computer is silent", out is None, out)

rc, out = run("PreToolUse", {"instructions": mac_brief, "folder": "/home/x"}, tool="Bash")
check("other tools are ignored", out is None, out)

proc = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True)
check("bad input fails open", proc.returncode == 0 and not proc.stdout, proc.stdout)

print("all passed" if not failures else f"{len(failures)} failed")
sys.exit(1 if failures else 0)
