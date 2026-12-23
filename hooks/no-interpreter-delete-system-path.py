#!/usr/bin/env python3
"""PreToolUse guard: refuse an interpreter one-liner that deletes a system path.

CC Safety Net v2.7.12, the base guard, denies `rm -rf /home` but passes
`python3 -c "import shutil; shutil.rmtree('/home')"` at its standard level
(ai-config#5478, part of #5317).

DENIES a `python -c`, `node -e`/`-p`, `perl -e` or `ruby -e` text (directly,
under a wrapper such as `sudo`, or inside `sh -c`) that calls a deletion
function in `DELETE_CALL` when an argument is one of these, judged by
`protected_path_reason` in `scripts/lib/system_paths.py`:

  * a quoted absolute path that is `/`, a top-level directory, inside a
    system tree, or the home directory or a directory containing it;
  * the home directory by name: `'~'` inside `expanduser` or `expand_path`,
    a leading `$HOME`, or an expression in `HOME_EXPR` such as `Path.home()`.

NOT READ, by choice, so the guard stays small enough to be right: a path the
text computes or keeps in a variable, a relative path, a path glob, a delete
run through `os.system` or `subprocess`, code read from a file or a heredoc,
an interpreter under a launcher that `COMMAND_WRAPPERS` does not list, such as
`uv run`, and every other language. The threat is an honest mistake, not an adversary.
Clearable with `ALLOW_INTERPRETER_DELETE=1` before the command, which the
reply must justify. Fails open on input it cannot parse.
"""
from __future__ import annotations

import json
import os
import posixpath
import re
import sys

try:
    _LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                        "scripts", "lib")
    if _LIB not in sys.path:
        sys.path.insert(0, _LIB)
    from shellcmd import (COMMAND_WRAPPERS, SHELL_KEYWORDS, env_value,
                          shell_c_expansions, simple_commands)
    from system_paths import protected_path_reason, shell_path
    from tool_names import is_shell_tool, shell_command
except Exception as _exc:  # broken install: say so, then allow
    print(f"no-interpreter-delete-system-path: cannot load scripts/lib ({_exc}); "
          "not evaluating", file=sys.stderr)
    simple_commands = None

OVERRIDE = "ALLOW_INTERPRETER_DELETE"
ASSIGNMENT = re.compile(r"\A[A-Za-z_]\w*=")
INTERPRETER = re.compile(r"\A(?:python[\d.]*|node|perl[\d.]*|ruby[\d.]*)\Z")
# The option whose next word is code: `-c`, `-Ic`, `-e`, `-ne`, `-pe`, `--eval`.
CODE_OPTION = re.compile(r"\A(?:-[A-Za-z]*[cep]|--eval|--print)\Z")
# The same with the code attached: `--eval=...`, `-c'import ...'`.
ATTACHED_CODE = re.compile(r"\A(?:--(?:eval|print)=|-[ce](?=\w+\W))(?P<code>.+)", re.S)
HOME_EXPR = (
    r"(?:pathlib\s*\.\s*)?Path\s*\.\s*home\s*\(\s*\)"
    r"|(?:os|require\(\s*['\"](?:node:)?os['\"]\s*\))\s*\.\s*homedir\s*\(\s*\)"
    r"|(?:process\s*\.\s*env|\$ENV)\s*(?:\.\s*HOME|\{\s*['\"]?HOME['\"]?\s*\})\b"
    r"|(?:os\s*\.\s*environ|ENV)\s*\[\s*['\"]HOME['\"]\s*\]"
    r"|Dir\s*\.\s*home\b"
)
LITERAL = r"(?:[rbufRBUF]{0,2}'[^'\n]*'|[rbufRBUF]{0,2}\"[^\"\n]*\"|`[^`\n]*`)"
EXPANDED = r"(?:\w+\s*\.\s*){0,2}(?:expanduser|expand_path)\s*\(\s*['\"][^'\"\n]*['\"]\s*\)"
ARGUMENT = rf"(?:{EXPANDED}|{HOME_EXPR}|{LITERAL})"
DELETE_NAME = (
    r"(?:rmtree|remove_tree|removedirs|rm_rf|rm_r|remove_dir|remove_entry(?:_secure)?"
    r"|rmSync|rmdirSync|unlinkSync|unlink"
    r"|os\s*\.\s*(?:remove|rmdir)"
    r"|FileUtils\s*\.\s*rm(?:_f)?"
    r"|File\s*\.\s*delete"
    r"|(?:fsp?|promises|require\(\s*['\"](?:node:)?fs(?:/promises)?['\"]\s*\))\s*\.\s*(?:rm|rmdir))"
)
DELETE_CALL = re.compile(
    rf"(?<![\w$]){DELETE_NAME}(?!\w)"
    r"\s*\(?\s*\[?\s*(?:path\s*=\s*)?"
    rf"(?P<args>{ARGUMENT}(?:\s*,\s*{ARGUMENT})*)"
    # `'/home' + x`, `'/usr' / x` and `'/usr'.y` are computed paths.
    r"(?!\s*[+/%.])")
