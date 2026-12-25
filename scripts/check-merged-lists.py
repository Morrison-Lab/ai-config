#!/usr/bin/env python3
"""Report a Do/Don't pair that Markdown merges into the list above it.

Two lists with the same marker and only a blank line between them are one list
in CommonMark (https://spec.commonmark.org/0.31.2/#lists), so a list of cases
followed by a Do/Don't pair renders as a single list, and the pair reads as two
more cases.  On ai-config#4281 a review caught six items that were meant as four
and two (ai-config#4282).  The Markdown is valid, so markdownlint says nothing.

It reports a `Do` or `Don't` item when, across a blank line, the item before it
in the same list is not a `Do` or `Don't` item itself.  The fix is a sentence
between the two lists, such as the rule that the pair illustrates.

A list whose items all have blank lines between them is left alone: there the
blank line is the list's own spacing, not a sign that a new list was meant.

Fenced code is skipped.  Advisory: it always exits 0 and says how many files it
read, so a run that read nothing does not look like a clean one.
It prints plain lines, not CI annotations, since the corpus already held 53
such pairs on 2026-12-25 and none of them is the current branch's doing.

Usage:
    python3 scripts/check-merged-lists.py              # the whole corpus
    python3 scripts/check-merged-lists.py FILE...      # these files only
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "lib"))
from fences import find_fence_spans  # noqa: E402

ITEM = re.compile(r"^(?P<indent> *)(?P<marker>[-*+])\s+(?P<text>\S.*)$")
PAIR = re.compile(r"\*\*(?:Do|Don['\u2019]t)\b")


def indent_of(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def item_before(lines: list[str], at: int) -> tuple[int, bool] | None:
    """The previous item of the list that the item on line AT belongs to.

    Returns its line number and whether a blank line separates the two, or
    None when AT opens a list.
    """
    here = ITEM.match(lines[at])
    indent = len(here["indent"])
    blank = False
    for i in range(at - 1, -1, -1):
        line = lines[i]
        if not line.strip():
            blank = True
            continue
        if indent_of(line) > indent:
            continue  # a nested item, or the wrapped text of the item we seek
        item = ITEM.match(line)
        if item and len(item["indent"]) == indent and item["marker"] == here["marker"]:
            return i, blank
        return None
    return None


def merged_pairs(text: str) -> list[int]:
    """The 1-based line of each Do/Don't item that joins the list above it."""
    lines = text.split("\n")
    for i in find_fence_spans(text)[0]:
        # Keep the indentation: a fence inside an item does not end it.
        lines[i] = " " * indent_of(lines[i]) + "x"
    found = []
    for i, line in enumerate(lines):
        item = ITEM.match(line)
        if not item or not PAIR.match(item["text"]):
            continue
        above = item_before(lines, i)
        if above is None or not above[1] or PAIR.match(ITEM.match(lines[above[0]])["text"]):
            continue
        earlier = item_before(lines, above[0])
        if earlier is None or not earlier[1]:
            found.append(i + 1)
    return found


def corpus() -> list[Path]:
    """Every tracked Markdown file."""
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "*.md"],
                         capture_output=True, encoding="utf-8", check=True)
    return [ROOT / name for name in out.stdout.split("\0") if name]


def main(argv: list[str]) -> int:
    paths = [Path(a) for a in argv] or corpus()
    total = 0
    for path in paths:
        name = path.resolve()
        name = name.relative_to(ROOT) if name.is_relative_to(ROOT) else path
        for line in merged_pairs(path.read_text(encoding="utf-8")):
            total += 1
            print(f"{name}:{line}: this Do/Don't pair renders as part of the list above it; "
                  "put a sentence between the two lists")
    print(f"check-merged-lists: read {len(paths)} file(s); {total} finding(s) (advisory)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
