#!/usr/bin/env python3
"""List a `raise` a branch adds whose exception a caller in the same file already catches.

On ai-config#2086 an incidental `AttributeError` became an explicit
`raise RuntimeError(...)`, to make a failure louder.  A caller in the same file
wrapped the call in `except RuntimeError: return None`, so the change made the
failure silent (ai-config#2105).  The rule is in
`shared/coding/fact-check-code-logic.md`; this is its same-file half.

For each changed `.py` file, the script compares the file at the merge base with
the file in the working tree and lists a finding when all of these hold:

* a function raises an exception type it did not raise at the merge base;
* a caller in the same file held, at the merge base and now, a handler around
  its call to that function which catches the new type, by name, by a base
  class, or as a bare `except:`;
* that handler does not end by raising, by exiting, or in `main` by returning a
  nonzero status.

A function and a handler the branch writes together are not listed, since the
author had both in view.

Measured 2026-12-25 over the 109 commits of main that changed a line holding
`raise` in a `.py` file they edited: 4 findings in 3 commits, each a hook whose
handler deliberately lets the call through.

Not covered:

* a caller in another file, or a caller of the caller;
* a handler type the file imports, unless the raise names that same type;
* a raise inside a `try` of its own function that catches it, which never
  reaches the caller;
* two methods of the same name in one file, which count as one function.

Advisory: it exits 0 with findings, because catching a helper's exception is
often right and only a reader can tell.  It exits 1 when it cannot diff or when
a changed file does not parse, so a run that read nothing is not a clean one.

Usage:
    python3 scripts/check-caught-raises.py [BASE]    # BASE defaults to origin/main
"""

from __future__ import annotations

import ast
import builtins
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

EXITS = {"exit", "_exit", "die", "quit"}
FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef)
SCOPE = (*FUNCTION, ast.Lambda)
BARE = "BaseException"


class Catch(NamedTuple):
    """One handler around a call: who calls, what is called, and what it catches."""

    caller: str
    callee: str
    types: tuple[str, ...]


class Module:
    """The raises and the guarded calls of one source file."""

    def __init__(self, text: str):
        self.tree = ast.parse(text)
        self.parent = {
            child: node for node in ast.walk(self.tree) for child in ast.iter_child_nodes(node)
        }
        self.bases = {
            node.name: [dotted(base) for base in node.bases]
            for node in ast.walk(self.tree)
            if isinstance(node, ast.ClassDef)
        }
        functions = {node.name for node in ast.walk(self.tree) if isinstance(node, FUNCTION)}
        self.raises: dict[tuple[str, str], int] = {}
        self.catches: dict[Catch, tuple[int, ast.ExceptHandler]] = {}
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Raise):
                self._read_raise(node)
            elif isinstance(node, ast.Call):
                callee = dotted(node.func).rsplit(".", 1)[-1]
                if callee in functions:
                    self._read_call(node, callee)

    def _read_raise(self, node: ast.Raise) -> None:
        raised = node.exc.func if isinstance(node.exc, ast.Call) else node.exc
        name = dotted(raised)
        scope = self.scope(node)
        # `raise error` re-raises a variable, whose type the source does not say.
        if not name or not scope or not self.is_exception(name):
            return
        if not any(self.catching(name, handlers) for handlers in self.guards(node)):
            self.raises.setdefault((scope, name), node.lineno)

    def _read_call(self, node: ast.Call, callee: str) -> None:
        caller = self.scope(node) or "<module>"
        for handlers in self.guards(node):
            for handler in handlers:
                catch = Catch(caller, callee, caught_types(handler))
                self.catches.setdefault(catch, (node.lineno, handler))

    def is_exception(self, name: str) -> bool:
        """Whether a raised name is a class: a builtin, a local one, or CamelCase."""
        return name in self.bases or name.rsplit(".", 1)[-1][:1].isupper()

    def scope(self, node: ast.AST) -> str:
        """The name of the function a node runs in, or "" at module level."""
        while node in self.parent:
            node = self.parent[node]
            if isinstance(node, ast.Lambda):
                return ""
            if isinstance(node, FUNCTION):
                return node.name
        return ""

    def guards(self, node: ast.AST):
        """The handlers of each `try` whose body holds a node, innermost first."""
        while node in self.parent and not isinstance(node, SCOPE):
            child, node = node, self.parent[node]
            if isinstance(node, ast.Try) and child in node.body:
                yield node.handlers

    def ancestors(self, name: str) -> set[str]:
        """A type's own name and every base class the file or Python declares."""
        found, queue = set(), [name]
        while queue:
            current = queue.pop()
            if current in found:
                continue
            found.add(current)
            builtin = getattr(builtins, current, None)
            if current in self.bases:
                queue.extend(self.bases[current])
            elif isinstance(builtin, type):
                queue.extend(base.__name__ for base in builtin.__mro__)
        # An imported exception still derives from Exception in practice.
        if BARE not in found:
            found |= {"Exception", BARE}
        return found

    def catching(self, name: str, handlers: list[ast.ExceptHandler]) -> ast.ExceptHandler | None:
        """The handler of one `try` that a raised type reaches, if any."""
        types = self.ancestors(name)
        return next((h for h in handlers if types & set(caught_types(h))), None)


