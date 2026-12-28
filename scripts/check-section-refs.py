#!/usr/bin/env python3
"""Report quoted section titles that once matched a heading and no longer do.

`check-links.py` proves a link's file (and, when given, its `#fragment`)
exists. It never reads the quoted title in the prose beside the link, so
`[AGENTS.md](AGENTS.md)'s "Old title" rule` passes after "Old title" is
renamed (ai-config#1766).

For each relative Markdown link, this script takes the double-quoted phrases
inside the link text and in the CHAIN characters after the link, with line
breaks read as spaces so a phrase that wraps is still seen. A phrase that
matches no heading or bold lead of the target file today is looked up in the
target's earlier revisions, and is reported only if it matched one there: a
paraphrase never matched, a stale citation once did. A first version that
skipped the history test flagged 31 references of which 2 were stale.

In a shallow clone the history is cut short, so the script prints how many
phrases it could not judge instead of reporting them as fine.

With `--directions` it checks something else, and reads no history: a quoted
title followed by "above" or "below" in the same file, such as
`the "Filing" section above` (ai-config#5736). It reports the pointer when
that title is only on the other side, or when "above" names the section the
pointer is in. A phrase that matches no title of the file is left alone,
since it is as often a plain quotation.

Usage: check-section-refs.py [--max-revisions N | --directions] [FILE.md ...]
Exit 0 with nothing to report, 1 with a finding, 2 on a usage error.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCAN_GLOBS = [
    "skills/**/*.md",
    "commands/**/*.md",
    "docs/**/*.md",
    "memories/**/*.md",
    "references/**/*.md",
    "shared/**/*.md",
    ".claude/agents/*.md",
    "*.md",
]
CHAIN = 90  # characters after a link searched for a quoted title
LINK = re.compile(r"(?<!!)\[(?P<text>[^\]]*)\]\((?P<target>[^)\s]+)\)")
QUOTE = re.compile(r'["\u201c](?P<q>[^"\u201c\u201d]{3,80})["\u201d]')
HEADING = re.compile(r"^#{1,6}[ \t]+(?P<t>.+?)[ \t#]*$")
BOLD_LEAD = re.compile(r"^\s*(?:[-*+][ \t]+)?\*\*(?P<t>[^*]+?)\*\*")
FENCE = re.compile(r"^[ \t]{0,3}(```|~~~)")
BOLD_LEVEL = 7  # below every heading level: a bold lead ends no section
POINTER = re.compile(
    QUOTE.pattern
    + r"(?:\s+(?:section|bullet|rule|paragraph|heading|entry|note|step|case))?"
    r",?\s+(?:just\s+)?(?P<way>above|below)\b")


def norm(text: str) -> str:
    """Lowercase `text`, drop emphasis and code marks, and join its words."""
    text = re.sub(r"[`*_]", "", text).lower()
    return " ".join(text.strip(" .:;,\u2014-").split())


def prose_only(markdown: str) -> str:
    """`markdown` with each line of a code fence replaced by a bare fence mark.

    Line numbers hold, and no pointer can match from one side of a fence to the
    other, as it could across blank lines.
    """
    kept: list[str] = []
    fence = None
    for line in markdown.splitlines():
        m = FENCE.match(line)
        kept.append("```" if m or fence else line)
        if m:
            fence = None if fence == m.group(1) else (fence or m.group(1))
    return "\n".join(kept)


def title_lines(markdown: str) -> list[tuple[int, int, str]]:
    """(line number, level, normalized title) of each heading and bold lead."""
    found: list[tuple[int, int, str]] = []
    for number, line in enumerate(prose_only(markdown).splitlines(), 1):
        m = HEADING.match(line)
        if m:
            level = len(line) - len(line.lstrip("#"))
            found.append((number, level, norm(m.group("t"))))
            continue
        m = BOLD_LEAD.match(line)
        if m:
            found.append((number, BOLD_LEVEL, norm(m.group("t"))))
    return found


def titles(markdown: str) -> set[str]:
    """Normalized headings and bold leads of `markdown`, outside code fences."""
    return {title for _, _, title in title_lines(markdown)}


def section_end(at: tuple[int, int, str], known: list[tuple[int, int, str]]) -> float:
    """The line of the next heading that closes the section `at` opens."""
    return next((n for n, level, _ in known if n > at[0] and level <= at[1]),
                float("inf"))


def wrong_directions(markdown: str):
    """Yield (line number, quote, problem) for each pointer that misses."""
    known = title_lines(markdown)
    prose = prose_only(markdown)
    for m in POINTER.finditer(prose):
        line = prose.count("\n", 0, m.start()) + 1
        quote, way = m.group("q"), m.group("way")
        # A bold sentence that holds the pointer is not what it points at.
        hits = [t for t in known if t[0] != line and matches(quote, {t[2]})]
        there = [t for t in hits if (t[0] < line) == (way == "above")]
        if hits and not there:
            yield line, quote, f"says {way}, but the title is at line {hits[0][0]}"
        elif way == "above" and there and all(
                t[1] < BOLD_LEVEL and section_end(t, known) > line for t in there):
            yield line, quote, "says above, but the pointer is inside that section"


def matches(quote: str, known: set[str]) -> bool:
    """True when `quote` equals a title or sits inside one."""
    q = norm(quote)
    return bool(q) and any(q == t or q in t for t in known)


def git(*args: str) -> str:
    out = subprocess.run(
        ["git", "-C", str(ROOT), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    return out.stdout if out.returncode == 0 else ""


@lru_cache(maxsize=None)
def past_titles(rel: str, limit: int) -> tuple[set[str], int]:
    """Titles of `rel` over its last `limit` revisions, and the revisions read."""
    revs = git("log", f"--max-count={limit}", "--format=%H", "--", rel).split()
    found: set[str] = set()
    for rev in revs:
        found |= titles(git("show", f"{rev}:{rel}"))
    return found, len(revs)


def quotes_near_links(markdown: str):
    """Yield (line number, target, quote) for each quoted title by a link."""
    flat = markdown.replace("\r", "")
    for m in LINK.finditer(flat):
        target = m.group("target").split("#")[0]
        if not target.endswith(".md") or "://" in target:
            continue
        window = m.group("text") + " " + flat[m.end(): m.end() + CHAIN]
        window = " ".join(window.split())
        for q in QUOTE.finditer(window):
            yield flat.count("\n", 0, m.start()) + 1, target, q.group("q")


def check(path: Path, limit: int) -> tuple[list[str], int]:
    """Stale-quote messages for `path`, and the count of quotes not judgeable."""
    stale: list[str] = []
    unjudged = 0
    text = path.read_text(encoding="utf-8")
    for line, target, quote in quotes_near_links(text):
        dest = (path.parent / target).resolve()
        if not dest.is_file() or ROOT not in dest.parents:
            continue
        if matches(quote, titles(dest.read_text(encoding="utf-8"))):
            continue
        rel = dest.relative_to(ROOT).as_posix()
        old, revs = past_titles(rel, limit)
        if matches(quote, old):
            where = path.relative_to(ROOT).as_posix() if ROOT in path.parents else path
            stale.append(f'{where}:{line}: "{quote}" no longer names a section of {rel}')
        elif revs < 2:
            unjudged += 1
    return stale, unjudged


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("files", nargs="*", type=Path)
    ap.add_argument("--max-revisions", type=int, default=200)
    ap.add_argument("--directions", action="store_true",
                    help='check quoted titles said to be "above" or "below"')
    args = ap.parse_args(argv)
    files = [f.resolve() for f in args.files] or sorted(
        {p for g in SCAN_GLOBS for p in ROOT.glob(g) if p.is_file()}
    )
    if args.directions:
        wrong = [f'{f.relative_to(ROOT).as_posix() if ROOT in f.parents else f}:{n}: '
                 f'"{quote}" {problem}'
                 for f in files
                 for n, quote, problem in wrong_directions(f.read_text(encoding="utf-8"))]
        for msg in wrong:
            print(f"::error::{msg}")
        print(f"checked {len(files)} file(s): {len(wrong)} pointer(s) in the wrong direction")
        return 1 if wrong else 0
    stale: list[str] = []
    unjudged = 0
    for f in files:
        s, u = check(f, args.max_revisions)
        stale += s
        unjudged += u
    for msg in stale:
        print(f"::error::{msg}")
    if unjudged:
        print(f"note: {unjudged} quoted phrase(s) match no heading and the target has "
              "under 2 revisions here (shallow clone?), so they could not be judged")
    print(f"checked {len(files)} file(s): {len(stale)} stale quoted section title(s)")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
