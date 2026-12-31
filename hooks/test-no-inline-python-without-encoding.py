#!/usr/bin/env python3
"""Tests for hooks/no-inline-python-without-encoding.py (ai-config#4288).

Run: python3 hooks/test-no-inline-python-without-encoding.py [hooks/no-inline-python-without-encoding.py]

The hook acts on Windows only, so each case runs it with `sys.platform` set.
"""
import json
import os
import subprocess
import sys

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-inline-python-without-encoding.py")
# `subprocess` picks its Windows half when it is imported, so load it first.
AS_PLATFORM = ("import runpy, subprocess, sys; sys.platform = sys.argv[1]; "
               "runpy.run_path(sys.argv[2], run_name='__main__')")

DENY = [
    # The 2026-10-05 command.
    ("Bash", """python -c "import json; print(json.load(open('settings.json')))" """),
    ("Bash", "python3 -c 'open(p)'"),
    ("Bash", "cd /tmp && py -3 -c 'open(p, \"w\").write(s)'"),
    ("Bash", "python.exe -c 'from pathlib import Path; print(Path(p).read_text())'"),
    ("Bash", "python -Sc 'Path(p).write_text(s)'"),
    ("Bash", "uv run python -c 'open(p)'"),
    ("Bash", "python -W ignore -X dev -c 'open(p)'"),
    ("Bash", "bash -c \"python -c 'open(p)'\""),
    ("Bash", "echo $(python3 -c 'print(open(p).read())')"),
    ("Bash", "python - <<'EOF'\nimport json\nd = json.load(open(p))\nEOF"),
    ("Bash", "python3 <<EOF\nfor line in open(p):\n    print(line)\nEOF"),
    ("Bash", "python -c 'print(1)'; python -c 'open(p)'"),
    ("Bash", "python -c '\nimport json\nwith open(p) as f:\n    d = json.load(f)\n'"),
    ("Bash", "python -c \"\nimport json  # it's here\nd = json.load(open('p'))\n\""),
    ("Bash", "x=\"$(python -c \"print(open('a').read())\")\""),
    ("Bash", "for f in a b; do python -c 'open(p)'; done"),
    ("Bash", "if true; then python -c 'open(p)'; fi"),
    ("Bash", "python \\\n  -c 'open(p)'"),
    ("PowerShell", "python -c 'open(p)'"),
    ("PowerShell", "$x = py -c \"print(open('a').read())\""),
    ("Bash", "python -c 'open(p)' -X utf8"),
    ("Bash", "python -c 'Path(p).open()'"),
    ("Bash", 'python -c "print(open(\\"a\\").read())" -X utf8'),
    ("Bash", 'python -c "print(open(\\"a\\").read())"; python -X utf8 -c "print(1)"'),
    ("Bash", "python - <<'E'\nE\npython -c 'open(p)'"),
    ("Bash", "python -c \"open('$(pwd)/a')\" -X utf8"),
    ("Bash", "python -c 'x = 1 << (2); open(p)'"),
    ("Bash", 'python -c "x = 1 << (2); open(p)"'),
    ("Bash", "python -c 'x = 1 << 2; open(p)'"),
    ("Bash", 'grep -rn "python -c " . ; python - <<E\nopen("a")\nE'),
    ("Bash", 'python3 -I -c "x = 1<<n\nopen(p)"'),
    ("Bash", "python - <<-E\n\tif p:\n\t\topen(p)\n\tE"),
    ("Bash", 'python -c "print(open(\\"a\\").read())"; ALLOW_LOCALE_ENCODING=1 true'),
    ("Bash", "python -c 'open(p)'; ALLOW_LOCALE_ENCODING=1 true"),
]
QUIET = [
    ("Bash", "python -c 'open(p, encoding=\"utf-8\")'"),
    ("Bash", "python -c 'open(p, \"rb\")'"),
    ("Bash", "python -c 'Path(p).read_text(encoding=\"utf-8\")'"),
    ("Bash", "python -c 'print(1)'"),
    ("Bash", "python -X utf8 -c 'open(p)'"),
    ("Bash", 'python -X utf8 -c "print(open(\\"a\\").read())"'),
    ("Bash", 'python -c "print(1)"; python -X utf8 -c "print(open(\\"a\\").read())"'),
    ("Bash", "python - <<'E'\nE"),
    ("Bash", "python -c 'import webbrowser; webbrowser.open(u)'"),
    ("Bash", "python -c 'from PIL import Image; Image.open(p).show()'"),
    ("Bash", "python -c 'import webbrowser; webbrowser.open(url=u)'"),
    ("Bash", "python -c 'import fitz; fitz.open()'"),
    ("Bash", "git commit -m 'use python -c ' && cat <<E\npython -c 'open(p)'\nE"),
    ("Bash", 'python -c "print(1)"; ALLOW_LOCALE_ENCODING=1 python -c "print(open(\\"a\\").read())"'),
    ("Bash", "python -X utf8 - <<-E\n\tif p:\n\t\topen(p)\n\tE"),
    ("Bash", "python -X utf8 -c \"open('$(pwd)/a')\""),
    ("Bash", 'bash -c "python -X utf8 -c \\"open(p)\\""'),
    ("Bash", "PYTHONUTF8=1 python -c 'open(p)'"),
    ("PowerShell", "$env:PYTHONUTF8 = 1; python -c 'open(p)'"),
    ("Bash", "ALLOW_LOCALE_ENCODING=1 python -c 'open(p)'"),
    ("PowerShell", "$env:ALLOW_LOCALE_ENCODING = 1; python -c 'open(p)'"),
    ("Bash", "python -c '\nwith open(p, encoding=\"utf-8\") as f:\n    print(f.read())\n'"),
    ("Bash", "python script.py -c 'open(p)'"),
    ("Bash", "python -c 'open(p'"),
    ("Bash", "node -c 'open(p)'"),
    ("Bash", "node - <<'EOF'\nopen(p)\nEOF"),
    ("Bash", "sudo"),
    ("Bash", "git commit -m \"python -c 'open(p)' is unsafe\""),
    ("Bash", "cat > a.py <<'EOF'\nopen(p)\nEOF"),
    ("Bash", "python a.py <<'EOF'\nopen(p)\nEOF"),
    ("Bash", "python - <<'EOF'\nopen(p, encoding='utf-8')\nEOF"),
    ("Bash", ""),
]

