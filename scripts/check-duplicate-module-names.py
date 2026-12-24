#!/usr/bin/env python3
"""Fail when a hook or script binds one module-level name twice (ai-config#6312).

The second binding silently replaces the first for every function in the file,
wherever each sits. A `_QUARTO_CONFIG` added to hooks/no-unauthorized-merge.py
was replaced by an older one 1300 lines further down, so the new check accepted
what it should refuse, and no linter says so for a constant (ai-config#6309).

A second binding that reads the first, such as `NAMES = sorted(NAMES)`, is
deliberate and passes. So does a binding inside `try`, `if` or `with`, which is
how a fallback is written. Test files are not checked, and
neither is `_`, nor a name bound by an import, a `for`, a `with ... as` or a
walrus. An `@overload` set or a `del` before the second binding is still
reported. To fix a finding, rename one of the two. Exit 0 clean, 1 on a finding, 2 when there is nothing to check.
"""
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def bound_names(node):
    """The names one top-level statement binds."""
    if isinstance(node, ast.Assign):
        return [n.id for t in node.targets for n in ast.walk(t)
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)]
    if isinstance(node, ast.AnnAssign) and node.value and isinstance(node.target, ast.Name):
        return [node.target.id]
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return [node.name]
    return []


def reads(node, name):
    """True when an assignment's value uses `name`. A function that calls itself reads nothing."""
    value = getattr(node, "value", None)
    return value is not None and any(
        isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, ast.Load) for n in ast.walk(value))


def duplicates(source):
    """[(name, first line, second line)] for each name rebound without reading it."""
    first, found = {}, []
    for node in ast.parse(source).body:
        for name in bound_names(node):
            if name != "_" and name in first and not reads(node, name):
                found.append((name, first[name], node.lineno))
            first[name] = node.lineno
    return found


def files(root):
    for pattern in ("hooks/*.py", "scripts/**/*.py"):
        for path in sorted(root.glob(pattern)):
            if not path.name.startswith("test"):
                yield path


def main():
    checked = found = 0
    for path in files(ROOT):
        checked += 1
        for name, one, two in duplicates(path.read_text(encoding="utf-8")):
            found += 1
            print(f"::error file={path.relative_to(ROOT)},line={two}::`{name}` is already bound at line "
                  f"{one}, and this binding replaces it for the whole file. Rename one of them.")
    if not checked:
        print("check-duplicate-module-names: no files found", file=sys.stderr)
        return 2
    print(f"Examined {checked} file(s), {found} finding(s).")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
