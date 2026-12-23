#!/usr/bin/env python3
"""PreToolUse guard: refuse `git filter-branch` and `git filter-repo`.

Both rewrite every commit they touch, so a force push afterwards discards the
base of every other clone and open pull request, and `filter-repo` also
deletes the `origin` remote. CC Safety Net v2.7.12, the base guard, passes
both (ai-config#5477, part of #5317).

DENIES `git filter-branch`, `git filter-repo` and the `git-filter-repo`
program, directly, under a wrapper such as `sudo`, or inside `sh -c`.

ALLOWS the forms that rewrite nothing (`--help`, `-h`, `--version`, and
filter-repo's `--analyze` and `--dry-run`), and any command that starts with
`ALLOW_HISTORY_REWRITE=1`, which the reply must justify.

NOT READ, by choice: a rewrite hidden behind a git alias, a shell variable or
a script file. Fails open on input it cannot parse.
"""
from __future__ import annotations

import json
import os
import sys

try:
    _LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                        "scripts", "lib")
    if _LIB not in sys.path:
        sys.path.insert(0, _LIB)
    from shellcmd import (env_value, git_subcommand, shell_c_expansions,
                          simple_commands, strip_env)
    from tool_names import is_shell_tool, shell_command
except Exception as _exc:  # broken install: say so, then allow
    print(f"no-git-history-rewrite: cannot load scripts/lib ({_exc}); "
          "not evaluating", file=sys.stderr)
    simple_commands = None

OVERRIDE = "ALLOW_HISTORY_REWRITE"
REWRITERS = {"filter-branch", "filter-repo"}
HARMLESS = {"--help", "-h", "--version", "--analyze", "--dry-run"}
DENY = (
    "Refused: `git {name}` rewrites every commit it touches. Force-pushing the "
    "result discards the base of every other clone and open pull request"
    "{extra}. To undo one change, use `git revert`; to drop a file from now "
    "on, use `git rm` in a new commit. If a leaked secret is the reason, "
    "revoke it first, since a rewrite does not unpublish it. If the user asked "
    "for a rewrite, run it in a fresh throwaway clone with `{override}=1` "
    "before the command, and say why "
    "(shared/workflow/destructive-actions-catalog.md)."
)


def _rewriter(argv):
    """The history-rewriting command ARGV runs, or None."""
    found = git_subcommand(argv)
    if found:
        name, rest, env = found
    else:
        env, words = strip_env(argv)
        if not words or os.path.basename(words[0]) != "git-filter-repo":
            return None
        name, rest = "filter-repo", words[1:]
    if name not in REWRITERS or HARMLESS.intersection(rest):
        return None
    if env_value(env, OVERRIDE) == "1":
        return None
    return name


def _hit(command):
    """The first history-rewriting command in COMMAND, or None."""
    for line in shell_c_expansions(command):
        for argv in simple_commands(line) or []:
            name = _rewriter(argv)
            if name:
                return name
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception as exc:
        print(f"no-git-history-rewrite: unreadable hook input ({exc})", file=sys.stderr)
        return 0
    if (simple_commands is None or not isinstance(payload, dict)
            or not is_shell_tool(payload.get("tool_name"))):
        return 0
    name = _hit(shell_command(payload.get("tool_input")))
    if not name:
        return 0
    extra = ", and `filter-repo` also deletes the `origin` remote" if name == "filter-repo" else ""
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": DENY.format(name=name, extra=extra, override=OVERRIDE),
    }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
