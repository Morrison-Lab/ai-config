#!/usr/bin/env python3
"""Tests for hooks/warn-kill-by-name.py (ai-config#4267).

Run: python3 hooks/test-warn-kill-by-name.py [hooks/warn-kill-by-name.py]
"""
import json
import os
import subprocess
import sys

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "warn-kill-by-name.py")

WARN = [
    ("Bash", 'taskkill //F //IM python3.exe //FI "WINDOWTITLE eq *" >/dev/null 2>&1; true'),
    ("Bash", "taskkill.exe -im node.exe"),
    ("Bash", "cd /tmp && killall -9 python3"),
    ("Bash", "sudo /usr/bin/pkill python"),
    ("Bash", "pkill -9 -u me node"),
    ("Bash", "pkill -PIPE node"),
    ("Bash", "pkill -SIGPROF node"),
    ("Bash", 'bash -c "pkill node"'),
    ("PowerShell", "taskkill /F /IM python.exe"),
    ("PowerShell", "Stop-Process -Name python -Force"),
    ("PowerShell", "$x = 1; spps -n python"),
]
QUIET = [
    ("Bash", "kill 1234"),
    ("Bash", 'kill "$pid" 2>/dev/null'),
    ("Bash", "pkill -f '[r]un_validate'"),
    ("Bash", "pkill -9f '^python3 /tmp/mine.py'"),
    ("Bash", "pkill -P 1234"),
    ("Bash", "pkill -F /tmp/mine.pid"),
    ("Bash", "killall -l"),
    ("Bash", "pgrep python"),
    ("Bash", "taskkill //F //PID 1234"),
    ("Bash", 'git commit -m "say why pkill python is unsafe"'),
    ("Bash", "grep -rn 'killall node' docs"),
    ("Bash", "cat > notes.md <<'EOF'\nkillall node\nEOF"),
    ("PowerShell", "Stop-Process -Id 1234"),
    ("PowerShell", "taskkill /F /PID 1234"),
    ("Read", ""),
]

failures = 0


def check(ok, label):
    global failures
    failures += not ok
    print(("PASS" if ok else "FAIL") + f": {label}")


def run(stdin):
    return subprocess.run([sys.executable, HOOK], input=stdin, text=True, capture_output=True,
                          encoding="utf-8", check=True)


for cases, expected in ((WARN, True), (QUIET, False)):
    for tool, command in cases:
        done = run(json.dumps({"hook_event_name": "PreToolUse", "tool_name": tool,
                               "tool_input": {"command": command}}))
        check(("warn-kill-by-name" in done.stdout) is expected and not done.stderr,
              f"{'warns' if expected else 'quiet'} [{tool}] {command!r} {done.stderr}")

output = json.loads(run(json.dumps({"tool_name": "Bash", "tool_input": {
    "command": "killall node"}})).stdout)["hookSpecificOutput"]
check("permissionDecision" not in output, "it warns and does not deny")
check("`killall node`" in output["additionalContext"], "the warning names the command")
broken = run("not json")
check(not broken.stdout and "not checked" in broken.stderr, "a bad payload is named on stderr")

total = len(WARN) + len(QUIET) + 3
print(f"{total - failures}/{total} passed")
sys.exit(1 if failures else 0)
