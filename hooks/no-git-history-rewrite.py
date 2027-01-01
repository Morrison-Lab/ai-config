#!/usr/bin/env python3
"""PreToolUse guard: refuse `git filter-branch` and `git filter-repo`.

Both rewrite every commit they touch, so a force push afterwards discards the
base of every other clone and open pull request, and `filter-repo` also
deletes the `origin` remote. CC Safety Net v2.7.12, the base guard, passes
both (ai-config#5477, part of #5317).

DENIES `git filter-branch`, `git filter-repo` and the `git-filter-repo`
program, directly, under a wrapper such as `sudo`, inside `sh -c`, or inside
`"$(...)"` or backticks, quoted or not.

ALLOWS the forms that rewrite nothing (`--help`, `-h`, `--version`, and
filter-repo's `--analyze` and `--dry-run`), and any command that starts with
`ALLOW_HISTORY_REWRITE=1`, which the reply must justify. It goes before the
`git` itself, so inside the quotes of a `sh -c` or the parentheses of a `$(...)`.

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
# The deny text lives in hooks/messages/ (shared/coding/prose-in-files.md).
DENY_FILE = os.path.join(os.path.dirname(os.path.realpath(__file__)),
                         "messages", "no-git-history-rewrite.md")
DENY_FALLBACK = ("Refused: `git {name}` rewrites history{extra}. If the user asked "
                 "for it, run it in a throwaway clone with `{override}=1`.")


def _deny_text(name, extra):
    """The deny text from DENY_FILE, or DENY_FALLBACK if unreadable."""
    try:
        with open(DENY_FILE, encoding="utf-8") as handle:
            template = handle.read().strip()
    except OSError:
        template = DENY_FALLBACK
    return template.format(name=name, extra=extra, override=OVERRIDE)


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
    for line in shell_c_expansions(command, lift=True):
        for argv in simple_commands(line, lift=True) or []:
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
        "permissionDecisionReason": _deny_text(name, extra),
    }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
