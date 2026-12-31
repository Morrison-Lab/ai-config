#!/usr/bin/env python3
"""Find the text that a `#:~:text=` link points at, on the published page.

A browser's "copy link to highlight" writes the selected words into the link.
On a rendered page those words can be a chunk's printed output, which the
source does not hold, so a search of the source finds a neighbour instead
(ai-config#6104). This script searches the page.

For each `text=` part of the link it prints the matching text, some text around
it, and the last heading and element id before it, which lead to the place in
the source. Ids that Quarto makes up while rendering are skipped. Spaces and
letter case do not count, and as in a browser a match starts and ends at the
edge of a word.

A formula that the browser typesets is not in the page's HTML as it reads on
screen, so a link to one can report "not found". Text that a style sheet hides
is searched like any other. Open the page for those.

Usage:
    python3 scripts/find-text-fragment.py 'https://site/page.html#id:~:text=words'
    python3 scripts/find-text-fragment.py --page page.html 'https://...:~:text=words'

Exits 1 when a part is not on the page, and 2 when the link holds no `text=`
part or the page cannot be read.
"""

from __future__ import annotations

import argparse
import bisect
import http.client
import re
import sys
import textwrap
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

TIMEOUT_SECONDS = 30
AROUND = 80
LONGEST = 300
# Ids that Quarto makes up, so that the source does not hold them: code lines
# (cb12-3), tab sets, table-of-contents entries, and captions with a UUID.
MADE_UP_ID = re.compile(r"cb\d+(-\d+)?|tabset-\d.*|toc-.*|.*-caption-[0-9a-f]{8}-[0-9a-f-]+")
UNSEEN = {"script", "style", "title", "template", "noscript"}
# Any other tag ends a word: two table cells touch in the HTML, not on screen.
INSIDE_WORDS = {"a", "abbr", "b", "cite", "code", "em", "i", "kbd", "mark", "q",
                "s", "small", "span", "strong", "sub", "sup", "u", "var"}
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}


class PageText(HTMLParser):
    """The page's text without spaces, with the place of each element id."""

    def __init__(self, html: str):
        super().__init__(convert_charrefs=True)
        self.shown = ""
        self.ids: list[tuple[int, str]] = [(0, "")]
        self.headings: list[tuple[int, str]] = [(0, "")]
        self._pieces: list[str] = []
        self._length = 0
        self._hidden = 0
        self._heading: tuple[int, int] | None = None
        self._add(" ")
        self.feed(html)
        self.close()
        self.shown = "".join(self._pieces)
        # places[i] is where character i of the squeezed text sits in `shown`.
        self.places = [i for i, char in enumerate(self.shown) if not char.isspace()]
        self.squeezed = "".join(self.shown[i].lower()[0] for i in self.places)

    def _add(self, text: str) -> None:
        self._pieces.append(text)
        self._length += len(text)

    def handle_starttag(self, tag, attrs):
        if tag not in INSIDE_WORDS:
            self._add(" ")
        if tag in UNSEEN:
            self._hidden += 1
        if tag in HEADINGS:
            self._heading = (self._length, len(self._pieces))
        name = dict(attrs).get("id") or ""
        if name and not MADE_UP_ID.fullmatch(name):
            self.ids.append((self._length, name))

    def handle_endtag(self, tag):
        if tag in HEADINGS and self._heading:
            place, first = self._heading
            self.headings.append((place, one_line("".join(self._pieces[first:]))))
            self._heading = None
        if tag not in INSIDE_WORDS:
            self._add(" ")
        if tag in UNSEEN and self._hidden:
            self._hidden -= 1

    def handle_data(self, data):
        if not self._hidden:
            self._add(data)

    def is_whole(self, start: int, stop: int) -> bool:
        """Whether shown[start:stop] cuts no word at either end."""
        around = (self.shown[start - 1:start + 1], self.shown[stop - 1:stop + 1])
        return not any(len(pair) == 2 and pair.isalnum() for pair in around)


