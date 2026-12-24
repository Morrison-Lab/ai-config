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

Usage: check-section-refs.py [--max-revisions N] [FILE.md ...]
Exit 0 with nothing stale, 1 with a stale quote, 2 on a usage error.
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
    "*.md",
]
CHAIN = 90  # characters after a link searched for a quoted title
LINK = re.compile(r"(?<!!)\[(?P<text>[^\]]*)\]\((?P<target>[^)\s]+)\)")
QUOTE = re.compile(r'["\u201c](?P<q>[^"\u201c\u201d]{3,80})["\u201d]')
HEADING = re.compile(r"^#{1,6}[ \t]+(?P<t>.+?)[ \t#]*$")
BOLD_LEAD = re.compile(r"^\s*(?:[-*+][ \t]+)?\*\*(?P<t>[^*]+?)\*\*")
FENCE = re.compile(r"^[ \t]{0,3}(```|~~~)")


def norm(text: str) -> str:
    """Lowercase `text`, drop emphasis and code marks, and join its words."""
    text = re.sub(r"[`*_]", "", text).lower()
    return " ".join(text.strip(" .:;,\u2014-").split())


def titles(markdown: str) -> set[str]:
    """Normalized headings and bold leads of `markdown`, outside code fences."""
    found: set[str] = set()
    fence = None
    for line in markdown.splitlines():
        m = FENCE.match(line)
        if m:
            fence = None if fence == m.group(1) else (fence or m.group(1))
            continue
        if fence:
            continue
        m = HEADING.match(line) or BOLD_LEAD.match(line)
        if m:
            found.add(norm(m.group("t")))
    return found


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
    args = ap.parse_args(argv)
    files = [f.resolve() for f in args.files] or sorted(
        {p for g in SCAN_GLOBS for p in ROOT.glob(g) if p.is_file()}
    )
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
