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


mac_brief = "On Ezra's Mac, run claude plugin update ai-config@Morrison-Lab."

rc, out = run("PreToolUse", {"instructions": mac_brief, "folder": "/home/morri313/Documents"})
check("mac brief with a linux folder is denied",
      out and out["hookSpecificOutput"]["permissionDecision"] == "deny", out)

rc, out = run("PreToolUse", {"instructions": mac_brief, "folder": "/Users/ezra/Documents"})
check("mac brief with a mac folder passes", out is None, out)

rc, out = run("PreToolUse", {"instructions": "On cf463-02, run the tests.",
                             "folder": "/home/morri313/Documents/GitHub"})
check("cf463-02 brief with a linux folder passes", out is None, out)

rc, out = run("PreToolUse", {"instructions": "On cf463-02, run it.", "folder": "/Users/ezra"})
check("linux brief with a mac folder is denied", out is not None, out)

rc, out = run("PreToolUse", {"instructions": mac_brief})
check("no folder is left to the approval card", out is None, out)

rc, out = run("PreToolUse", {"instructions": "Run the tests.", "folder": "/home/x"})
check("brief naming no computer passes", out is None, out)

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
