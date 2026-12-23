"""Splits a PowerShell command line into the simple commands it runs.

`shellcmd.py` reads Bash. PowerShell escapes with a backtick, doubles a quote
to keep it, and has here-strings and block comments, so reading it as Bash
loses commands and invents others (ai-config#6997).

Limits: a command built at run time (`Invoke-Expression`, a program name in a
variable) or held in a `$(...)` inside a double-quoted string is not seen.
"""
import re

BACKTICK = chr(96)
RX_HERE_STRING = re.compile(
    r"""@(['"])[ \t]*\r?\n(.*?)(?:\r?\n)?^\1@""", re.DOTALL | re.MULTILINE)
RX_BLOCK_COMMENT = re.compile(r"<#.*?(?:#>|\Z)", re.DOTALL)
RX_LINE_COMMENT = re.compile(r"#[^\r\n]*")
RX_VARIABLE = re.compile(r"\$\{[^}]*\}")
RX_ESCAPED = re.compile(BACKTICK + r"(\r?\n|.)", re.DOTALL)
# One quoted string, with `''` or `""` for a quote inside it.
RX_SINGLE = re.compile(r"'((?:[^']|'')*)'")
RX_DOUBLE = re.compile(r'"((?:[^"' + BACKTICK + r']|""|' + BACKTICK + r'.)*)"', re.DOTALL)
SEPARATORS = frozenset(";|&(){}\r\n")
# Words that may stand before a command in the same statement.
PREFIXES = frozenset({".", "return"})


def _tokens(text):
    """Yields (text, was quoted at its start), or None where a command ends."""
    word, quoted, i = None, False, 0
    while i < len(text):
        ch = text[i]
        piece, step, literal = ch, 1, False
        if m := RX_ESCAPED.match(text, i):
            newline = m[1].endswith("\n")
            piece, step = " " if newline else m[1], len(m[0])
            literal = not newline
        elif m := RX_HERE_STRING.match(text, i):
            piece, step, literal = m[2], len(m[0]), True
        elif m := RX_SINGLE.match(text, i):
            piece, step, literal = m[1].replace("''", "'"), len(m[0]), True
        elif m := RX_DOUBLE.match(text, i):
            inner = RX_ESCAPED.sub(lambda e: e[1], m[1].replace('""', '"'))
            piece, step, literal = inner, len(m[0]), True
        elif m := RX_VARIABLE.match(text, i):
            piece, step, literal = m[0], len(m[0]), True
        elif word is None and (m := RX_BLOCK_COMMENT.match(text, i) or RX_LINE_COMMENT.match(text, i)):
            piece, step = " ", len(m[0])
        if literal or not (piece in SEPARATORS or piece.isspace()):
            if word is None:
                word, quoted = "", ch in "'\"@" and literal
            word += piece
        else:
            if word is not None:
                yield word, quoted
                word = None
            if piece in SEPARATORS:
                yield None
                if piece == "&":
                    yield "&", False
        i += step
    if word is not None:
        yield word, quoted
    yield None


def _strip_assignment(command):
    """The command left after an assignment, such as `[type] $x =` or `$x.y +=`.

    PowerShell reads a statement that starts with `$` or `[` as an expression,
    so only what follows its first `=` can be a command.
    """
    if not command or command[0][1] or command[0][0][:1] not in ("$", "["):
        return command
    for i, (word, quoted) in enumerate(command):
        if "=" in word and not quoted:
            rest = word.partition("=")[2]
            return ([(rest, False)] if rest else []) + command[i + 1:]
    return command


def pwsh_commands(text):
    """The argument lists of the commands a PowerShell command line runs.

    A statement that starts with a quoted string prints it, and runs it only
    after the call operator (`& "C:/gh.exe" ...`).
    """
    commands, current = [], []
    for token in _tokens(text):
        if token is not None:
            current.append(token)
            continue
        current = _strip_assignment(current)
        called = False
        while current and not current[0][1] and current[0][0] in PREFIXES | {"&"}:
            called = current[0][0] != "return"
            current = current[1:]
        if current and (called or not current[0][1]):
            commands.append([word for word, _quoted in current])
        current = []
    return commands
