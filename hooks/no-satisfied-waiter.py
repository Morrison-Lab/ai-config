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

`grep` runs from an argument list, with no shell, on regular files of up to
20 MB. The denial never shows the line that matched, since the file can hold a
secret.

Bash has too many ways to change what a loop reads for a hook to follow them, so
the hook reads one form and skips everything else:

  - before the loop, only these, joined by `;`, a new line or `&&`: `name=value`
    with a lowercase name and a value of PLAIN characters, but not `path`, which
    zsh ties to `PATH`; `cd DIR` with an absolute PLAIN folder and no `..`, since
    `CDPATH` can lead a relative one elsewhere; `echo` or `sleep` with no dollar
    sign or backtick
  - or, in the loop's place, `bash -c '...'` or `sh -c '...'`, with or without
    `timeout N`, whose script has this same form and holds no variable
  - only the first wait is read. While it waits, another program can write to or
    empty the file of a later one, so no one can tell yet if that one is over
  - the condition is one `grep` with the options of OPTIONS, one pattern and at
    least one file. A variable in it is `$HOME` or one set as above
  - the pattern is PLAIN, or stands in the command between quotes on one line
  - every file has a PLAIN name, after a `~/` or not, and is there, and is not a
    folder or a pipe
  - the whole command has no `<` or `>`, since a redirection or a `<(...)` could
    empty the watched file. Output to `/dev/null` and `2>&1` are fine
  - the command has no dollar sign that quotes or a backslash keep, as in
    `'$HOME'`, and no string in `$'...'`, since the words lose their quotes before
    the hook reads them
  - `grep` is the one on the hook's own `PATH`

Because the quotes are lost, the hook misreads three things: it takes `"~/log"` for
a file in the home folder, the `;` of `echo ";"` for the end of a command, and a
bare pattern for a quoted one when the command holds the same text in quotes too.

`while grep ... FILE`, which waits for text to go away, is out of scope: a file
without the text can mean that the work is over.
Fails open: trouble is named on stderr and denies nothing.
"""
import json
import os
import re
import shutil
import stat
import subprocess
import sys

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from shellcmd import (  # noqa: E402
    is_operator_token, payload_dir, shell_tokens, without_redirections)

NAME = "no-satisfied-waiter"
OVERRIDE = "ALLOW_SATISFIED_WAITER=1"
REASON_FILE = os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "messages", f"{NAME}.md")
REASON_FALLBACK = (f"[hook: {NAME}] Denied: this loop waits until `{{grep}}` matches, and it "
                   "matches already. To run it anyway, start the command with `{override};`.")
TOOLS = {"Bash", "Monitor"}
GREPS = {"grep", "egrep", "fgrep"}
# Text that means the same with and without quotes, and that sets nothing.
PLAIN = re.compile(r"[\w./:@%+,-]+", re.A)
OPTIONS = re.compile(r"-[EFGPahinqsvwxHy]+")
ASSIGNMENT = re.compile(rf"(?!path=)([a-z][a-z0-9_]*)=({PLAIN.pattern})", re.A)
# zsh reads a modifier after `$name:`, so that is no variable here.
VARIABLE = re.compile(r"\$(?:([A-Za-z_]\w*)(?![\w:])|\{([A-Za-z_]\w*)\})")
# What is left of `$` syntax after VARIABLE. A `$` that ends a regex is plain.
SUBSTITUTION = re.compile(r"`|\$[-\w{([!$@*#?]")
# What a scan for quotes steps over whole: a comment, which starts after a space or
# an operator, an escape, `$'` or `$"` (group 1), and a quoted span, with the text
# of a single-quoted one in group 2.
QUOTED = re.compile(r"""(?<![^\s;&|()<>])#[^\n]*|\\.|(\$['"])|"(?:\\.|[^"\\])*"|'([^']*)'""", re.S)
# A redirection that writes to no file.
NO_FILE = re.compile(r"(?:(?:\d*|&)>\s*/dev/null|\d*>&\d)(?=[\s;&|)'\"]|$)")
# What may stand between a harmless command and the loop, newlines read as `;`.
JOINS = {"", "&&"}
MAX_BYTES = 20_000_000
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
        command = argv[1:] if argv[0] in ("do", "then", "else") else argv
        if command[:1] == ["sleep"]:
            return True
    return False


def read_grep(argv, values, command):
    """`(options, pattern, paths)` of a plain `grep` ARGV in COMMAND, or None to skip it."""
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
    if not all(PLAIN.fullmatch(path.removeprefix("~/")) for path in paths):
        return None
    if not (PLAIN.fullmatch(pattern[0]) or f"'{pattern[0]}'" in command
            or f'"{pattern[0]}"' in command):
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
    """True when the `grep` PROGRAM matches its files as they are."""
    found = shutil.which(os.path.basename(program))
    if not found or ("/" in program and
                     os.path.realpath(os.path.join(cwd, program)) != os.path.realpath(found)):
        return False
    options, pattern, paths = parts
    paths = [os.path.join(cwd, os.path.expanduser(path)) for path in paths]
    if not all(map(readable, paths)):
        return False
    done = subprocess.run(
        [found, *options, "-q", "-e", pattern, "--", *paths],
        stdin=subprocess.DEVNULL, capture_output=True, timeout=SECONDS, check=False)
    return done.returncode == 0


def inner_script(argv):
    """The script of `bash -c SCRIPT`, with or without `timeout N`, else None."""
    words = without_redirections(argv)
    if words[:1] == ["timeout"]:
        words = words[2:]
    return words[2] if len(words) == 3 and words[:2] in (["bash", "-c"], ["sh", "-c"]) else None


def folder_after(argv):
    """The folder that `cd DIR` leads to when DIR is plain and absolute, else None."""
    if len(argv) != 2 or not os.path.isabs(argv[1]) or not PLAIN.fullmatch(argv[1]):
        return None
    return None if ".." in argv[1].split("/") else argv[1]


def satisfied_wait(command, cwd, values):
    """The `grep` of a wait in COMMAND that is over already, else None."""
    if re.search("[<>]", NO_FILE.sub("", command)) or has_literal_dollar(command):
        return None
    commands = split_commands(shell_tokens(command) or [])
    for index, (argv, operator) in enumerate(commands):
        grep = grep_of(argv)
        if grep:
            parts = read_grep(grep, values, command)
            over = parts and waits(commands[index + 1:]) and matches_now(grep[0], parts, cwd)
            return " ".join(grep) if over else None
        script = inner_script(argv)
        if script:
            # In double quotes, the outer shell fills in a variable before `bash` runs.
            return None if VARIABLE.search(script) else satisfied_wait(script, cwd, {})
        if operator.strip(";") not in JOINS or without_redirections(argv) != argv:
            return None
        found = [ASSIGNMENT.fullmatch(word) for word in argv]
        if all(found):
            values.update(match.groups() for match in found)
        elif argv[0] == "cd":
            cwd = folder_after(argv)
            if cwd is None:
                return None
        elif argv[0] not in ("echo", "sleep") or re.search(r"[$`]", " ".join(argv)):
            return None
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
        home = os.path.expanduser("~")
        values = {"HOME": home} if PLAIN.fullmatch(home) else {}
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
