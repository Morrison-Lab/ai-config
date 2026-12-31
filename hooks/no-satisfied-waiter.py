#!/usr/bin/env python3
"""PreToolUse guard: a waiting loop whose `grep` already matches when it starts.

Rule: `memories/shell.md`, "A waiter's condition must be false when it starts".
On 2026-09-22 a session waited for a reviewer with
`until grep -q "Reviewed-Commit" "$transcript"`. The reviewer's own instructions
sit in that transcript and hold those words, so the loop ended at once and
printed that a verdict was there. The reviewer had written none (ai-config#3880).

The hook runs the loop's own `grep` once, on the files as they are now, and
denies when the loop would end without waiting:

  - `until grep ... FILE; do ... sleep ... done`, when the `grep` matches now
  - `while ! grep ... FILE; do ... sleep ... done`, the same wait written the
    other way

It also reads a loop inside `bash -c '...'`. `grep` runs from an argument list,
with no shell, on regular files of up to 20 MB. The denial never shows the line
that matched, since the file can hold a secret.

It skips, and does not guess, when any of these hold:

  - the condition is more than one `grep`: a pipe, `&&`, `||`, `[ ... ]`
  - the `grep` is in the loop's body, as in `for i in $(seq 60); do grep -q x log
    && break; sleep 5; done` or a `while true` loop
  - the pattern or a path holds a substitution, or a variable other than `$HOME`
    that the same command does not set to plain text
  - the command holds a dollar sign that the shell leaves alone, as in `'$HOME'`
    or `\\$HOME`, or a string in `$'...'`, since the words lose their quotes before
    the hook reads them
  - a file does not exist yet or is named by a wildcard, or `grep` reads a folder
    or standard input
  - `grep` has an option that OPTIONS does not list, a second `-e`, or an option
    after the pattern
  - any command but `cd`, `echo`, `export`, `printf`, `set`, `sleep` or an
    assignment runs before the loop, also inside `$(...)`, since it could empty
    the file or rewrite it
  - the command sets `HOME`, uses `printf -v`, or sets a variable in front of
    `bash -c`
  - `||`, a pipe, a background job or a closed subshell comes before the loop, as
    in `cd dir || exit 1; until ...`

Because the quotes are lost, the hook also misreads what the shell treats in
another way with and without quotes: `"~/log"` is taken for a file in the home
folder, and an unquoted `x{1,2}`, wildcard or variable with a space for one word.

`while grep ... FILE`, which waits for text to go away, is out of scope: a file
without the text can mean that the work is over.
Fails open: trouble is named on stderr and denies nothing.
"""
import json
import os
import re
import stat
import subprocess
import sys

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from shellcmd import (  # noqa: E402
    is_operator_token, move_dir, nested_shell_commands, payload_dir, shell_tokens,
    without_redirections)

NAME = "no-satisfied-waiter"
OVERRIDE = "ALLOW_SATISFIED_WAITER=1"
REASON_FILE = os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "messages", f"{NAME}.md")
REASON_FALLBACK = (f"[hook: {NAME}] Denied: this loop waits until `{{grep}}` matches, and it "
                   "matches already. To run it anyway, start the command with `{override};`.")
TOOLS = {"Bash", "Monitor"}
GREPS = {"grep", "egrep", "fgrep"}
# Commands that leave a watched file alone when they have no redirection.
HARMLESS = {"echo", "printf", "set", "sleep"}
OPTIONS = re.compile(r"-[EFGPahinqsvwxHy]+")
ASSIGNMENT = re.compile(r"([A-Za-z_]\w*)=(.*)", re.S)
VARIABLE = re.compile(r"\$(?:([A-Za-z_]\w*)|\{([A-Za-z_]\w*)\})")
# What is left of `$` syntax after VARIABLE. A `$` that ends a regex is plain.
SUBSTITUTION = re.compile(r"`|\$[-\w{([!$@*#?]")
# What a scan for quotes steps over whole: a comment, which starts after a space or
# an operator, an escape, `$'` or `$"` (group 1), and a quoted span, with the text
# of a single-quoted one in group 2.
QUOTED = re.compile(r"""(?<![^\s;&|()<>])#[^\n]*|\\.|(\$['"])|"(?:\\.|[^"\\])*"|'([^']*)'""", re.S)
COMMAND_INSIDE = re.compile(r"`|\$\(")
# What may stand between a harmless command and the loop, newlines read as `;`.
JOINS = {"", "&&"}
MAX_BYTES = 20_000_000
MAX_DEPTH = 3
SECONDS = 5


def expand(text, values):
    """TEXT with its variables replaced from VALUES, or None when one is unknown."""
    names = [a or b for a, b in VARIABLE.findall(text)]
    if any(values.get(name) is None for name in names):
        return None
    if SUBSTITUTION.search(VARIABLE.sub("", text)):
        return None
    return VARIABLE.sub(lambda m: values[m.group(1) or m.group(2)], text)


def has_literal_dollar(command):
    """True when quotes or a backslash keep a `$name` in COMMAND from expanding."""
    return "\\$" in command or any(
        span.group(1) or VARIABLE.search(span.group(2) or "") for span in QUOTED.finditer(command))


def split_commands(tokens):
    """`[(argv, operator after it)]` for a token stream, in order."""
    commands, argv = [], []
    for token in tokens:
        if not is_operator_token(token):
            argv.append(token)
            continue
        if argv:
            commands.append((argv, token))
        argv = []
    if argv:
        commands.append((argv, ""))
    return commands


