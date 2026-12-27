#!/usr/bin/env python3
"""List spacing slips, unanchored intervals and forward pointers in added Markdown.

ai-config#3395 took four paid review rounds for two notes. Five of the eight
findings were a missing blank line or an elapsed time nobody could re-derive
(ai-config#3396). The repository turns markdownlint's blank-line rules off,
because older files break them, so a green lint run says nothing about either.

For each `.md` line the branch adds, this lists:

* a heading with no blank line before it;
* a list that starts right after a line of text, which Pandoc keeps in the
  paragraph;
* unindented text right after a list item, which renders inside that item;
* an elapsed time between two events, such as "1h37m later" or "an hour
  earlier", with fewer than two clock times nearby. Say when each event
  happened, so that a reader can check it;
* a pointer to later text, such as "see the rule below" or "see step 5" before
  step 5 of the same list. `shared/writing/forward-references.md` says which
  pointers may stay, and a link never counts as one.

Two sibling checks cover the other slips that ai-config#3534 counted:
`check-bare-forge-refs.py` and gha's `check-new-line-breaks`.

Moved lines, fenced code, front matter and HTML comments are skipped.
Advisory: it exits 0 with findings, and 1 only when it cannot diff.

Usage:
    python3 scripts/check-added-prose.py [BASE]    # BASE defaults to origin/main
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "check-common"))
sys.path.insert(0, str(ROOT / "scripts" / "lib"))
import diffscope  # noqa: E402
from fences import find_fence_spans  # noqa: E402

COMMENT = re.compile(r"<!--.*?-->", re.S)
CODE_SPAN = re.compile(r"`[^`\n]+`")
QUOTE = re.compile(r"^(?: {0,3}> ?)+")
HEADING = re.compile(r"^ {0,3}#{1,6} ")
ITEM = re.compile(r"^(?P<indent> *)(?:[-*+]|\d{1,3}[.)]) +\S")
# Lines that start a block of their own, so they end a list or a paragraph.
BLOCK = re.compile(r"^ {0,3}(?:#{1,6} |```|~~~|:::|\||<|\$\$|\[[^\]]+\]: )")
CLOCK = re.compile(r"\b\d{1,2}:\d{2}\b")
AMOUNT = r"(?:\d+|(?:twenty|thirty|forty|fifty)(?:-\w+)?|an?|one|two|three|four|five|six|seven|eight|nine|ten|half an|a few|several)"
INTERVAL = re.compile(
    rf"\b(?:\d+ ?h ?\d+ ?m(?:in)?|\d+ ?m ?\d+ ?s|{AMOUNT} (?:second|minute|hour)s?)"
    r" (?:earlier|later|before|after|apart)\b",
    re.I,
)

# A quoted pointer is an example of one.
QUOTED = re.compile(r'"[^"\n]*"')
LINK = re.compile(r"!?\[[^\]\n]*\]\([^)\n]*\)")
# "below" as a pointer: a verb or a noun phrase that sends the reader there.
# A limit after it ("below zero", "below the cap") makes a comparison instead.
POINTER = re.compile(
    r"\b(?:see|(?:as|is|are) (?:described|discussed|shown|explained|listed|noted|given|covered)|"
    r"the (?:[\w-]+ ){1,3})[^.;:,]{0,30}?\bbelow(?=\s*$|\s*[.,;:)!?]|\s+(?:and|or|for|in|on|before|which)\b)"
    r"|\b(?:later|further down) in this (?:section|file|page|document|skill)\b",
    re.I,
)
STEP = re.compile(r"\b(?:see|per|as in|described in|from|end of) (?:the )?(?:step|item) (\d{1,2})\b", re.I)
NUMBERED = re.compile(r"^(?P<indent> *)(\d{1,3})[.)] +\S")


def starts_block(line: str) -> bool:
    """A heading, fence, div, table, HTML, display math, link target or rule."""
    marks = line.replace(" ", "")
    is_rule = len(marks) >= 3 and marks[0] in "-*_" and len(set(marks)) == 1
    return is_rule or bool(BLOCK.match(line))


def blank_out(match: re.Match) -> str:
    return re.sub(r"[^\n]", " ", match.group(0))


def prose_lines(text: str) -> list[str | None]:
    """Each line without its quote marks, or None for front matter and code."""
    text = COMMENT.sub(blank_out, text)
    lines: list[str | None] = [QUOTE.sub("", line) for line in text.split("\n")]
    for i in find_fence_spans(text)[0]:
        lines[i] = None
    if lines and lines[0] == "---" and "---" in lines[1:]:
        for i in range(lines.index("---", 1) + 1):
            lines[i] = None
    return lines


def in_list(lines: list[str | None], at: int) -> bool:
    """Whether line AT is a list item or the indented text of one."""
    for i in range(at, -1, -1):
        line = lines[i]
        if line is None:
            return False
        if ITEM.match(line):
            return True
        if line.strip() and not line.startswith(" "):
            return False
    return False


def is_ahead(lines: list[str | None], at: int, step: int) -> bool:
    """Whether numbered item STEP of the list around line AT starts after it."""
    for line in lines[at + 1:]:
        if line is None:
            continue
        if HEADING.match(line):
            return False
        item = NUMBERED.match(line)
        if item and int(item.group(2)) == step:
            return True
        if item and int(item.group(2)) == 1 and not item.group("indent"):
            return False
    return False


def forward_pointer(lines: list[str | None], at: int) -> str | None:
    """The words of line AT that send a reader to later text, if any."""
    line = lines[at]
    for skipped in (CODE_SPAN, LINK, QUOTED):
        line = skipped.sub(blank_out, line)
    pointer = POINTER.search(line)
    if pointer:
        return pointer.group(0)
    for step in STEP.finditer(line):
        if is_ahead(lines, at, int(step.group(1))):
            return step.group(0)
    return None


def scan(text: str, wanted: set[int]) -> list[tuple[int, str]]:
    """Each (1-based line, message) for the wanted lines of one file."""
    lines = prose_lines(text)
    found = []
    for number in sorted(wanted):
        line = lines[number - 1] if number <= len(lines) else None
        if line is None or not line.strip():
            continue
        above = lines[number - 2] if number > 1 else ""
        touches = bool(above and above.strip())
        if HEADING.match(line):
            if touches:
                found.append((number, "a heading needs a blank line before it"))
            continue
        item = ITEM.match(line) and not starts_block(line)
        if touches and item and not in_list(lines, number - 2) and not starts_block(above):
            found.append((number, "a list that follows text needs a blank line before it"))
        elif (touches and not item and not line.startswith(" ") and not starts_block(line)
              and in_list(lines, number - 2)):
            found.append((number, "this text joins the list item above it; indent it or add a blank line"))
        interval = INTERVAL.search(CODE_SPAN.sub(blank_out, line))
        near = " ".join(filter(None, lines[max(0, number - 4):number + 1]))
        if interval and len(CLOCK.findall(near)) < 2:
            found.append((number, f'"{interval.group(0)}" states an elapsed time; give the time of each event'))
        pointer = forward_pointer(lines, number - 1)
        if pointer:
            found.append((number, f'"{pointer}" points to later text; move that text up, or link it'))
    return found


def main(argv: list[str]) -> int:
    base = argv[1] if len(argv) > 1 else "origin/main"
    root = diffscope.run_git(["rev-parse", "--show-toplevel"])
    fork = diffscope.run_git(["merge-base", base, "HEAD"])
    diff = fork and diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff", "-M", fork.strip(), "--", "*.md"])
    if root is None or diff is None:
        print(f"check-added-prose: cannot diff against {base}")
        return 1
    added, deleted = diffscope.parse_diff(diff)
    count = total = 0
    for path, lines in sorted(added.items()):
        new = {number for number, text in lines.items() if text not in deleted}
        total += len(new)
        for number, message in scan((Path(root.strip()) / path).read_text(encoding="utf-8"), new):
            print(f"{path}:{number}: {message}")
            count += 1
    print(f"examined {total} new line(s) in {len(added)} .md file(s) against {base}: {count} finding(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
