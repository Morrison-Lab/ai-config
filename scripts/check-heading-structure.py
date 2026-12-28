#!/usr/bin/env python3
"""Fail on a Markdown heading that an edit broke.

An edit once cut `deterministic-tools.md` at a string that also occurred in its
prose. It left a heading with a stray backtick and four indented lines under
it, and every check passed (ai-config#1972). This fails on both signs:

- a heading whose backticks do not pair up;
- an indented line directly under a heading, which is almost always the tail of
  a cut list item or paragraph. An indented code block there fails too: put a
  blank line before it, or use a fence.

Fenced code and HTML comments are not read. Prints how many headings it read,
and exits 2 when it read none, since that means that the listing is broken.

Usage: scripts/check-heading-structure.py [pathspec ...]   (default: *.md)
"""
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from fences import strip_fences  # noqa: E402

HEADING = re.compile(r" {0,3}#{1,6}(?:[ \t]|$)")
RUN = re.compile(r"(?<!\\)`+")
COMMENT = re.compile(r"<!--.*?-->", re.S)


def unpaired_backticks(heading: str) -> bool:
    """True when a run of backticks has no later run of the same length."""
    runs = [len(run) for run in RUN.findall(heading)]
    while runs:
        first = runs.pop(0)
        if first not in runs:
            return True
        del runs[:runs.index(first) + 1]
    return False


def problems(text: str) -> tuple[int, list[tuple[int, str]]]:
    """How many headings the text has, and each broken one with its line."""
    blank = COMMENT.sub(lambda hit: "\n" * hit.group().count("\n"), strip_fences(text, swallow_unclosed=True))
    lines = blank.split("\n")
    headings, found = 0, []
    for number, line in enumerate(lines, 1):
        if not HEADING.match(line):
            continue
        headings += 1
        if unpaired_backticks(line):
            found.append((number, "its backticks do not pair up"))
        after = lines[number] if number < len(lines) else ""
        if re.match(r"(?: {2,}|\t)\S", after):
            found.append((number, "an indented line stands directly under it"))
    return headings, found


def main(argv) -> int:
    listed = subprocess.run(["git", "ls-files", "-z", "--", *(argv or ["*.md"])],
                            capture_output=True, encoding="utf-8", check=True)
    total = failures = 0
    for path in filter(None, listed.stdout.split("\0")):
        if not Path(path).is_file():
            continue
        headings, found = problems(Path(path).read_text(encoding="utf-8", errors="replace"))
        total += headings
        for line, why in found:
            failures += 1
            print(f"::error file={path},line={line}::Broken heading: {why}. An edit may "
                  "have cut the text here; compare with the last version (ai-config#1972).")
    print(f"Read {total} heading(s); {failures} problem(s).")
    if not total:
        return 2
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
