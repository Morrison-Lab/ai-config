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

Fenced code is skipped.  It says how many files it read, so a run that read
nothing does not look like a clean one.

With --base-ref it reads the Markdown files that the branch changed and exits 1
on a merged pair that none of them held, word for word, at the merge base
(ai-config#7932).  So a new or edited pair fails, and so does an old pair that a
list now runs into, while a merged pair that only moved passes.  It cannot tell
two identical pairs apart: of a pair and its new copy, it names the later one.
Without --base-ref it is advisory and exits 0, since the corpus already held 53
such pairs on 2026-12-25.  It exits 2 when git cannot read the base.

Usage:
    python3 scripts/check-merged-lists.py                         # the whole corpus
    python3 scripts/check-merged-lists.py FILE...                 # these files only
    python3 scripts/check-merged-lists.py --base-ref origin/main  # what the branch adds
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections import Counter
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


def pair_text(lines: list[str], at: int) -> str:
    """The Do/Don't items that start at the 1-based line AT, up to the end of the last."""
    indent = indent_of(lines[at - 1])
    last = at
    for number, line in enumerate(lines[at:], at + 1):
        if not line.strip():
            continue
        item = ITEM.match(line)
        wrapped = number == last + 1 and not item and not line.startswith("#")
        if indent_of(line) <= indent and not wrapped and not (item and PAIR.match(item["text"])):
            break
        last = number
    return "\n".join(line.strip() for line in lines[at - 1:last])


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


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                          encoding="utf-8", errors="replace", check=True).stdout


def corpus() -> list[Path]:
    """Every tracked Markdown file."""
    return [ROOT / name for name in git(ROOT, "ls-files", "-z", "*.md").split("\0") if name]


def report(name: object, line: int) -> None:
    print(f"{name}:{line}: this Do/Don't pair renders as part of the list above it; "
          "put a sentence between the two lists")


def new_pairs(root: Path, base_ref: str) -> tuple[int, list[tuple[str, int]]]:
    """How many changed files HEAD holds, and the merged pairs that the merge base lacks."""
    base = git(root, "merge-base", base_ref, "HEAD").strip()

    def changed(skip: str) -> list[str]:
        # Without rename detection, so a moved file counts on both sides.
        out = git(root, "diff", "--no-renames", "--name-only", "-z",
                  f"--diff-filter={skip}", base, "HEAD", "--", "*.md")
        return [name for name in out.split("\0") if name]

    def pairs(ref: str, name: str) -> list[tuple[int, str]]:
        text = git(root, "show", f"{ref}:{name}")
        return [(at, pair_text(text.split("\n"), at)) for at in merged_pairs(text)]

    old = Counter(words for name in changed("a") for _, words in pairs(base, name))
    names = changed("d")
    found = []
    for name in names:
        for at, words in pairs("HEAD", name):
            if old[words]:
                old[words] -= 1
            else:
                found.append((name, at))
    return len(names), found


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument("--base-ref", help="fail on a pair that the branch adds since this ref")
    args = parser.parse_args(argv)
    if args.base_ref:
        if args.files:
            parser.error("give files or --base-ref, not both")
        try:
            read, found = new_pairs(ROOT, args.base_ref)
        except subprocess.CalledProcessError as err:
            print(f"check-merged-lists: cannot compare with {args.base_ref}: {err.stderr.strip()}",
                  file=sys.stderr)
            return 2
        for name, line in found:
            report(name, line)
        print(f"check-merged-lists: read {read} changed file(s); {len(found)} new finding(s)")
        return 1 if found else 0
    paths = args.files or corpus()
    total = 0
    for path in paths:
        name = path.resolve()
        name = name.relative_to(ROOT) if name.is_relative_to(ROOT) else path
        for line in merged_pairs(path.read_text(encoding="utf-8")):
            total += 1
            report(name, line)
    print(f"check-merged-lists: read {len(paths)} file(s); {total} finding(s) (advisory)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
