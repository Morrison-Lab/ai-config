#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Fail when a hook parses the lines of a transcript on its own (ai-config#5307).

`transcript_records` in scripts/lib/transcript.py gives each record once, with
standard GitHub tool names. A hook with a loop of its own counts an event twice
after a compaction (ai-config#4390) or misses a renamed server's calls
(ai-config#7004). The hooks that already had one are counted in
scripts/hook-transcript-reading-baseline.json, where a count may only fall.

- Do: loop over `transcript_records(path)`.
- Don't: raise a count in the baseline for a new loop, unless the file that it
  reads is no transcript (a hook's own log, for example), or the hook needs the
  line number or the raw text. Say so in the pull request.

It counts one form only: a `for` loop or a comprehension that hands its own
variable to `json.loads`, over what the same file gets from `open`,
`splitlines`, `readlines` or `standard_lines`. Every other form is left to the
reviewer, such as `while` with `readline`, `map`, lines that come in as a
parameter, a line that first goes to another variable or function, and a loop
in scripts/lib.

Run with --update-baseline after moving a hook to `transcript_records`.
Exit 0 when every count equals the baseline, 1 otherwise.
"""
import ast
import sys
from pathlib import Path

from lib.hook_baseline import run_baseline_check

ROOT = Path(__file__).resolve().parent.parent
BASELINE = "scripts/hook-transcript-reading-baseline.json"


LINES = {"open", "splitlines", "readlines", "standard_lines"}


def names_in(node):
    """The variable names in NODE."""
    return {child.id for child in ast.walk(node) if isinstance(child, ast.Name)}


def called(node):
    """The name of each function or method that NODE calls."""
    funcs = [child.func for child in ast.walk(node) if isinstance(child, ast.Call)]
    return {func.id if isinstance(func, ast.Name) else getattr(func, "attr", "") for func in funcs}


def line_sources(tree):
    """The names that TREE gives to an open file or to a list of lines."""
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.withitem) and node.optional_vars and called(node.context_expr) & LINES:
            names |= names_in(node.optional_vars)
        elif isinstance(node, ast.Assign) and called(node.value) & LINES:
            names |= set().union(*map(names_in, node.targets))
    return names


def parses(nodes, names):
    """Whether a `json.loads` call under NODES reads one of NAMES."""
    calls = [child for node in nodes for child in ast.walk(node) if isinstance(child, ast.Call)]
    return any("loads" in called(call) and call.args and names & names_in(call.args[0]) for call in calls)


def own_loops(source):
    """The lines of SOURCE where a loop over lines parses each one as JSON."""
    tree = ast.parse(source)
    sources = line_sources(tree)
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.For):
            loops, body = [node], node.body
        elif isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            loops, body = node.generators, [node]
        else:
            continue
        found |= {loop.target.lineno for loop in loops
                  if (names_in(loop.iter) & sources or called(loop.iter) & LINES)
                  and parses(body, names_in(loop.target))}
    return sorted(found)


def main(argv=None, root=ROOT):
    return run_baseline_check(argv, root, BASELINE, own_loops, "own transcript loop",
                              "loop over transcript_records from scripts/lib/transcript.py instead")


if __name__ == "__main__":
    sys.exit(main())
