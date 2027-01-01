"""Test no-cd-plus-git.
Run: python3 hooks/test-no-cd-plus-git.py hooks/no-cd-plus-git.py"""

import json
import os
import subprocess
import sys

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-cd-plus-git.py")


def run(command, tool="Bash", env_extra=None):
    env = {k: v for k, v in os.environ.items() if k != "ALLOW_CD_GIT"}
    env.update(env_extra or {})
    payload = {"tool_name": tool, "tool_input": {"command": command}, "cwd": "/"}
    proc = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                          capture_output=True, text=True, env=env, timeout=30)
    assert proc.returncode == 0, proc.stderr
    if not proc.stdout.strip():
        return "allow"
    out = json.loads(proc.stdout)["hookSpecificOutput"]
    return out["permissionDecision"]


DENY = [
    "cd /tmp/wt && git status",
    "cd X; git push origin HEAD",
    "cd X\ngit log -1",
    "pushd /tmp/wt && git diff && popd",
    "popd && git status",
    "(cd /tmp/wt && git status)",
    "{ cd /tmp/wt; git status; }",
    "cd /tmp/wt && FOO=1 git commit -m x",
    "cd /tmp/wt && timeout 60 git fetch",
    "cd /tmp/wt && /usr/bin/git status",
    "git status; cd /tmp",
    "cd /tmp/wt && bash -c 'git status'",
    "bash -c 'cd /tmp/wt && git status'",
    "cd /tmp/wt && ls | grep x && git add -A",
]

ALLOW = [
    "git -C /tmp/wt status",
    "git -C /tmp/wt status && git -C /tmp/wt log -1",
    "cd /tmp/wt && python3 scripts/check.py",
    "cd /tmp/wt && ls",
    "git status",
    "ls cd git",
    "echo 'cd x && git status'",
    "grep -n 'cd /x && git' file.md",
    "ALLOW_CD_GIT=1 cd /tmp/wt && git status",
    "cd /tmp/wt && ALLOW_CD_GIT=1 git status",
    "cd /tmp/wt && gitk",
    "cd /tmp/wt && git-lfs status",
    'cd "$(git rev-parse --show-toplevel)" && ls',
    "",
]

failures = 0
for cmd in DENY:
    got = run(cmd)
    if got != "deny":
        failures += 1
        print(f"FAIL expected deny, got {got}: {cmd!r}")
for cmd in ALLOW:
    got = run(cmd)
    if got != "allow":
        failures += 1
        print(f"FAIL expected allow, got {got}: {cmd!r}")

checks = [
    (run("cd /tmp/wt && git status", env_extra={"ALLOW_CD_GIT": "1"}),
     "allow", "env override"),
    (run("cd /tmp/wt && git status", tool="Read"), "allow", "non-shell tool"),
    (run("cd /tmp/wt && git status 'unterminated"), "allow", "parse error fails open"),
]
for got, want, label in checks:
    if got != want:
        failures += 1
        print(f"FAIL {label}: expected {want}, got {got}")

def reason(command):
    env = {k: v for k, v in os.environ.items() if k != "ALLOW_CD_GIT"}
    payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": "/"}
    proc = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                          capture_output=True, text=True, env=env, timeout=30)
    if not proc.stdout.strip():
        return ""  # no deny: the SUGGEST loop reports it as a missing suggestion
    return json.loads(proc.stdout)["hookSpecificOutput"].get("permissionDecisionReason", "")


# (command, suggested rewrite or None) -- ai-config#6815
SUGGEST = [
    ("cd /tmp/wt && git status", "git -C /tmp/wt status"),
    ("cd /tmp/wt && git add a.md && git commit -m 'two words'",
     "git -C /tmp/wt add a.md && git -C /tmp/wt commit -m 'two words'"),
    ("cd 'my dir' && git log -1", "git -C 'my dir' log -1"),
    ("cd X; git push origin HEAD", None),
    ("cd /tmp/wt && ls | grep x && git add -A", None),
    ("cd /tmp/wt && git log > out.txt", None),
    ("cd /tmp/wt && python3 x.py && git status", None),
    ("git status; cd /tmp", None),
    ("cd $D && git status", None),
    ("cd /tmp/wt && git status &", None),
    ('cd /tmp/wt && git commit -m "a && b"', None),
    # A quoted tilde or glob would not expand, so no suggestion (review of #6836).
    ("cd ~/wt && git status", None),
    ("cd /a && git add *.md", None),
    ("cd /a && git log -1 --format=%s", "git -C /a log -1 --format=%s"),
]
for cmd, want in SUGGEST:
    text = reason(cmd)
    if not text:
        failures += 1
        print(f"FAIL expected a deny for {cmd!r}, got none")
        continue
    got = text.split("Run instead: `", 1)[1][:-1] if "Run instead: `" in text else None
    if got != want:
        failures += 1
        print(f"FAIL suggestion for {cmd!r}: expected {want!r}, got {got!r}")

proc = subprocess.run([sys.executable, HOOK], input="not json",
                      capture_output=True, text=True, timeout=30)
if proc.returncode != 0 or proc.stdout.strip():
    failures += 1
    print("FAIL malformed payload should pass silently")

if failures:
    print(f"no-cd-plus-git: {failures} failure(s)")
    sys.exit(1)
print("no-cd-plus-git: all cases pass")
