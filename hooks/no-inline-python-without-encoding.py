#!/usr/bin/env python3
"""PreToolUse guard: on Windows, inline Python that opens text with no encoding.

Rule: `memories/python.md`, "`Path.read_text`, `Path.write_text`, and `open`
default to system encoding on Windows (cp1252)".
`scripts/check-text-encoding.py` applies it to files in a repository. Code typed
into a command never reaches a file, so that check cannot see it.
On 2026-10-05 an inline `json.load(open(...))` on Windows misread a settings file.
The session then reported a fault the file did not have, and wrote a repair script
for characters that were not there (ai-config#4288).

It denies on Windows only, for `python -c CODE` and a heredoc that feeds Python
its script, when the code calls `open`, `read_text` or `write_text` in text mode
with no `encoding=`. The check itself is `TextIOVisitor`, which the script above uses.
The fix is one argument, so a denial can always be met.

Deliberate limits:
  - Code that does not parse passes, such as a string the shell builds.
  - Code piped to Python (`echo '...' | python`, or a PowerShell here-string)
    passes, and so does a here-string (`python <<< '...'`).
  - Code attached to the flag (`-c"..."`) and code after a launcher's own options
    (`uv run --with x`, `conda run -n e`) pass.
  - It acts when the hook's own Python is a native Windows build. Cygwin's and
    MSYS2's own builds take a UTF-8 locale by default.
  - `-X utf8` and `PYTHONUTF8=1` pass, since both make UTF-8 the default. The hook
    looks for them, and for the override, anywhere before the code, so a mention in
    an earlier command passes too.
  - Python 3.15 makes UTF-8 the default too. The command does not say which
    version it starts, so the argument is asked for there as well.
Fails open: trouble is named on stderr and denies nothing.
"""
import ast
import json
import os
import re
import sys
import textwrap

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts", "lib"))
from head_commands import commands  # noqa: E402
from pwshcmd import pwsh_commands  # noqa: E402
from sibling import load_sibling  # noqa: E402

# `NAME=1` in Bash, or `$env:NAME = 1` in PowerShell.
OVERRIDE = re.compile(r"\bALLOW_LOCALE_ENCODING\W+1\b")
PYTHON = re.compile(r"python[\d.]*|py")
UTF8_MODE = re.compile(r"""
    \bPYTHONUTF8\W+1\b       # the variable, set in Bash or PowerShell
    | -X\s*utf8(?!=0)        # the option, unless it turns the mode off
    """, re.X)
# The quoted code of `python -c`, where `<<` is a shift and opens no heredoc. Group 1
# is unset for any other string, which is matched so that no search starts inside it.
QUOTED_CODE = re.compile(r"""
    (\bpy(?:thon[\d.]*)?\b[^'"\n;|&<]*[ ]-\w*c\s+)?
    (?:'[^']*'|"(?:[^"\\]|\\.)*")
    """, re.S | re.X)
# What the shell can drop from code as it is typed: escapes, quotes and white space.
DROPPED = re.compile(r"[\\\"'`\s]")
MESSAGE = (
    "Refused: this inline Python opens a text file with no `encoding=`:\n\n    {line}\n\n"
    "On Windows, Python before 3.15 then reads and writes cp1252, so UTF-8 text comes back "
    "with wrong characters and no error. Pass `encoding=\"utf-8\"`. "
    "Override, when the file really is in the system's code page: put "
    "`ALLOW_LOCALE_ENCODING=1` before the command, or `$env:ALLOW_LOCALE_ENCODING = 1;` in "
    "PowerShell. (memories/python.md, ai-config#4288)")


def code_argument(args):
    """The CODE of `python -c CODE`, or None when ARGS run a script instead."""
    args = iter(args)
    for arg in args:
        if re.fullmatch(r"-[A-Za-z]*c", arg):
            return next(args, None)
        if arg in ("-W", "-X"):
            next(args, None)
        elif not arg.startswith("-"):
            return None
    return None


def inline_scripts(tool, command, feeds):
    """The Python source that COMMAND carries. FEEDS is `no-interpreter-heredoc.py`."""
    if tool == "PowerShell":
        argvs = pwsh_commands(command)
    else:
        argvs = [argv[start:] for argv, start, _functions, _heredoc in commands(command) if argv]
        for _delim, body, opener in feeds._PARSER._heredoc_bodies(command):
            feed = feeds.interpreter_feed(opener)
            if feed and PYTHON.fullmatch(feed[0]):
                yield textwrap.dedent(body)  # `<<-` lets a script be indented
    for argv in argvs:
        name, args, _override = feeds._program(argv)
        if not name or not PYTHON.fullmatch(name):
            continue
        code = code_argument(args)
        if code:
            yield code


def first_problem(code, checker):
    """The first line of CODE that opens text with no encoding, or None."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return None
    visitor = checker.TextIOVisitor("<inline>", code.splitlines())
    visitor.visit(tree)
    return next((found.line_content for found in visitor.violations
                 if found.call_kind not in checker.DIFF_ONLY_KINDS), None)


def text_before(command, code):
    """COMMAND up to CODE, found by the characters the shell keeps.

    The parser puts a placeholder in CODE for `$(...)`, so the longest start of
    CODE that COMMAND holds marks the place.
    """
    kept = [spot for spot, char in enumerate(command) if not DROPPED.match(char)]
    text, lead = "".join(command[spot] for spot in kept), DROPPED.sub("", code)
    while lead not in text:
        lead = lead[:-1]
    return command[:kept[text.find(lead)]] if lead else command


def is_excused(command, code):
    """True when COMMAND names the override or UTF-8 mode before CODE starts."""
    before = text_before(command, code)
    return OVERRIDE.search(before) or UTF8_MODE.search(before)


def shifts_hidden(command):
    """COMMAND with `>>` for `<<` in the code of `python -c`.

    The heredoc parser reads any `<<` as an opener. `>>` parses the same in Python.
    """
    return QUOTED_CODE.sub(
        lambda quoted: quoted.group().replace("<<", ">>") if quoted.group(1) else quoted.group(), command)


def find_problem(tool, command):
    if os.environ.get("PYTHONUTF8") == "1":
        return None
    feeds = load_sibling(__file__, "no-interpreter-heredoc.py", required=True)
    checker = load_sibling(
        __file__, os.path.join("..", "scripts", "check-text-encoding.py"), "_text_encoding", required=True)
    command = shifts_hidden(command)
    for code in inline_scripts(tool, command, feeds):
        problem = first_problem(code, checker)
        if problem and not is_excused(command, code):
            return problem
    return None


def main():
    if sys.platform != "win32":
        return 0
    try:
        payload = json.load(sys.stdin)
        command = (payload.get("tool_input") or {}).get("command") or ""
        found = find_problem(payload.get("tool_name"), command)
    except Exception as exc:
        print(f"no-inline-python-without-encoding: not checked ({type(exc).__name__}: {exc})",
              file=sys.stderr)
        return 0
    if found:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": MESSAGE.format(line=found[:200])}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
