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
RX_EXPRESSION = re.compile(r"[$\[\]]|[-+*/%?]*=")
SEPARATORS = frozenset(";|&(){}\r\n")


def _tokens(text):
    """Yields (text, was quoted at its start), or None where a command ends."""
    word, quoted, i = None, False, 0
    while i < len(text):
        ch = text[i]
        piece, step, literal = ch, 1, False
        if m := RX_ESCAPED.match(text, i):
            # A backtick at a line end separates words. It never joins them: inside
            # a word PowerShell keeps the newline (ScanGenericToken and Backtick in
            # its tokenizer.cs), so `g`, backtick, newline, `h` does not run gh.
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


def _strip_assignments(command):
    """The command left after `return` and each assignment (`$x = [type] $y.z += ...`).

    PowerShell reads a statement that starts with `$` or `[` as an expression,
    so only what follows an `=` in it can be a command. `]` and an operator
    start what is left of `$x[(1)] =` and `$x.f() +=` after a parenthesis.
    """
    if command and command[0][0].lower() == "return" and not command[0][1]:
        command = command[1:]
    while command and not command[0][1] and RX_EXPRESSION.match(command[0][0]):
        end = next((i for i, (word, quoted) in enumerate(command)
                    if "=" in word and not quoted), None)
        if end is None:
            break
        rest = command[end][0].partition("=")[2]
        command = ([(rest, False)] if rest else []) + command[end + 1:]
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
        current = _strip_assignments(current)
        called = False
        while current and current[0] in ((".", False), ("&", False)):
            called = True
            current = current[1:]
        if current and (called or not current[0][1]):
            commands.append([word for word, _quoted in current])
        current = []
    return commands
