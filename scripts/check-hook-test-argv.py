#!/usr/bin/env python3
"""List hook tests whose fake commands never look at what they were asked (ai-config#2458).

A hook test can put a fake `gh` on `PATH` that returns the same fixture whatever its
arguments are. The suite then passes while the hook asks the wrong question: on
ai-config#2447 (2026-08-27), changing `headRefName` to `baseRefName` in the hook's
query, and dropping `--base`, each left every case green.

The condition: the test puts programs on `PATH`, and none of the script texts it
writes (string constants that open with `#!`) reads its arguments (`sys.argv` in
Python; `$1`, `$@`, `$*` or `$#` in shell).

Exit 1 on a finding. A test whose fakes have nothing to read, such as fakes that only
have to fail, says so in a comment: `# argv-not-read: <reason>`.

Run: python3 scripts/check-hook-test-argv.py [hooks directory]
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
READS_ARGV = re.compile(r"\bargv\b|\$[@*#1-9]|\$\{[@*#1-9]")
EXEMPT = re.compile(r"^\s*# argv-not-read: \S", re.MULTILINE)
ON_PATH = re.compile(r"""["']PATH["']|\bPATH=|\bwrite_fake_exe\(""")


def text_of(node: ast.AST) -> str:
    """The literal text of a string expression; a computed part becomes a space."""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else " "
    if isinstance(node, ast.JoinedStr):
        return "".join(text_of(part) for part in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return text_of(node.left) + text_of(node.right)
    return " "


def scripts_in(tree: ast.AST) -> list[tuple[int, str]]:
    """(line, text) of each script the test writes, longest expression first."""
    found, inside = [], set()
    for node in ast.walk(tree):  # breadth first, so a whole `a + b` precedes `a`
        if id(node) in inside or not isinstance(node, (ast.Constant, ast.JoinedStr, ast.BinOp)):
            continue
        text = text_of(node)
        if text.startswith("#!") and "\n" in text:
            found.append((node.lineno, text))
            inside.update(id(child) for child in ast.walk(node))
    return found


def blind_scripts(source: str) -> list[int]:
    """Lines of the fakes in SOURCE, when it puts fakes on PATH and none reads its arguments."""
    if not ON_PATH.search(source) or EXEMPT.search(source):
        return []
    scripts = scripts_in(ast.parse(source))
    if any(READS_ARGV.search(text) for _line, text in scripts):
        return []
    return sorted(line for line, _text in scripts)


def main(argv: list[str]) -> int:
    hooks = Path(argv[1]) if len(argv) > 1 else ROOT / "hooks"
    tests = sorted(hooks.glob("test-*.py"))
    if not tests:
        print(f"error: no hook tests in {hooks}", file=sys.stderr)
        return 2
    blind = 0
    for path in tests:
        lines = blind_scripts(path.read_text(encoding="utf-8"))
        if lines:
            blind += 1
            print(f"{path.name}:{lines[0]}: no fake command in this test reads its arguments, "
                  "so it cannot show what the hook asked; make the fake exit 1 on a call it "
                  "does not expect, or add `# argv-not-read: <reason>`")
    print(f"Examined {len(tests)} hook tests; {blind} have only fakes that ignore "
          "their arguments.")
    return 1 if blind else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
