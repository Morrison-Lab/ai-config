"""Spell out what a shell `for` loop over literal words runs.

A hook that looks for a repository or PR number in a command misses
`for n in 931 932; do gh api repos/o/r/pulls/$n; done`, where the number is
written once and the path once (ai-config#6264, ai-config#6292).

One form is read: a `for VAR in WORDS` loop, closed by `done`, whose words are
all literal. `set -- $VAR` in its body splits a quoted word into `$1`, `$2`.
A word list holding `$`, a backtick, a glob or a brace is left alone, since its
words are known only when it runs. So is a loop inside another loop.
"""
import re
import shlex

FOR_RX = re.compile(
    r"\bfor\s+([A-Za-z_]\w*)\s+in\s+([^;\n]+)[;\n]\s*do\b(.*?)[;\n]\s*done\b", re.S)
NOT_LITERAL_RX = re.compile(r"[$`*?\[{(<>|&\\]")
VAR_RX = re.compile(r"\$(?:\{(\w+)\}|([A-Za-z_]\w*|\d))")
MAX_WORDS = 50


def expand_loops(command):
    """`command`, followed by each readable loop's body written out for each word."""
    out = [command]
    for loop in FOR_RX.finditer(command):
        var, listed, body = loop.groups()
        if NOT_LITERAL_RX.search(listed) or re.search(r"\bfor\s+\w+\s+in\b", body):
            continue
        try:
            words = shlex.split(listed)
        except ValueError:
            continue
        splits = re.search(r"\bset\s+--\s+\$(?:%s\b|\{%s\})" % (var, var), body)
        for word in words[:MAX_WORDS]:
            values = {var: word}
            if splits:
                values.update((str(i), part) for i, part in enumerate(word.split(), 1))
            out.append(VAR_RX.sub(
                lambda m, v=values: v.get(m.group(1) or m.group(2), m.group(0)), body))
    return "\n".join(out)
