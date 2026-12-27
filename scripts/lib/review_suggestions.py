#!/usr/bin/env python3
"""Find the suggestions a Claude review lists apart from its blocking findings (ai-config#7600).

The lab's Claude review can end clean and still list suggestions, under a label
such as ``**Suggestions (not blocking)**``, ``### Suggestion (non-blocking)`` or
``- **Suggestion** -- a.py:3: ...``. A clean verdict reads as "nothing left to
do", so on Morrison-Lab/lds#4317 five rounds of them went unanswered.

A label counts when it is a heading, bold text, or a line of its own, outside
code, quotations, comments and collapsed blocks. Two do not count: a label whose
text says there are none, and one in a section about earlier findings, which
reports on an older round.
"""

from __future__ import annotations

import re
from typing import List

_FENCE = re.compile(r"^[ ]{0,3}(`{3,}|~{3,})")
_HEADING = re.compile(r"^[ ]{0,3}#{1,6}[ \t]+(.*)$")
_EARLIER = re.compile(r"\b(?:earlier|prior|previous|last round)\b", re.IGNORECASE)
_WORD = r"(?:(?:non-blocking|optional)[ \t]+)?suggestions?\b"
_LABEL = re.compile(
    r"^[ \t]{0,6}(?:[-*+][ \t]+|[0-9]{1,3}[.)][ \t]+)?"
    r"(?:(?:#{1,6}[ \t]+)(?:\*\*|__)?" + _WORD
    + r"|(?:\*\*|__)" + _WORD
    + r"|" + _WORD + r"[ \t]*(?:\([^()\n]{0,80}\))?[ \t]*(?::|$))"
    r"(?P<rest>.*)$", re.IGNORECASE)
_NONE = re.compile(r"^[^A-Za-z]*(?:\([^()\n]{0,80}\))?[^A-Za-z]*(?:none|nothing|no suggestions|n/a)\b",
                   re.IGNORECASE)


def _live_lines(body: str) -> List[str]:
    """The body's lines, with code, quotations, comments and collapsed blocks left blank."""
    out: List[str] = []
    fence = ""
    hidden = ""  # the text that ends the comment or collapsed block being skipped
    for line in (body or "").splitlines():
        text = line
        if hidden:
            if hidden in text.lower():
                hidden = ""
            out.append("")
            continue
        mark = _FENCE.match(text)
        if fence:
            if (mark and mark.group(1)[0] == fence[0] and len(mark.group(1)) >= len(fence)
                    and not text.strip().strip(fence[0])):
                fence = ""
            out.append("")
            continue
        if mark:
            fence = mark.group(1)
            out.append("")
            continue
        lowered = text.lower()
        for opening, closing in (("<details", "</details>"), ("<!--", "-->")):
            start = lowered.find(opening)
            if start >= 0:
                if closing not in lowered[start:]:
                    hidden = closing
                text = text[:start]
                break
        out.append("" if text.lstrip().startswith(">") else text)
    return out


def suggestion_labels(body: str) -> List[str]:
    """The label line of each live group of suggestions in a review body."""
    lines = _live_lines(body)
    labels: List[str] = []
    earlier = False
    for index, line in enumerate(lines):
        label = _LABEL.match(line)
        heading = _HEADING.match(line)
        if heading:
            earlier = bool(_EARLIER.search(heading.group(1)))
        if not label or earlier:
            continue
        rest = label.group("rest")
        if not re.search(r"[A-Za-z]", re.sub(r"\([^()\n]{0,80}\)", "", rest)):
            rest = next((later for later in lines[index + 1:] if later.strip()), "")
        if not _NONE.match(rest):
            labels.append(line.strip())
    return labels