def dotted(node: ast.AST | None) -> str:
    """`a.b.c` for a name or an attribute chain, or "" for anything else."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        # The object may be a call or an index, as in `get().run`.
        return f"{dotted(node.value)}.{node.attr}".lstrip(".")
    return ""


def caught_types(handler: ast.ExceptHandler) -> tuple[str, ...]:
    if handler.type is None:
        return (BARE,)
    nodes = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
    return tuple(dotted(node) for node in nodes)


def is_loud(handler: ast.ExceptHandler, caller: str) -> bool:
    """Whether a handler ends by raising or by leaving the program."""
    last = handler.body[-1]
    if isinstance(last, ast.Raise):
        return True
    if caller == "main" and isinstance(last, ast.Return) and isinstance(last.value, ast.Constant):
        return bool(last.value.value)  # an exit status by convention
    call = last.value if isinstance(last, (ast.Expr, ast.Return)) else None
    return isinstance(call, ast.Call) and dotted(call.func).rsplit(".", 1)[-1] in EXITS


def first_line(node: ast.AST) -> str:
    return ast.unparse(node).split("\n")[0]


def findings(before: str, after: str) -> list[str]:
    """One message for each new raise that an older handler in the file swallows."""
    old, new = Module(before), Module(after)
    out = []
    for (function, name), line in new.raises.items():
        if (function, name) in old.raises:
            continue
        for call in ast.walk(new.tree):
            if not isinstance(call, ast.Call) or dotted(call.func).rsplit(".", 1)[-1] != function:
                continue
            # The innermost `try` that catches the type is the one that decides.
            handler = next(filter(None, (new.catching(name, g) for g in new.guards(call))), None)
            caller = new.scope(call) or "<module>"
            if handler is None or is_loud(handler, caller):
                continue
            if Catch(caller, function, caught_types(handler)) not in old.catches:
                continue
            out.append(
                f"{line}: `{function}` now raises {name}, but `{caller}` calls it on line "
                f"{call.lineno} and its handler on line {handler.lineno} catches that and "
                f"ends with `{first_line(handler.body[-1])}`"
            )
    return out


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], capture_output=True, text=True, check=True, encoding="utf-8"
    ).stdout


def main(argv: list[str]) -> int:
    base = argv[1] if len(argv) > 1 else "origin/main"
    try:
        fork = git("merge-base", base, "HEAD").strip()
        root = Path(git("rev-parse", "--show-toplevel").strip())
        # A new file (A) has no older handler, and a deleted one has no raise.
        names = git("diff", "--name-status", "-z", "-M", "--diff-filter=MR", fork, "--", "*.py")
    except subprocess.CalledProcessError as error:
        print(f"check-caught-raises: cannot diff against {base}: {error.stderr.strip()}")
        return 1
    fields = names.split("\0")
    pairs = []
    while len(fields) > 1:
        # A rename row is status, old path, new path; any other is status, path.
        width = 3 if fields[0].startswith("R") else 2
        pairs.append((fields[1], fields[width - 1]))
        fields = fields[width:]
    count = unread = 0
    for old_path, path in pairs:
        try:
            listed = findings(git("show", f"{fork}:{old_path}"), (root / path).read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError) as error:
            print(f"{path}: cannot parse: {error}")
            unread += 1
            continue
        count += len(listed)
        for message in listed:
            print(f"{path}:{message}")
    print(f"examined {len(pairs) - unread} changed .py file(s) against {base}: {count} finding(s)")
    if count:
        print("Read each handler: raise a type it does not catch if the failure must stay loud.")
    return 1 if unread else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
