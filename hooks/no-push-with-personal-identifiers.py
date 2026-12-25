#!/usr/bin/env python3
"""PreToolUse guard: refuse a `git push` while the personal-identifier check fails.

ai-config#5187: on 2026-11-09 an agent pushed a shared rule that named lab
machines, `scripts/check-personal-identifiers.py` failed `validate` in CI, and
the agent had not run it first. This hook runs the same script, in the
repository each `git push` in the command runs in, before the push, and denies
the push when it exits 1 and prints a finding (`::error`): a count above its
baseline, or a baseline gone stale.

Only a repository that carries `scripts/check-personal-identifiers.py` is
checked, so a push from any other repository passes untouched. The script reads
the working tree, and takes about a second. CI reads the pushed commit, so an
identifier committed and then removed only from the working tree is not seen
here; the hook catches the common miss, a push made without running the script.

Push spellings covered: `git push` as a simple command stage, after any git
global options (`-C <dir>`, accumulated, quoted or relative; `-c k=v`;
`--no-pager`), inside `cd <dir> && ...` and subshell scopes, and any number of
pushes in one command. A stage that redirects the repository with
`--git-dir`, `--work-tree` (either spelling) or a `GIT_DIR=` or `GIT_WORK_TREE=`
prefix is declined and so allowed, as `no-clobbering-push.py` does. (Git rejects
an attached `-C<dir>`, so that spelling needs no handling.) Out of scope, and so
allowed: a push built by shell
expansion or `eval`, through an alias, wrapper script or `xargs`, or made by a
tool other than the git CLI. That family is open-ended (ai-config#7188 review
rounds), so CI's `validate` remains the backstop.

Escape hatch: prefix the command with `ALLOW_PERSONAL_IDENTIFIERS=1` for a value
that must stay in a shared file (then update the baseline and say why in the PR).

Fails open on any parse trouble, a missing script, a timeout, a crash (exit 1
with no `::error` finding), and any other exit status: a guard that blocks on
its own failure gets disabled.
"""
import json
import os
import re
import subprocess
import sys

# A cheap prefilter only; push_dirs() decides from the parsed argv.
PUSH = re.compile(r"\bgit\b.*\bpush\b", re.S)
SCRIPT = os.path.join("scripts", "check-personal-identifiers.py")
# Git options and environment variables that choose the repository other than
# by `-C`: a stage carrying one is declined (allowed), since the hook cannot
# tell which tree the push reads.
REDIRECT_OPTS = ("--git-dir", "--work-tree")
REDIRECT_ENV = ("GIT_DIR", "GIT_WORK_TREE")
HERE = os.path.dirname(os.path.realpath(__file__))

# Shell parsing and the directory each stage runs in (`cd <repo> && git push`,
# subshell scopes) come from the shared walker rather than a copy
# (ai-config#5101). A broken install fails OPEN: push_dirs() then returns None
# and the hook allows.
try:
    sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts", "lib"))
    from shellcmd import (simple_commands_with_scope, walk_dirs, env_value,
                          GIT_VALUE_OPTS)
except Exception:
    simple_commands_with_scope = walk_dirs = env_value = GIT_VALUE_OPTS = None


def push_dirs(command, cwd):
    """The directory of every real `git push` stage not carrying the override.

    A stage is one simple command, so `echo "git push"` is no push, and an
    override prefix clears only the stage it prefixes. None means the command
    could not be parsed; the caller then allows the push.
    """
    if simple_commands_with_scope is None:
        return None
    argvs = simple_commands_with_scope(command)
    if argvs is None:
        return None
    dirs = []
    for _, env, rest, cur in walk_dirs(argvs, cwd):
        if rest[:1] != ["git"]:
            continue
        # git's global options come before the subcommand; each `-C <dir>`
        # moves the repository, cumulatively, and `-c`, `--git-dir` and the
        # like take a value (shellcmd.GIT_VALUE_OPTS).
        here, i = cur, 1
        redirected = any(env_value(env, k) for k in REDIRECT_ENV)
        while i < len(rest) and rest[i].startswith("-"):
            if rest[i] == "-C" and i + 1 < len(rest):
                here = os.path.join(here, rest[i + 1]) if here else None
            redirected = redirected or rest[i].split("=", 1)[0] in REDIRECT_OPTS
            i += 2 if rest[i] in GIT_VALUE_OPTS else 1
        if rest[i:i + 1] == ["push"]:
            # A stage that points git at another repository without a path the
            # hook can follow is declined, as no-clobbering-push.py does.
            if (env_value(env, "ALLOW_PERSONAL_IDENTIFIERS") != "1" and here
                    and not redirected):
                dirs.append(here)
    return dirs


def findings(where):
    """The script's finding text for repository `where`, or None."""
    # A push from a subdirectory checks the repository it belongs to, so look
    # for the script in `where` and each directory above it.
    root = os.path.abspath(where)
    while not os.path.isfile(os.path.join(root, SCRIPT)):
        parent = os.path.dirname(root)
        if parent == root:
            return None
        root = parent
    if not os.path.isdir(where):
        return None
    script = os.path.join(root, SCRIPT)
    p = subprocess.run([sys.executable, script], capture_output=True, text=True,
                       timeout=60, cwd=root)
    # The script prints `::error file=...` for each finding; a crash also exits
    # 1 but prints a traceback, which must not block a push.
    if p.returncode != 1 or "::error" not in p.stdout:
        return None
    return "\n".join(ln for ln in p.stdout.splitlines() if ln.strip())[-1500:]


def decide(command, cwd):
    """Return the denial reason, or None to allow."""
    if not PUSH.search(command):
        return None
    dirs = push_dirs(command, cwd)
    if not dirs:
        return None  # unparseable, no real push, or overridden: fail open
    detail = None
    for where in dict.fromkeys(dirs):
        detail = findings(where)
        if detail:
            break
    if not detail:
        return None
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
