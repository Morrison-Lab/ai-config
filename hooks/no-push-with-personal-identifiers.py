#!/usr/bin/env python3
"""PreToolUse guard: refuse a `git push` while the personal-identifier check fails.

ai-config#5187: on 2026-11-09 an agent pushed a shared rule that named lab
machines, `scripts/check-personal-identifiers.py` failed `validate` in CI, and
the agent had not run it first. This hook runs the same script, in the
repository the push runs in, before the push, and denies the push when it exits
1 (a count above its baseline, or a baseline gone stale).

Only a repository that carries `scripts/check-personal-identifiers.py` is
checked, so a push from any other repository passes untouched. The script reads
the working tree, as CI reads the checked-out head, and takes about a second.

Escape hatch: prefix the command with `ALLOW_PERSONAL_IDENTIFIERS=1` for a value
that must stay in a shared file (then update the baseline and say why in the PR).

Fails open on any parse trouble, a missing script, a timeout, and any exit
status other than 1: a guard that blocks on its own failure gets disabled.
"""
import json
import os
import re
import subprocess
import sys

PUSH = re.compile(r"(?:^|[;&|(\s])git\s+(?:-C\s+(\S+)\s+)?push\b")
ALLOW = re.compile(r"(?:^|[;&|\s])ALLOW_PERSONAL_IDENTIFIERS=1\b")
SCRIPT = os.path.join("scripts", "check-personal-identifiers.py")


def decide(command, cwd):
    """Return the denial reason, or None to allow."""
    m = PUSH.search(command)
    if not m or ALLOW.search(command):
        return None
    where = os.path.join(cwd, m.group(1)) if m.group(1) else cwd
    if not where or not os.path.isdir(where):
        return None
    script = os.path.join(where, SCRIPT)
    if not os.path.isfile(script):
        return None
    p = subprocess.run([sys.executable, script], capture_output=True, text=True,
                       timeout=60)
    if p.returncode != 1:
        return None
    detail = "\n".join(ln for ln in p.stdout.splitlines() if ln.strip())[-1500:]
    return (
        "scripts/check-personal-identifiers.py fails on this tree, and CI's "
        "`validate` job runs the same check, so this push would go out red "
        "(ai-config#5187).\n" + detail + "\nMove the value into per-user "
        "configuration, or, for one that must stay, run the script with "
        "--update-baseline and say why in the PR, then rerun with the prefix "
        "ALLOW_PERSONAL_IDENTIFIERS=1 only if the baseline is already updated."
    )


def main():
    try:
        data = json.load(sys.stdin)
        if data.get("tool_name") not in (None, "Bash"):
            return 0
        command = (data.get("tool_input") or {}).get("command") or ""
        reason = decide(command, data.get("cwd") or os.getcwd())
    except Exception:
        return 0
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
