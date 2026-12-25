#!/usr/bin/env python3
"""PreToolUse guard: refuse a scripted .bib edit not tied to one entry.

A field line such as `year = {2024},` repeats across a bibliography. A
first-match replace changed hutchinson2024data471 in Morrison-Lab/pds#391 and
bera2024score in Morrison-Lab/sds#568, not the entries meant (ai-config#5229).

DENIES, on a file whose name ends in `.bib`:

- `sed -i` or `perl -i` with an `s` command and no scope. A scope is an entry
  key in the script (`/@book{evans2023,/,/^}/ s/.../.../`) or, for sed, a line
  number or a numbered range (`42s/.../.../`, `40,48s/.../.../`).
- Python, in the command or written to a `.py` file, that names a `.bib` file,
  replaces a literal holding a field (`year = `) and writes, with neither an
  entry key nor a `.count(...) == 1` check
  (`!= 1` and `> 1` count too).

ALLOWS the Edit tool, which refuses text that is not unique, and a command
that starts with `ALLOW_BIB_BULK_EDIT=1`, for a change meant for every entry.
In Python, the comment line `# ALLOW_BIB_BULK_EDIT=1` does the same.

NOT READ, by choice: `sed -f`, a command run through another (`find -exec`,
`uv run`), a file named by a shell variable, a script run by path, and other
languages. A Python text that names a
`.bib` file and replaces a field of some other file is denied too, and the
comment clears it. Fails open on input it cannot parse.
"""
from __future__ import annotations

import json
import os
import re
import sys

try:
    _LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                        "scripts", "lib")
    if _LIB not in sys.path:
        sys.path.insert(0, _LIB)
    from shellcmd import (env_value, shell_c_expansions, simple_commands,
                          strip_env)
    from tool_names import (is_shell_tool, is_write_tool, shell_command,
                            write_target)
except Exception as _exc:  # broken install: say so, then allow
    print(f"no-unscoped-bib-edit: cannot load scripts/lib ({_exc}); "
          "not evaluating", file=sys.stderr)
    simple_commands = None

OVERRIDE = "ALLOW_BIB_BULK_EDIT"
EDITORS = {"sed", "gsed", "perl"}
# An entry key: `@book{evans2023`, or the sed address `/{evans2023,/,/^}/`.
KEY = re.compile(r"@[^\s{/]{0,40}\{[\w:.+-]+|\{[\w:.+-]+,?/\s*,\s*[/+\d]")
# Not `0,/re/` or `1,$`, which reach the first match or the whole file.
LINE_NUMBER = re.compile(r"\s*[1-9]\d*(?:,(?:[1-9]\d*|/[^/]*/))?\s*[s{]")
SUBSTITUTE = re.compile(r"(?<![\w\\])s[/|#,:!%@~{]")
IN_PLACE = re.compile(r"-[a-zA-Z0-9]*i|--in-place")
SCRIPT_FLAG = re.compile(r"-[a-zA-Z0-9]*e|--expression")
# A script joined to its flag: `-e's/a/b/'`, `-pe's/a/b/'`.
JOINED_SCRIPT = re.compile(r"--expression=(.+)|-[a-zA-Z0-9]*?e(.+)", re.S)
# macOS sed takes the backup suffix as its own argument: `sed -i '' 's/a/b/'`.
BACKUP_SUFFIX = re.compile(r"(?:\.\w+)?")
FIELD = (r"(?:address|author|booktitle|doi|edition|editor|isbn|journal|month|"
         r"note|number|pages|publisher|series|title|url|urldate|volume|year)")