def grep_of(argv):
    """The `grep` argv whose match ends a loop that opens with ARGV, else None."""
    if argv[0] == "until":
        rest = argv[1:]
    elif argv[:2] == ["while", "!"]:
        rest = argv[2:]
    else:
        return None
    return rest if rest and os.path.basename(rest[0]) in GREPS else None


def waits(commands):
    """True when COMMANDS, which follow a loop's condition, are a body that sleeps."""
    if not commands or commands[0][0][0] != "do":
        return False
    for argv, _operator in commands:
        if argv[0] == "done":
            return False
        if "sleep" in argv[:2]:
            return True
    return False


def read_grep(argv, values):
    """`(options, pattern, paths)` of a plain `grep` ARGV, or None to skip it."""
    words = [expand(word, values) for word in without_redirections(argv)[1:]]
    if None in words:
        return None
    options = []
    while words and words[0].startswith("-") and words[0] != "--":
        if words[0] == "-e":
            break
        if not OPTIONS.fullmatch(words[0]):
            return None
        options.append(words.pop(0).replace("q", ""))
    marker = words.pop(0) if words and words[0] in ("-e", "--") else ""
    pattern, paths = words[:1], words[1:]
    if marker != "--" and paths[:1] == ["--"]:
        paths.pop(0)
    if not paths or any(path.startswith("-") for path in paths):
        return None
    return [option for option in options if option != "-"], pattern[0], paths


def readable(path):
    """True when PATH is a regular file that is small enough to search."""
    try:
        info = os.stat(path)
    except (OSError, ValueError):
        return False
    return stat.S_ISREG(info.st_mode) and info.st_size <= MAX_BYTES


def matches_now(program, parts, cwd):
    """True when the `grep` matches its files as they are."""
    options, pattern, paths = parts
    paths = [os.path.join(cwd, os.path.expanduser(path)) for path in paths]
    if not all(map(readable, paths)):
        return False
    done = subprocess.run(
        [program, *options, "-q", "-e", pattern, "--", *paths],
        stdin=subprocess.DEVNULL, capture_output=True, timeout=SECONDS, check=False)
    return done.returncode == 0


def learn(argv, values):
    """Record in VALUES what an all-assignment ARGV sets; False when it is not one."""
    words = argv[1:] if argv[0] == "export" else argv
    found = [ASSIGNMENT.fullmatch(word) for word in words]
    if not all(found):
        return False
    if any(match.group(1) == "HOME" for match in found):
        return False  # `~` would still be read as the old home folder
    for match in found:
        values[match.group(1)] = expand(match.group(2), values)
    return True


def satisfied_wait(command, cwd, values, depth=0):
    """The `grep` of a wait in COMMAND that is over already, else None."""
    commands = split_commands(shell_tokens(command) or [])
    for index, (argv, operator) in enumerate(commands):
        grep = grep_of(argv)
        if grep:
            parts = None if has_literal_dollar(command) else read_grep(grep, values)
            if not parts or not waits(commands[index + 1:]):
                return None
            over = matches_now(os.path.basename(grep[0]), parts, cwd)
            return " ".join(grep) if over else None
        nested = nested_shell_commands(without_redirections(argv))
        if nested:
            if ASSIGNMENT.fullmatch(argv[0]):
                return None
            # In single quotes the inner shell expands `$t`, and it has not seen
            # what this command set.
            seen = {"HOME": values["HOME"]} if has_literal_dollar(command) else values
            return nested_wait(nested, cwd, seen, depth)
        if (operator.strip(";") not in JOINS or without_redirections(argv) != argv
                or any(map(COMMAND_INSIDE.search, argv))):
            return None
        if argv[0] == "cd":
            words = [expand(word, values) for word in argv]
            cwd = None if None in words else move_dir(words, cwd)
            if cwd is None:
                return None
        elif argv[:2] == ["printf", "-v"]:
            return None
        elif not learn(argv, values) and argv[0] not in HARMLESS:
            return None
    return None


def nested_wait(scripts, cwd, values, depth):
    """`satisfied_wait` for the SCRIPTS that a shell may be handed with `-c`."""
    if depth >= MAX_DEPTH:
        return None
    for script in scripts:
        found = satisfied_wait(script, cwd, dict(values), depth + 1)
        if found:
            return found
    return None


def reason(grep):
    """The denial for GREP, from REASON_FILE, or a short one if it cannot be read."""
    try:
        with open(REASON_FILE, encoding="utf-8") as handle:
            text = handle.read().strip()
    except OSError as exc:
        print(f"{NAME}: cannot read {REASON_FILE} ({exc}); using the short message",
              file=sys.stderr)
        text = REASON_FALLBACK
    return text.replace("{override}", OVERRIDE).replace("{grep}", grep)


def main():
    try:
        payload = json.load(sys.stdin)
        command = (payload.get("tool_input") or {}).get("command")
        if payload.get("tool_name") not in TOOLS or not isinstance(command, str):
            return 0
        if "grep" not in command or OVERRIDE in command:
            return 0
        values = {"HOME": os.path.expanduser("~")}
        found = satisfied_wait(command, payload_dir(payload), values)
    except Exception as exc:  # fail open, but say so
        print(f"{NAME}: {type(exc).__name__}: {exc}; not gating", file=sys.stderr)
        return 0
    if found:
        out = {"hookEventName": "PreToolUse", "permissionDecision": "deny",
               "permissionDecisionReason": reason(found)}
        print(json.dumps({"hookSpecificOutput": out}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