failures = total = 0


def check(ok, label):
    global failures, total
    total += 1
    failures += not ok
    print(("PASS" if ok else "FAIL") + f": {label}")


def run(stdin, platform="win32", **extra):
    env = {**{k: v for k, v in os.environ.items() if k != "PYTHONUTF8"}, **extra}
    return subprocess.run([sys.executable, "-c", AS_PLATFORM, platform, HOOK], input=stdin, text=True,
                          capture_output=True, encoding="utf-8", check=True, env=env)


def payload(tool, command):
    return json.dumps({"hook_event_name": "PreToolUse", "tool_name": tool,
                       "tool_input": {"command": command}})


def denies(done):
    if not done.stdout:
        return False
    return json.loads(done.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"


for cases, expected in ((DENY, True), (QUIET, False)):
    for tool, command in cases:
        done = run(payload(tool, command))
        check(denies(done) is expected and not done.stderr,
              f"{'denies' if expected else 'quiet'} [{tool}] {command!r} {done.stderr}")

check(not run(payload(*DENY[0]), "cygwin").stdout, "Cygwin's Python defaults to UTF-8, so it is quiet")
check(not run(payload(*DENY[0]), PYTHONUTF8="1").stdout, "PYTHONUTF8=1 in the environment is quiet")
check(not run(payload(*DENY[0]), "linux").stdout, "Linux defaults to UTF-8, so it is quiet")
check(not run(payload(*DENY[0]), "darwin").stdout, "macOS defaults to UTF-8, so it is quiet")
reason = json.loads(run(payload(*DENY[0])).stdout)["hookSpecificOutput"]["permissionDecisionReason"]
check("open('settings.json')" in reason and 'encoding="utf-8"' in reason,
      "the denial shows the line and the fix")
broken = run("not json")
check(not broken.stdout and "not checked" in broken.stderr, "a bad payload is named on stderr")

print(f"{total - failures}/{total} passed")
sys.exit(1 if failures else 0)
