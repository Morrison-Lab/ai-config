#!/usr/bin/env python3
"""Tests for hooks/warn-agents-md-over-cap.py (ai-config#4684).

Run:  python3 hooks/test-warn-agents-md-over-cap.py [hook path]
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "warn-agents-md-over-cap.py")
CAP = 32_768
failures = 0


def run_raw(raw):
    """The note for one payload, or ""; a crash comes back as text."""
    out = subprocess.run([sys.executable, HOOK], input=raw,
                         capture_output=True, text=True, encoding="utf-8")
    if out.returncode or out.stderr:
        return f"CRASH {out.returncode} {out.stderr[-300:]}"
    if not out.stdout.strip():
        return ""
    return json.loads(out.stdout)["hookSpecificOutput"]["additionalContext"]


def run(body, tool="Edit", name="AGENTS.md"):
    """The note after `tool` left `body` in a file called `name`."""
    with tempfile.TemporaryDirectory() as tmp:
        target = os.path.join(tmp, name)
        with open(target, "wb") as handle:
            handle.write(body)
        return run_raw(json.dumps({"hook_event_name": "PostToolUse", "tool_name": tool,
                                   "tool_input": {"file_path": target}}))


def check(name, ok, detail=""):
    global failures
    failures += not ok
    print(("ok    " if ok else "FAIL  ") + name + ("" if ok else f"  {detail}"))


for tool in ("Edit", "Write", "MultiEdit"):
    said = run(b"x" * (CAP + 619), tool)
    check(f"{tool} that leaves the file 619 bytes over is named",
          "33,387 bytes, 619 over the 32,768" in said, said)
said = run(b"x" * CAP)
check("a file exactly at the cap is quiet", said == "", said)
said = run(b"x" * (CAP + 1))
check("one byte over is named", " 1 over" in said, said)
said = run("\u00e9".encode() * (CAP // 2 + 1))
check("the size is counted in bytes, not characters", " 2 over" in said, said)
said = run(b"x" * (CAP + 1), name="AGENTS.cases.md")
check("another file is quiet", said == "", said)
said = run(b"x" * (CAP + 1), tool="Read")
check("a read is quiet", said == "", said)

for label, payload in (
    ("a deleted file", {"tool_name": "Edit", "tool_input": {"file_path": "/nonexistent/AGENTS.md"}}),
    ("no path", {"tool_name": "Edit", "tool_input": {}}),
    ("a path that is not text", {"tool_name": "Edit", "tool_input": {"file_path": 3}}),
    ("no tool input", {"tool_name": "Edit"}),
    ("a list", []),
):
    said = run_raw(json.dumps(payload))
    check(f"{label} is quiet", said == "", said)
check("input that is not JSON is quiet", run_raw("{") == "")

with tempfile.TemporaryDirectory() as tmp:
    os.mkdir(os.path.join(tmp, "hooks"))
    lone = os.path.join(tmp, "hooks", "hook.py")
    page = os.path.join(tmp, "AGENTS.md")
    shutil.copyfile(HOOK, lone)
    with open(page, "wb") as handle:
        handle.write(b"x" * (CAP + 1))
    out = subprocess.run([sys.executable, lone], capture_output=True, text=True,
                         encoding="utf-8", errors="replace", input=json.dumps({"tool_name": "Edit", "tool_input": {"file_path": page}}))
check("with no script to read the cap from, it exits 0 and says why",
      out.returncode == 0 and not out.stdout and "cannot read the cap" in out.stderr, out.stderr[-300:])

print(f"\n{failures} failure(s)")
sys.exit(1 if failures else 0)
