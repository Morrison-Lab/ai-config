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
import argparse
import ast
import json
import sys
from pathlib import Path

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
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--update-baseline", action="store_true", help="rewrite the baseline from the current tree")
    args = parser.parse_args(argv)
    hooks = [path for path in sorted((root / "hooks").glob("*.py")) if not path.name.startswith("test-")]
    lines = {path.name: own_splits(path.read_text(encoding="utf-8")) for path in hooks}
    counts = {name: len(found) for name, found in lines.items() if found}
    if args.update_baseline:
        (root / BASELINE).write_text(json.dumps(counts, indent=2) + "\n", encoding="utf-8")
        print(f"baseline written: {sum(counts.values())} call(s) in {len(counts)} hook(s)")
        return 0
    baseline = json.loads((root / BASELINE).read_text(encoding="utf-8"))
    wrong = [name for name in sorted({*counts, *baseline}) if counts.get(name, 0) != baseline.get(name, 0)]
    for name in wrong:
        now, before = counts.get(name, 0), baseline.get(name, 0)
        advice = (f"split the command with scripts/lib/shellcmd.py instead (shlex is called on lines {lines[name]})"
                  if now > before else "run this check with --update-baseline and commit the result")
        print(f"::error file=hooks/{name}::{now} own split(s) of a shell command, baseline {before}: {advice}")
    print(f"examined {len(hooks)} hook(s): {sum(counts.values())} own split(s) in {len(counts)} hook(s)")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
