#!/usr/bin/env python3
"""PreToolUse guard: deny `git push` when the repo's own pre-push hook is switched off.

The incident (ai-config#5715): Morrison-Lab/gha ships `.githooks/pre-push`, which
runs its diff-scoped checks before a push. It is opt-in through
`git config core.hooksPath .githooks`, and a fresh clone never sets that. On
2026-11-16 three pushes to gha#2065 went out with it unset, and CI failed on a
changelog line the hook would have refused locally.

DENIES a `git push` when the pushed checkout tracks `.githooks/pre-push` and git
would not run it, naming the one command that switches it on. It keys on the
tracked file, not on a repository name, so any repository that ships the same
opt-in hook is covered. A `.githooks/pre-push` that is present but untracked is
not the repository's hook, so it does not count.

The message says to read the hook first: switching it on runs the repository's
own code at every push.

Bypass: prefix the push with `ALLOW_PREPUSH_HOOK_OFF=1`.

Fails open, with a line on stderr, when the payload, the command or the
repository cannot be read: a push must not be wedged on a guess. A push that
points git elsewhere with `--git-dir`, or that hides behind an alias, is one of
those cases.
"""
import json
import os
import subprocess
import sys

_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                    "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from sibling import load_sibling
except ImportError as _exc:
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/sibling.py "
          f"({_exc}); running without its sibling hooks", file=sys.stderr)
    load_sibling = None

SHELL_TOOLS = ("Bash", "bash", "run_command", "execute_command", "terminal", "shell")
BYPASS = "ALLOW_PREPUSH_HOOK_OFF"
HOOK_FILE = ".githooks/pre-push"

# `no-push-without-self-review.py`, whose `iter_pushes` decides what a push is.
_SIBLING = (load_sibling(__file__, "no-push-without-self-review.py", "no_push_without_self_review")
            if load_sibling else None)
if _SIBLING is None:
    print(f"{os.path.basename(__file__)}: cannot load "
          "no-push-without-self-review.py; not gating", file=sys.stderr)


def git(directory, *args):
    """git's output, or None when the command fails."""
    result = subprocess.run(["git", "-C", directory, *args], capture_output=True,
                            encoding="utf-8", errors="replace", timeout=10)
    return result.stdout.strip() if result.returncode == 0 else None


def switched_off(directory):
    """The top level of the checkout whose tracked pre-push hook git would not run, or None."""
    top = git(directory, "rev-parse", "--show-toplevel")
    if not top or not git(top, "ls-files", "--", HOOK_FILE):
        return None
    if not os.path.isfile(os.path.join(top, HOOK_FILE)):
        return None
    active = git(top, "rev-parse", "--git-path", "hooks/pre-push")
    if active is None:
        return None
    shipped = os.path.realpath(os.path.join(top, HOOK_FILE))
    return None if os.path.realpath(os.path.join(top, active)) == shipped else top


def evaluate(command, cwd):
    """The refusal for the first push in `command` that skips a shipped hook, or None."""
    for env, _argv, directory in _SIBLING.iter_pushes(command):
        if f"{BYPASS}=1" in env:
            continue
        # iter_pushes yields a marker object, not a path, for a push it cannot place.
        where = os.path.join(cwd, directory or "") if isinstance(directory, (str, type(None))) else ""
        if not os.path.isdir(where):
            print(f"no-push-with-prepush-hook-off: cannot tell which checkout {directory!r} is",
                  file=sys.stderr)
            continue
        top = switched_off(where)
        if top:
            return (f"{top} ships {HOOK_FILE}, but git would not run it, so this push would skip "
                    "the checks that the repository runs before every push and CI would find what "
                    f"they catch. Read {HOOK_FILE}, then switch it on once for this clone with "
                    f"`git -C {top} config core.hooksPath .githooks`, and push again. To push "
                    f"without the hook on purpose, prefix the push with {BYPASS}=1 (ai-config#5715).")
    return None


def main():
    try:
        payload = json.load(sys.stdin)
        tool_input = payload.get("tool_input") or {}
        command = tool_input.get("command") or tool_input.get("CommandLine") or ""
        if payload.get("tool_name") not in SHELL_TOOLS or "push" not in command or _SIBLING is None:
            return 0
        reason = evaluate(command, payload.get("cwd") or os.getcwd())
    except (AttributeError, OSError, TypeError, ValueError, subprocess.SubprocessError) as exc:
        print(f"no-push-with-prepush-hook-off: not checked ({exc})", file=sys.stderr)
        return 0
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
