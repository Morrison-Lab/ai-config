#!/usr/bin/env python3
"""Find two mechanical definition-div defects in Quarto notes.

Both checks were hand-run one-liners in
shared/writing/informal-definitions.md; ai-config#894 promoted them to a
tested script so they are executed rather than only read.

``operators``  (shape 4) reports each ``#def-`` div whose own lines carry
               more than one defining operator.  Lines inside a nested div
               (a callout, a Source note) are skipped, a nested definition
               div is counted on its own, and fenced code blocks are skipped
               by CommonMark's rules (scripts/lib/fences.py), so ``:=`` in a
               code chunk is not a hit.  An unclosed fence is reported on
               stderr, and the lines after it are checked as prose.

``repeated-displays``  (shape 5, the mechanical case) lists display-math
               bodies that occur more than once in a rendered HTML page,
               ignoring the ``\\tag{N}`` Quarto adds to labelled displays.
               Run it on ``_site/<page>.html``, not the source, because a
               page assembled from include files repeats across files.

A hit is a candidate for a human to read, not a finding.  Exit status: 0
when nothing is reported, 1 when something is, 2 on a usage or read error.
Each run prints how much it examined, so an empty report can be told apart
from a run that read nothing.
"""
from __future__ import annotations

import argparse
import collections
import html
import re
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from fences import find_fence_spans  # noqa: E402

DEFAULT_OPS = r"\\eqdef|\\triangleq|:=|\\coloneqq"
DIV_CLOSE_RE = re.compile(r"^:::+ *$")
DIV_OPEN_RE = re.compile(r"^:::+")
DEF_ID_RE = re.compile(r"#(def-[A-Za-z0-9_-]+)")
DISPLAY_RE = re.compile(r"<span class=.math display.>(.*?)</span>", re.S)
TAG_RE = re.compile(r"\\tag\{[^}]*\}")
WHITESPACE_RE = re.compile(r"\s+")


@dataclass
class _Div:
    def_id: str
    line: int
    count: int = 0


def count_operators(
    text: str, ops: re.Pattern[str]
) -> tuple[list[tuple[int, str, int]], int, int | None]:
    """Return (hits, divs, unclosed) for one file's text.

    ``hits`` holds (line, def_id, count) for each definition div with more
    than one operator; ``divs`` is how many definition divs were examined;
    ``unclosed`` is the 1-based line of an unclosed code fence, or None.
    """
    fenced, _, orphans = find_fence_spans(text, swallow_unclosed=False)
    unclosed = min(orphans) + 1 if orphans else None
    stack: list[_Div] = []
    hits: list[tuple[int, str, int]] = []
    divs = 0
    for index, raw in enumerate(text.split("\n")):
        number = index + 1
        line = raw.rstrip("\r")
        if index in fenced or index in orphans:
            continue
        if DIV_CLOSE_RE.match(line):
            if stack:
                div = stack.pop()
                if div.def_id and div.count > 1:
                    hits.append((div.line, div.def_id, div.count))
            continue
        if DIV_OPEN_RE.match(line):
            found = DEF_ID_RE.search(line)
            def_id = found.group(1) if found else ""
            divs += bool(def_id)
            stack.append(_Div(def_id, number))
            continue
        if stack and stack[-1].def_id:
            stack[-1].count += len(ops.findall(line))
    hits.sort()
    return hits, divs, unclosed


def repeated_displays(page: str) -> tuple[list[tuple[int, str]], int]:
    """Return (repeats, displays) for one rendered HTML page."""
    seen: collections.Counter[str] = collections.Counter()
    for match in DISPLAY_RE.finditer(page):
        body = TAG_RE.sub("", html.unescape(match.group(1)))
        seen[WHITESPACE_RE.sub("", body)] += 1
    repeats = [(count, body) for body, count in seen.items() if count > 1]
    return repeats, sum(seen.values())


def _read(path: Path) -> str:
    # utf-8-sig drops a byte-order mark, which would hide a div opener on line 1.
    return path.read_text(encoding="utf-8-sig")


def run_operators(paths: list[Path], ops: str) -> int:
    pattern = re.compile(ops)
    total_divs = 0
    reported = 0
    for path in paths:
        hits, divs, unclosed = count_operators(_read(path), pattern)
        total_divs += divs
        if unclosed is not None:
            print(f"warning: {path}:{unclosed}: unclosed code fence; the lines after it were checked as prose", file=sys.stderr)
        for line, def_id, count in hits:
            print(f"{path}:{line}: {def_id}: {count} definitions")
            reported += 1
    print(f"examined {total_divs} definition div(s) in {len(paths)} file(s); {reported} reported", file=sys.stderr)
    return 1 if reported else 0


def run_repeated(paths: list[Path]) -> int:
    total = 0
    reported = 0
    for path in paths:
        repeats, displays = repeated_displays(_read(path))
        total += displays
        for count, body in repeats:
            print(f"{path}: {count}x {body[:70]}")
            reported += 1
    print(f"examined {total} display(s) in {len(paths)} file(s); {reported} reported", file=sys.stderr)
    return 1 if reported else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    ops = sub.add_parser("operators", help="definition divs with more than one defining operator")
    ops.add_argument("--ops", default=DEFAULT_OPS, help=f"regular expression for a defining operator (default: {DEFAULT_OPS})")
    ops.add_argument("paths", nargs="+", type=Path)
    rep = sub.add_parser("repeated-displays", help="display math repeated within a rendered HTML page")
    rep.add_argument("paths", nargs="+", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "operators":
            return run_operators(args.paths, args.ops)
        return run_repeated(args.paths)
    except (OSError, UnicodeDecodeError, re.error) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
