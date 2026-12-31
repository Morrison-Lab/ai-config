#!/usr/bin/env python3
"""PreToolUse guard: a command that needs zsh to split a variable into words.

Rule: `memories/tools.md`, "The Bash tool runs zsh here, and zsh does not
word-split unquoted expansions".
On 2026-10-01 a session wrote `for p in "4190 <sha>"; do set -- $p; ...` with
that note loaded. zsh put the whole string in `$1` and left `$2` empty, so one
request searched for a branch that does not exist and another returned 404
(ai-config#4199). Nothing errors, so the wrong value looks like a result.

It reads the command only when the session's shell is zsh, and denies two forms:

  - `set -- $name` or `set $name`, unless the command makes `name` an array or
    gives it one word
  - `for x in $name`, when the command itself gives `name` several words or the
    output of a command

Both have a form that always works, so a denial can always be met:
`${=name}` splits on spaces and newlines, and `${(f)name}` on newlines.
The hook cannot tell a list from one value with a space in it, such as a path.
`"$name"` in quotes stays one word in every shell, and passes.

Deliberate limits:
  - A `for` over a variable the command does not set passes: it may be an array.
  - A `for` over several words passes, since a space in one of them may be meant.
  - `set` and `for` after `time`, `!` or an assignment are not seen.
  - `emulate sh` or `setopt shwordsplit` earlier in the command counts as in
    force, also when it ran in a subshell or was turned off again.
  - Text in quotes, comments and heredocs passes, so `bash -c '...'` does too.
  - `cmd $flags` has the same trap and is not read, since a one-word value there
    is common and the command does not show which it is.
Fails open: trouble is named on stderr and denies nothing.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from shellcmd import _comment_free, _heredoc_free  # noqa: E402

OVERRIDE = "ALLOW_ZSH_UNSPLIT=1"
MASK = "\x01"
QUOTED = re.compile(r"""
    \\.                      # an escaped character
    | '[^']*'                # a single-quoted string
    | "(?:[^"\\]|\\.)*"      # a double-quoted string, with its escapes
    """, re.S | re.X)
WORD_LIST = re.compile(r"""
    (?:^|[;&|({]|\b(?:do|then|else)\b)[ \t]*      # where a command can start
    (set|for[ \t]+\w+[ \t]+in)[ \t]               # 1: `set` or `for x in`
    ([^;&|\n)]*)                                  # 2: its words, up to the end
    """, re.M | re.X)
VARIABLE = re.compile(r"\$(?:([A-Za-z_]\w*)|\{([A-Za-z_]\w*)\})")
# `emulate sh -c '...'` changes only the string it runs, so it does not count.
SPLITTING_ON = re.compile(r"""
    \bemulate(?:[ \t]+-\w+)*[ \t]+(?:sh|bash|ksh)\b(?![^;&|\n]*\s-c\b)
    | \bset(?:opt\b|[ \t][^;&|\n]*-\w*o\b)[^;&|\n]*\bsh_?word_?split\b
    """, re.I | re.X)
ZSH_ARRAYS = {"argv", "path", "fpath", "cdpath", "match", "reply", "pipestatus"}
MESSAGE = (
    "Refused: `{form}` needs the shell to split `${name}` into words, and this session's "
    "shell is zsh, which does not. The whole value stays one word, with no error. "
    "Write `${{={name}}}` to split on spaces and newlines, or `${{(f){name}}}` to split on "
    "newlines only. `read -r a b <<< \"${name}\"` works in both shells. "
    "When one word is what you want, such as a path with a space in it, write `\"${name}\"` "
    "in quotes. Override: start the command with `" + OVERRIDE + ";`. "
    "(memories/tools.md, ai-config#4199)")


def runs_zsh():
    """True when Claude Code's shell is zsh. CLAUDE_CODE_SHELL overrides SHELL."""
    shell = os.environ.get("CLAUDE_CODE_SHELL") or os.environ.get("SHELL") or ""
    return os.path.basename(shell).startswith("zsh")


def value_kind(name, text, masked, end):
    """What the last assignment to NAME before END gives it: "array", "words",
    "one word", or None when the command does not show it."""
    declared = re.compile(r"""
        \b(?:(?:typeset|declare|local|read)\b[^;&|<\n]*?[ \t]-\w*[aA]\w*  # -a, -rA, -r -a
            |set[ \t]+-A)[ \t]    # `set -a` exports instead
        [^;&|<\n]*\b%s\b         # the name, among others
        """ % name, re.X)
    assigned = re.compile(r"""
        (?:^|[\s;&|({])%s\+?=     # `name=` or `name+=` as a word of its own
        ([^\s;&|()]*\(?)         # 1: the value, up to a space or the first `(`
        """ % name, re.X)
    if name in ZSH_ARRAYS or declared.search(masked, 0, end):
        return "array"
    found = list(assigned.finditer(masked, 0, end))
    if not found:
        return None
    start, stop = found[-1].span(1)
    value = text[start:stop]
    if value == "(":
        return "array"
    if text.startswith("$((", start):
        return "one word"
    if re.search(r"\s|\$\(|`", value):
        return "words"
    return None if "$" in value else "one word"


def find_unsplit(command):
    """(the command form, the variable's name) of the first problem, or None."""
    text = _comment_free(_heredoc_free(command)).replace("\\\n", "")
    masked = QUOTED.sub(lambda quoted: MASK * len(quoted.group()), text)
    if OVERRIDE in masked:
        return None
    for listed in WORD_LIST.finditer(masked):
        if SPLITTING_ON.search(masked, 0, listed.start(1)):
            return None
        start, words = listed.group(1), listed.group(2).split()
        # `set -o name` and `set -A name` do not set `$1`, and a loop over more
        # than one word may name a value whose space is meant, such as a path.
        if not {"-o", "+o", "-A"}.isdisjoint(words) or start != "set" and len(words) > 1:
            continue
        for variable in filter(None, map(VARIABLE.fullmatch, words)):
            name = variable.group(1) or variable.group(2)
            kind = value_kind(name, text, masked, listed.start(1))
            if kind == "words" or kind is None and start == "set":
                return " ".join([*start.split(), *words]).replace(MASK, "."), name
    return None


def main():
    try:
        payload = json.load(sys.stdin)
        command = (payload.get("tool_input") or {}).get("command") or ""
        found = find_unsplit(command) if runs_zsh() else None
    except Exception as exc:
        print(f"no-unsplit-zsh-variable: not checked ({type(exc).__name__}: {exc})", file=sys.stderr)
        return 0
    if found:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": MESSAGE.format(form=found[0], name=found[1])}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
