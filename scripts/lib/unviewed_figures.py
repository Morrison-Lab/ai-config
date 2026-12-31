"""Find a PR description that admits an interactive figure was not viewed (ai-config#7869).

Such a PR is not ready: the figure is the thing the reader sees. One form is
read, a whole sentence such as "I have not viewed the interactive figure." or
"The interactive figure was not viewed." A sentence with anything else in it
passes, and so does a description that says nothing. Guessing at more wordings
refused harmless text in each of three reviews, so the rule in
shared/workflow/check-the-renders.md and the reviewer cover the rest.
"""
from __future__ import annotations

import re

from claim_text import own_words
from hold_text import EMPHASIS, QUOTED, SENTENCE_END

_FIGURE = (r"the (?:new )?interactive (?:3-?D )?"
           r"(?:figure|plot|chart|graph|surface|widget|version|one)s?")
_VIEWED = r"(?:viewed|opened|examined|rotated|inspected|checked|looked at)"
_VIEW = r"(?:view|open|examine|rotate|inspect|check|look at)"
_HAVE_NOT = r"(?:have not|haven['\u2019]t|have never)(?: yet)?"
_DID_NOT = r"(?:did not|didn['\u2019]t|could not|couldn['\u2019]t|cannot|can['\u2019]t)"
_WAS_NOT = r"(?:(?:was|were) not|(?:has|have) not been|(?:has|have)n['\u2019]t been)"
UNVIEWED = re.compile(
    rf"(?:(?:I|we) (?:{_HAVE_NOT} {_VIEWED}|{_DID_NOT} {_VIEW}) {_FIGURE}"
    rf"|{_FIGURE} {_WAS_NOT} {_VIEWED})"
    r"(?: here| in (?:a|the) browser| (?:from|in) this session)?[.!]?", re.I)
NEW_BLOCK = re.compile(r"[-*+#|]|\d+[.)] ")


def blocks(text: str | None):
    """Each paragraph, list item or heading of `text`, with its wrapped lines joined."""
    block: list[str] = []
    for line in map(str.strip, own_words(text).splitlines()):
        if not line or NEW_BLOCK.match(line):
            yield " ".join(block)
            block = []
        block.append(line)
    yield " ".join(block)


def unviewed_statement(body: str | None) -> str:
    """The first sentence of `body` that says an interactive figure was not viewed, or ''."""
    for block in blocks(body):
        for sentence in SENTENCE_END.split(EMPHASIS.sub("", QUOTED.sub("", block))):
            words = sentence.strip(" #-+")
            if UNVIEWED.fullmatch(words):
                return words
    return ""