FIELD_LITERAL = re.compile(r"""["'][^"'\n]{0,40}\b""" + FIELD + r"""\s{0,20}=""", re.I)
REPLACES = re.compile(r"\.replace\(|\bre\.subn?\(")
WRITES = re.compile(r"\.write_text\(|\.write\(|\.writelines\(")
ONE_MATCH = re.compile(r"\.count\([^\n]{0,200}\)\s*(?:[!=]=|>)\s*1\b")
MARKER = re.compile(r"^[ \t]*#[ \t]*" + OVERRIDE + r"=1\b", re.M)
PYTHON = re.compile(r"python[\d.]*$")
# The deny text lives in hooks/messages/ (shared/coding/prose-in-files.md).
DENY_FILE = os.path.join(os.path.dirname(os.path.realpath(__file__)),
                         "messages", "no-unscoped-bib-edit.md")
DENY_FALLBACK = "Refused: this {what} on a .bib file names no entry key."


def _deny_text(what):
    """The deny text from DENY_FILE, or DENY_FALLBACK if unreadable."""
    try:
        with open(DENY_FILE, encoding="utf-8") as handle:
            template = handle.read().strip()
    except OSError:
        template = DENY_FALLBACK
    return template.format(what=what, override=OVERRIDE)


def _editor_scripts(program, args):
    """The scripts ARGS passes to sed or perl: each -e value, or sed's first operand."""
    scripts = [args[i + 1] for i, arg in enumerate(args[:-1])
               if SCRIPT_FLAG.fullmatch(arg)]
    joined = [JOINED_SCRIPT.fullmatch(arg) for arg in args]
    scripts += [hit[1] or hit[2] for hit in joined if hit]
    if not scripts and program != "perl":
        scripts = [arg for arg in args if not arg.startswith("-")
                   and not BACKUP_SUFFIX.fullmatch(arg)][:1]
    return scripts


def _scoped(program, script):
    """True when SCRIPT names an entry key or, for sed, a line number."""
    return bool(KEY.search(script)
                or (program != "perl" and LINE_NUMBER.match(script)))


def _unscoped_editor(argv):
    """`sed -i` or `perl -i` when ARGV is an unscoped .bib substitution, else None."""
    env, words = strip_env(argv)
    if not words or env_value(env, OVERRIDE) == "1":
        return None
    program, args = os.path.basename(words[0]), words[1:]
    if (program not in EDITORS or not any(arg.endswith(".bib") for arg in args)
            or not any(IN_PLACE.match(arg) for arg in args)):
        return None
    for script in _editor_scripts(program, args):
        if SUBSTITUTE.search(script) and not _scoped(program, script):
            return f"`{program} -i` substitution"
    return None


def _unscoped_python(text):
    """True when Python TEXT replaces a .bib field with no key or count check."""
    return bool(".bib" in text and REPLACES.search(text) and WRITES.search(text)
                and FIELD_LITERAL.search(text)
                and not ONE_MATCH.search(text) and not KEY.search(text)
                and not MARKER.search(text))


def _runs_python(argv):
    """True when ARGV runs Python without the override."""
    env, words = strip_env(argv)
    return bool(words and PYTHON.match(os.path.basename(words[0]))
                and env_value(env, OVERRIDE) != "1")


def _shell_hit(command):
    """What to refuse in COMMAND, or None."""
    if ".bib" not in command:
        return None
    python_hit = _unscoped_python(command)
    for line in shell_c_expansions(command):
        for argv in simple_commands(line) or []:
            what = _unscoped_editor(argv)
            if what:
                return what
            if python_hit and _runs_python(argv):
                return "Python replacement"
    return None


def _write_hit(inp):
    """What to refuse in a Write of a Python file, or None."""
    text = inp.get("content") if isinstance(inp, dict) else None
    if (isinstance(text, str) and write_target(inp).endswith(".py")
            and _unscoped_python(text)):
        return "Python replacement"
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception as exc:
        print(f"no-unscoped-bib-edit: unreadable hook input ({exc})", file=sys.stderr)
        return 0
    if simple_commands is None or not isinstance(payload, dict):
        return 0
    name, inp = payload.get("tool_name"), payload.get("tool_input")
    what = None
    if is_shell_tool(name):
        what = _shell_hit(shell_command(inp))
    elif is_write_tool(name):
        what = _write_hit(inp)
    if what:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": _deny_text(what),
        }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
