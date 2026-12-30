#!/usr/bin/env python3
"""Whether the hooks in an ai-config tree can load (ai-config#6401).

    python3 scripts/lib/snapshot_check.py <tree>

Many hooks catch their own import error and then allow the call, so one broken
shared module can turn off every guard that uses it without a hook failing.
Before running threads switch to a new commit of `main`, this script compiles
every registered hook, imports the shared modules they and those modules name,
and looks up each name they import from them. It exits 1 and lists what is
missing. Which modules a hook loads by path is not checked.
"""
from __future__ import annotations

import ast
import importlib
import json
import sys
from pathlib import Path


def registered(tree: Path) -> list[Path]:
    """The Python hooks TREE lists, and the launcher when the tree has it."""
    # Not through hook_list: importing it here would hide the tree's own copy
    # from the import test below.
    files = [tree / "hooks" / "hooks.json", tree / "hooks" / "run-all.json"]
    specs = [json.loads(f.read_text(encoding="utf-8")) for f in files[:1 + files[1].is_file()]]
    names = {hook.get("script", "") for spec in specs for groups in spec.get("hooks", {}).values()
             for group in groups for hook in group["hooks"]}
    paths = [tree / "hooks" / name for name in sorted(names) if name.endswith(".py")]
    launcher = tree / "hooks" / "_live.py"
    return paths + [launcher] * launcher.is_file()


def lib_imports(source: Path, lib: Path) -> list[tuple[str, str | None]]:
    """Each (shared module, name) SOURCE imports; the name is None for `import module`."""
    found = []
    for node in ast.walk(ast.parse(source.read_bytes(), str(source))):
        if isinstance(node, ast.ImportFrom) and node.level == 0:
            found += [(node.module, alias.name) for alias in node.names]
        elif isinstance(node, ast.Import):
            found += [(alias.name, None) for alias in node.names]
    return [(module, name) for module, name in found if (lib / f"{module}.py").is_file()]


def problems(tree: Path) -> list[str]:
    lib = tree / "scripts" / "lib"
    sys.path.insert(0, str(lib))
    waiting, seen, found = registered(tree), set(), []
    while waiting:
        source = waiting.pop()
        if source in seen:
            continue
        seen.add(source)
        try:
            wanted = lib_imports(source, lib)
        except (OSError, SyntaxError, ValueError) as exc:
            found.append(f"{source.name}: {type(exc).__name__}: {exc}")
            continue
        for module, name in wanted:
            waiting.append(lib / f"{module}.py")
            try:
                loaded = importlib.import_module(module)
            except (Exception, SystemExit) as exc:
                found.append(f"{source.name}: import {module}: {type(exc).__name__}: {exc}")
                continue
            if name not in (None, "*") and not hasattr(loaded, name):
                found.append(f"{source.name}: {module} has no {name}")
    return found


if __name__ == "__main__":
    PROBLEMS = problems(Path(sys.argv[1]).resolve())
    print("\n".join(PROBLEMS))
    sys.exit(1 if PROBLEMS else 0)