DENY = (
    "Refused: this `{program}` one-liner deletes `{target}`, {why}. "
    "CC Safety Net refuses the same `rm -rf`, and rewriting it in another "
    "language does not make it safe. Delete only the literal path you created, "
    "or ask the user to run it. If this case is genuinely safe, put "
    "`{override}=1` before the command and say why "
    "(shared/workflow/destructive-actions-catalog.md)."
)


def _interpreter(argv):
    """`(env, index)` of the interpreter ARGV runs; index None when none."""
    env, wrapped = [], False
    for index, word in enumerate(argv):
        name = posixpath.basename(word)
        if INTERPRETER.match(name):
            return env, index
        if ASSIGNMENT.match(word):
            env.append(word)
        elif name in COMMAND_WRAPPERS:
            wrapped = True
        elif word not in SHELL_KEYWORDS and not wrapped:
            break  # `echo python3 -c ...` runs no interpreter
    return env, None


def _codes(words):
    """Each code text among WORDS, an interpreter's own arguments."""
    take = False
    for word in words:
        attached = ATTACHED_CODE.match(word)
        if CODE_OPTION.match(word):
            # Also after another match: `-Wignore -c` and `-p -e` hold no code.
            take = True
        elif take:
            yield word
            take = False
        elif attached:
            yield attached["code"]


def _tidy(code):
    """CODE with whitespace runs shortened and an escaped backtick unescaped.

    The runs would make `DELETE_CALL` backtrack for minutes. `shlex` leaves
    the backslash that a backtick needs inside a double-quoted word.
    """
    code = code.replace("\\`", "`")
    return re.sub(r"\s+", lambda run: "\n" if "\n" in run[0] else " ", code)


def _path(argument, home):
    """The absolute path ARGUMENT names, or None when this cannot tell."""
    quoted = re.search(r"\A\w{0,2}['\"`](.*)['\"`]\Z", argument, re.S)
    if quoted:
        text = re.sub(r"\A(?:\$HOME\b|\$\{HOME\})", lambda _: home, quoted[1])
    elif "expand" in argument:
        text = re.sub(r"\A~(?=/|\Z)", lambda _: home,
                      re.search(r"['\"]([^'\"]*)['\"]", argument)[1])
    else:
        text = home
    if not text.startswith("/"):
        return None
    return posixpath.normpath(text).replace("//", "/")


def _hit(command, home):
    """`(program, target, why)` for the first protected deletion, or None."""
    for line in shell_c_expansions(command):
        for argv in simple_commands(line) or []:
            env, index = _interpreter(argv)
            if index is None or env_value(env, OVERRIDE) == "1":
                continue
            for code in _codes(argv[index + 1:]):
                for call in DELETE_CALL.finditer(_tidy(code)):
                    for argument in re.findall(ARGUMENT, call["args"]):
                        path = _path(argument, home)
                        why = path and protected_path_reason(path, home)
                        if why:
                            return posixpath.basename(argv[index]), path, why
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception as exc:
        print(f"no-interpreter-delete-system-path: unreadable hook input ({exc})",
              file=sys.stderr)
        return 0
    if (simple_commands is None or not isinstance(payload, dict)
            or not is_shell_tool(payload.get("tool_name"))):
        return 0
    # A shell's `~` is $HOME, which expanduser ignores on Windows.
    home = posixpath.normpath(shell_path(os.environ.get("HOME") or os.path.expanduser("~")))
    hit = _hit(shell_command(payload.get("tool_input")), home)
    if not hit:
        return 0
    program, target, why = hit
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": DENY.format(
            program=program, target=target, why=why, override=OVERRIDE),
    }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
