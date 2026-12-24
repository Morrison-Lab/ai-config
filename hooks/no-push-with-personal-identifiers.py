#!/usr/bin/env python3
"""PreToolUse guard: refuse a `git push` while the personal-identifier check fails.

ai-config#5187: on 2026-11-09 an agent pushed a shared rule that named lab
machines, `scripts/check-personal-identifiers.py` failed `validate` in CI, and
the agent had not run it first. This hook runs the same script, in the
repository the push runs in, before the push, and denies the push when it exits
1 (a count above its baseline, or a baseline gone stale).

Only a repository that carries `scripts/check-personal-identifiers.py` is
checked, so a push from any other repository passes untouched. The script reads
the working tree, and takes about a second. CI reads the pushed commit, so an
identifier committed and then removed only from the working tree is not seen
here; the hook catches the common miss, a push made without running the script.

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
SCRIPT = os.path.join("scripts", "check-personal-identifiers.py")
HERE = os.path.dirname(os.path.realpath(__file__))

# Shell parsing and the `cd <repo> && git push` directory are shared with the
# sibling push guard rather than copied (ai-config#5101). A broken install fails
# OPEN: push_stage() then returns None and the hook allows.
try:
    sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts", "lib"))
    from shellcmd import simple_commands_with_scope, strip_env, env_value
    import importlib.util
    _spec = importlib.util.spec_from_file_location(
        "no_oversized_pr_push", os.path.join(HERE, "no-oversized-pr-push.py"))
    _sib = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_sib)
    push_dir = _sib.push_dir
except Exception:
    simple_commands_with_scope = strip_env = env_value = push_dir = None


def push_stage(command):
    """`(is_push, allowed)` for the first real `git push` stage, or None.

    A stage is one simple command, so `echo "git push"` is no push and an
    override prefix counts only on the stage it prefixes. None means the
    command could not be parsed; the caller then allows the push.
    """
    if simple_commands_with_scope is None:
        return None
    argvs = simple_commands_with_scope(command)
    if argvs is None:
        return None
    for _, argv in argvs:
        env, rest = strip_env(argv)
        args = rest[1:]
        if rest[:1] == ["git"] and args[:1] == ["-C"]:
            args = args[2:]
        if rest[:1] == ["git"] and args[:1] == ["push"]:
            return True, env_value(env, "ALLOW_PERSONAL_IDENTIFIERS") == "1"
    return False, False


def decide(command, cwd):
    """Return the denial reason, or None to allow."""
    m = PUSH.search(command)
    if not m:
        return None
    stage = push_stage(command)
    if stage is None or not stage[0] or stage[1]:
        return None  # unparseable, no real push, or overridden: fail open
    where = ((push_dir(command, cwd) if push_dir else None)
             or (os.path.join(cwd, m.group(1)) if m.group(1) else cwd))
    if not where or not os.path.isdir(where):
        return None
    script = os.path.join(where, SCRIPT)
    if not os.path.isfile(script):
        return None
    p = subprocess.run([sys.executable, script], capture_output=True, text=True,
                       timeout=60)
    # The script prints `::error file=...` for each finding; a crash also exits
    # 1 but prints a traceback, which must not block a push.
    if p.returncode != 1 or "::error" not in p.stdout:
        return None
    detail = "\n".join(ln for ln in p.stdout.splitlines() if ln.strip())[-1500:]
    return (
        "scripts/check-personal-identifiers.py fails on this tree, and CI's "
        "`validate` job runs the same check on the pushed commit, so this push "
        "would go out red "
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
