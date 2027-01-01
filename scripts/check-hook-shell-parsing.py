#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Fail when a hook splits shell commands on its own (ai-config#5307).

scripts/lib/shellcmd.py is the one splitter for all hooks: it knows heredocs,
comments, subshells, `git -C` and environment prefixes. A hook that calls
`shlex.split` or `shlex.shlex` itself misses some of those, and each miss was
fixed one hook at a time. The hooks that already did so are counted in
scripts/hook-shell-parsing-baseline.json, where a count may only fall.

- Do: call `simple_commands` or `shell_tokens` from shellcmd, and
  teach shellcmd what it cannot read yet.
- Don't: raise a count in the baseline for a new call, unless the text that it
  splits is no shell command (a setting, for example). Say so in the pull request.

It reads the parsed source, so a mention of `shlex` in a comment or a string is
not counted. Not seen, and left to the reviewer: a split with a regular expression or
`str.split`, a splitter that is passed on and not called (`map(shlex.split, x)`),
a star import, and a call moved into another module of scripts/lib.

Run with --update-baseline after moving a hook to shellcmd.
Exit 0 when every count equals the baseline, 1 otherwise.
"""
import ast
import sys
from pathlib import Path

from lib.hook_baseline import run_baseline_check

ROOT = Path(__file__).resolve().parent.parent
BASELINE = "scripts/hook-shell-parsing-baseline.json"
SPLITTERS = {"split", "shlex"}


def own_splits(source):
    """The lines of SOURCE that call a splitter of the standard library's shlex."""
    tree = ast.parse(source)
    modules, names = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules |= {alias.asname or alias.name for alias in node.names if alias.name == "shlex"}
        elif isinstance(node, ast.ImportFrom) and node.module == "shlex":
            names |= {alias.asname or alias.name for alias in node.names if alias.name in SPLITTERS}
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)]
    return sorted(call.lineno for call in calls if is_splitter(call.func, modules, names))


def is_splitter(func, modules, names):
    """Whether the called FUNC is `shlex.split` or `shlex.shlex`, under the names the file gave them."""
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
        return func.value.id in modules and func.attr in SPLITTERS
    return isinstance(func, ast.Name) and func.id in names


def main(argv=None, root=ROOT):
    return run_baseline_check(argv, root, BASELINE, own_splits, "own command split",
                              "split the command with scripts/lib/shellcmd.py instead")


if __name__ == "__main__":
    sys.exit(main())
