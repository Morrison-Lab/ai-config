#!/usr/bin/env python3
"""Fail a `copytree` call that also copies `__pycache__` (ai-config#7865).

Python writes a `.pyc` file under a temporary name and then renames it. The test suites
run in parallel, so another process can do that between `copytree`'s listing and its
copy, which then raises `shutil.Error` with no fault in the change under test
(ai-config#7851, 2026-12-31).

The condition: a call to `copytree` in `hooks/` or `scripts/` whose `ignore` argument
does not hold the string `"__pycache__"`. Every copy names it, a copy of a folder with
no Python in it too, since it costs nothing there. `"*.pyc"` is not enough: the
temporary name ends in a number.

Exit codes: 0 clean, 1 a finding or a file that does not parse, 2 no call was found.

Run: python3 scripts/check-copytree-pycache.py [root directory]
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

FOLDERS = ("hooks", "scripts")


def is_copytree(node: ast.AST) -> bool:
    return isinstance(node, ast.Call) and "copytree" in (
        getattr(node.func, "attr", None), getattr(node.func, "id", None))


def skips_pycache(call: ast.Call) -> bool:
    ignore = [k.value for k in call.keywords if k.arg == "ignore"] + call.args[3:4]
    return any(isinstance(part, ast.Constant) and part.value == "__pycache__"
               for arg in ignore for part in ast.walk(arg))


def main(argv: list[str]) -> int:
    root = Path(argv[0]) if argv else Path(__file__).resolve().parent.parent
    calls, bad = 0, 0
    for path in sorted(p for folder in FOLDERS for p in (root / folder).rglob("*.py")):
        name = path.relative_to(root)
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, ValueError) as err:
            print(f"{name}: could not be parsed: {err}")
            bad += 1
            continue
        for call in filter(is_copytree, ast.walk(tree)):
            calls += 1
            if not skips_pycache(call):
                print(f"{name}:{call.lineno}: this copy can fail when another process renames a "
                      '.pyc file. Pass ignore=shutil.ignore_patterns("__pycache__").')
                bad += 1
    print(f"Examined {calls} copytree call(s); {bad} problem(s).")
    return 1 if bad else 0 if calls else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
