#!/usr/bin/env python3
"""PreToolUse guard: a Bash line that runs both `cd` and `git`.

Claude Code guards a command that joins a directory change and a git call
(`cd <dir> && git status`, `cd X; git push`) against bare-repository attacks,
and no allow rule matches it because it starts with `cd`. So it asks the user
for permission even in auto mode (ai-config#6681), which Ezra has asked never
to see. The prompt reaches the user before any warning would be read, so this
denies rather than warns.

Denies a command line in which `cd`, `pushd` or `popd` and `git` both run as
commands, inside `{ }`, subshells and `sh -c` lines three levels deep. Not
followed: a git run by `xargs`, `find -exec`, `eval`, `ssh` or `watch`, or
inside a quoted `"$(...)"` or backticks.
`git -C <dir> <subcommand>` covers git; `cd <dir> && <cmd>` stays allowed
when no git runs on the line. `ALLOW_CD_GIT=1` (in the environment or as a
prefix on any command of the line) clears this deny only; Claude Code's own
permission prompt still appears. Fails open when shellcmd cannot load or the
line does not parse.
"""

import json
import os
import sys

_HERE = os.path.dirname(os.path.realpath(__file__))
try:
    _LIB = os.path.join(os.path.dirname(_HERE), "scripts", "lib")
    if _LIB not in sys.path:
        sys.path.insert(0, _LIB)
    from shellcmd import (simple_commands, strip_env, env_value,
                          nested_shell_commands)
except Exception as _exc:  # broken install: degrade, never block
    print(f"no-cd-plus-git: shellcmd did not load ({_exc})", file=sys.stderr)
    simple_commands = None

SHELL_TOOLS = {"Bash", "bash", "run_command", "execute_command", "terminal", "shell"}
OVERRIDE = "ALLOW_CD_GIT"
DIR_CHANGERS = frozenset({"cd", "pushd", "popd"})

DENY = (
    "Refused: this line runs `{cd}` and `git` together, and Claude Code asks "
    "the user for permission on any cd-plus-git command, even in auto mode "
    "(ai-config#6681). Use `git -C <dir> <subcommand>` for git, and keep "
    "`cd <dir> && <cmd>` for lines with no git in them. A script that calls "
    "git itself is fine after a cd. Override: ALLOW_CD_GIT=1 (lifts this deny "
    "only; the permission prompt still appears). Rule: "
    "shared/workflow/assign-subagent-worktrees.md.")


def scan(command, depth=0):
    """`(cd_word, has_git, overridden)` over `command` and its nested shell
    lines, or None when the line does not parse."""
    cmds = simple_commands(command)
    if cmds is None:
        return None
    cd_word, has_git, overridden = None, False, False
    for argv in cmds:
        env, rest = strip_env(argv)
        if env_value(env, OVERRIDE) == "1":
            overridden = True
        if rest and rest[0] in DIR_CHANGERS and cd_word is None:
            cd_word = rest[0]
        if rest and rest[0] == "git":
            has_git = True
        for inner in nested_shell_commands(argv) if depth < 3 else []:
            sub = scan(inner, depth + 1)
            if sub is None:
                continue
            cd_word = cd_word or sub[0]
            has_git = has_git or sub[1]
            overridden = overridden or sub[2]
    return cd_word, has_git, overridden


def evaluate(command, environ=None):
    """The deny reason, or None."""
    environ = os.environ if environ is None else environ
    if simple_commands is None or environ.get(OVERRIDE) == "1":
        return None
    found = scan(command)
    if found is None:
        return None
    cd_word, has_git, overridden = found
    if cd_word and has_git and not overridden:
        return DENY.format(cd=cd_word)
    return None


def main():
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    if not isinstance(payload, dict) or payload.get("tool_name") not in SHELL_TOOLS:
        return 0
    inp = payload.get("tool_input")
    command = inp.get("command") if isinstance(inp, dict) else None
    try:
        reason = evaluate(command) if isinstance(command, str) else None
    except Exception as exc:  # fail open
        print(f"no-cd-plus-git: could not evaluate ({exc})", file=sys.stderr)
        return 0
    if not reason:
        return 0
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
