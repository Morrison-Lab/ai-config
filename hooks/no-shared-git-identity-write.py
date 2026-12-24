#!/usr/bin/env python3
"""PreToolUse guard: refuse a write to the shared git identity.

The user's ~/.gitconfig holds the name and email every session commits under.
On 2026-09-05 a subagent building a scratch repository ran
`git config --global user.name "Test"`, and two other sessions then committed
as "Test <test@example.com>" (ai-config#3162). Nothing fails: the commit
succeeds, the push succeeds, and only the author line is wrong.

DENIES a `git config` that sets, unsets, or renames a `user.*` key (or the
`user`, `author`, or `committer` section) with `--global` or `--system`, in
the old spelling and in `git config set|unset|...`.

ALLOWS reads (`--get`, `--list`, a key with no value), a write scoped to one
repository, a command whose own HOME, XDG_CONFIG_HOME, or GIT_CONFIG_GLOBAL
points somewhere else, and any command that starts with
`ALLOW_GIT_IDENTITY_WRITE=1`, which the reply must justify.

NOT READ, by choice: an editor session (`git config --global --edit`), a
write to the file itself, and a write inside a script file. An earlier
`export HOME=...` is not credited either. Quoting is gone when words are read,
so a value that is only a redirection operator (`'<'`) is not seen, and a read
redirected with `{fd}>` or `> >(...)` is taken for a write. Fails open on input
it cannot parse.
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
                          simple_commands, without_redirections)
    from tool_names import is_shell_tool, shell_command
except Exception as _exc:  # broken install: say so, then allow
    print(f"no-shared-git-identity-write: cannot load scripts/lib ({_exc}); "
          "not evaluating", file=sys.stderr)
    simple_commands = None

OVERRIDE = "ALLOW_GIT_IDENTITY_WRITE"
SHARED = {"--global", "--system"}
SECTIONS = {"user", "author", "committer"}
# Each of these set on the command itself moves the global file elsewhere.
RELOCATES = ("HOME", "XDG_CONFIG_HOME", "GIT_CONFIG_GLOBAL")
VALUE_OPTIONS = {"-f", "--file", "--blob", "--type", "--default", "--value",
                 "--comment", "--url"}
READ_VERBS = {"get", "list", "edit"}
READ_OPTIONS = {"-l", "--list", "-e", "--edit", "-h", "--help"}
SECTION_WRITES = {"rename-section", "remove-section"}
KEY_WRITES = {"set", "unset", "unset-all", "add", "replace-all"}
# The deny text lives in hooks/messages/ (shared/coding/prose-in-files.md).
DENY_FILE = os.path.join(os.path.dirname(os.path.realpath(__file__)),
                         "messages", "no-shared-git-identity-write.md")
DENY_FALLBACK = ("Refused: this writes `{key}` to the git identity every session "
                 "shares. Use `git -c user.name=... -c user.email=...` for one "
                 "command, or `{override}=1` if the user asked for the write.")


def _deny_text(key):
    """The deny text from DENY_FILE, or DENY_FALLBACK if unreadable."""
    try:
        with open(DENY_FILE, encoding="utf-8") as handle:
            template = handle.read().strip()
    except OSError:
        template = DENY_FALLBACK
    return template.format(key=key, override=OVERRIDE)


def _split(rest):
    """(options, positional words) of a `git config` argument list."""
    options, words, i = set(), [], 0
    while i < len(rest):
        word = rest[i]
        if word == "--":
            return options, words + rest[i + 1:]
        if word.startswith("-") and len(word) > 1:
            options.add(word.partition("=")[0])
            i += 2 if word in VALUE_OPTIONS else 1
            continue
        words.append(word)
        i += 1
    return options, words


def _verb(options, words):
    """(verb, its words): the `git config` action, old or new spelling."""
    if READ_OPTIONS & options or any(o.startswith("--get") for o in options):
        return "get", words
    for option in options:
        if option[2:] in KEY_WRITES | SECTION_WRITES:
            return option[2:], words
    if words and words[0] in READ_VERBS | SECTION_WRITES | {"set", "unset"}:
        return words[0], words[1:]
    return ("set" if len(words) > 1 else "get"), words


def _relocated(argv):
    """True when an assignment before `git` moves the global file.

    Read from ARGV, since `strip_env` drops what follows `env -i` or `env -u X`.
    """
    for word in argv:
        name, assigned, _value = word.partition("=")
        if assigned and name in RELOCATES:
            return True
        if not assigned and os.path.basename(word) == "git":
            return False
    return False


def _identity_write(argv):
    """The identity key or section ARGV writes for every session, or None."""
    found = git_subcommand(argv)
    if not found or found[0] != "config":
        return None
    _, rest, env = found
    options, words = _split(without_redirections(rest))
    if not SHARED & options or env_value(env, OVERRIDE) == "1":
        return None
    if "--system" not in options and _relocated(argv):
        return None
    verb, words = _verb(options, words)
    if verb in READ_VERBS or not words:
        return None
    if verb in SECTION_WRITES:
        return next((w for w in words if w.lower() in SECTIONS), None)
    section, dot, _name = words[0].partition(".")
    return words[0] if dot and section.lower() in SECTIONS else None


def _hit(command):
    """The first shared identity write in COMMAND, or None."""
    for line in shell_c_expansions(command):
        for argv in simple_commands(line) or []:
            key = _identity_write(argv)
            if key:
                return key
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception as exc:
        print(f"no-shared-git-identity-write: unreadable hook input ({exc})",
              file=sys.stderr)
        return 0
    if (simple_commands is None or not isinstance(payload, dict)
            or not is_shell_tool(payload.get("tool_name"))):
        return 0
    key = _hit(shell_command(payload.get("tool_input")))
    if not key:
        return 0
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": _deny_text(key),
    }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