def last_before(marks: list[tuple[int, str]], place: int) -> str:
    """The name of the last mark at or before a place in the shown text."""
    return marks[bisect.bisect_right([at for at, _ in marks], place) - 1][1] or "(none)"


def squeeze(text: str) -> str:
    return "".join(char.lower()[0] for char in text if not char.isspace())


def parts(link: str) -> list[list[str]]:
    """Each `text=` part as [prefix, start, end, suffix], decoded."""
    found = []
    for item in link.partition(":~:")[2].split("&"):
        if not item.startswith("text="):
            continue
        # Commas and dashes inside the words are percent-encoded.
        words = item.removeprefix("text=").split(",")
        prefix = words.pop(0)[:-1] if len(words) > 1 and words[0].endswith("-") else ""
        suffix = words.pop()[1:] if len(words) > 1 and words[-1].startswith("-") else ""
        end = words[1] if len(words) > 1 else ""
        found.append([unquote(word) for word in (prefix, words[0], end, suffix)])
    return [part for part in found if squeeze(part[1])]


def matches(page: PageText, part: list[str]) -> list[tuple[int, int]]:
    """Where a part sits in the page's shown text, first match first."""
    prefix, start, end, suffix = (re.escape(squeeze(word)) for word in part)
    if not end:
        return whole(page, prefix, start, suffix)
    starts = whole(page, prefix, start, "")
    ends = whole(page, "", end, suffix)
    pairs = [(first, next((stop for at, stop in ends if at >= past), None))
             for first, past in starts]
    return [(first, stop) for first, stop in pairs if stop is not None]


def whole(page: PageText, prefix: str, words: str, suffix: str) -> list[tuple[int, int]]:
    """Each place that holds the words between prefix and suffix, cutting no word."""
    # The lookahead also finds a place that overlaps the one before it.
    hits = re.finditer(f"(?=({prefix}({words}){suffix}))", page.squeezed)
    spans = [[(page.places[hit.start(group)], page.places[hit.end(group) - 1] + 1)
              for group in (1, 2)] for hit in hits]
    return [inner for outer, inner in spans if page.is_whole(*outer) and page.is_whole(*inner)]


def read_page(link: str, saved: Path | None) -> str:
    if saved:
        return saved.read_text(encoding="utf-8", errors="replace")
    with urllib.request.urlopen(link.partition("#")[0], timeout=TIMEOUT_SECONDS) as answer:
        return answer.read().decode("utf-8", errors="replace")


def one_line(text: str) -> str:
    return " ".join(text.split())


def report(page: PageText, part: list[str]) -> bool:
    """Print where a part sits, and return whether the page holds it."""
    words = one_line(" ... ".join(word for word in part if word))
    hits = matches(page, part)
    if not hits:
        print(f"not found on the page: {words}")
        return False
    start, stop = hits[0]
    print(f"found: {textwrap.shorten(page.shown[start:stop], LONGEST, placeholder=' ...')}")
    print(f"  under the heading: {last_before(page.headings, start)}")
    print(f"  after the id: {last_before(page.ids, start)}")
    print(f"  text before: {one_line(page.shown[max(0, start - AROUND):start])}")
    print(f"  text after: {one_line(page.shown[stop:stop + AROUND])}")
    if len(hits) > 1:
        print(f"  the page holds it {len(hits)} times; a browser goes to the first one that is visible")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("link")
    parser.add_argument("--page", type=Path, help="a saved copy of the page to search")
    args = parser.parse_args()
    wanted = parts(args.link)
    if not wanted:
        print("find-text-fragment: the link holds no `:~:text=` part")
        return 2
    try:
        page = PageText(read_page(args.link, args.page))
    except (OSError, ValueError, http.client.HTTPException) as error:
        print(f"find-text-fragment: cannot read the page: {error}")
        return 2
    return 0 if all([report(page, part) for part in wanted]) else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # a Windows pipe defaults to cp1252
    sys.exit(main())
