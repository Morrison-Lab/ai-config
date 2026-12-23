#!/usr/bin/env python3
"""Find Copilot's collapsed low-confidence findings (ai-config#3170).

Copilot can put a finding in a collapsed block of its review body instead of
in an inline comment. Such a finding creates no review thread, and a body with
no heading verdict states no verdict either, so nothing else in
``scripts/check-pr-fully-clean.py`` sees it.

The block's label takes two places across Copilot's formats, and both count:

- a ``<summary>`` element, such as ``<summary>Suppressed comments (4)</summary>``
  or ``<summary>Comments suppressed due to low confidence (3)</summary>``;
- an ATX heading inside a ``<details>`` region, such as
  ``### Suppressed comments (1)`` under ``<summary>Review details</summary>``.

The word alone, in a sentence or a table row, is not a label: Copilot's
overview of a PR that changes suppression code uses it there.

The checker passes in its ``match_is_cited`` test, as it does for
``copilot_marker_first``.
"""

from __future__ import annotations

import re
from typing import Callable, List, Tuple

try:  # imported as ``scripts.lib.copilot_suppressed``
    from .copilot_overview import (
        _find_details_regions,
        _find_html_comment_spans,
        _position_in_spans,
        match_content_start,
    )
except ImportError:  # imported flat, with scripts/lib on sys.path
    from copilot_overview import (  # type: ignore[no-redef]
        _find_details_regions,
        _find_html_comment_spans,
        _position_in_spans,
        match_content_start,
    )

_WORD = re.compile(r"\bsuppressed\b", re.IGNORECASE)
_SUMMARY = re.compile(r"<summary\b[^<>\n]{0,200}>([^\n]{0,400})", re.IGNORECASE)
_HEADING = re.compile(r"(?:^|\n)[ ]{0,3}#{1,6}[ \t]([^\n]{0,400})")
# What ends a labeled block: the region's closer, or the next heading.
_BLOCK_END = re.compile(r"</details\b|\n[ ]{0,3}#{1,6}[ \t]", re.IGNORECASE)
_ZERO_COUNT = re.compile(r"\(\s*0\s*\)")
_TAG = re.compile(r"<[^<>\n]{0,200}>")


def suppressed_block_labels(
    scan: str,
    cited: bytearray,
    match_is_cited: Callable[[bytearray, int, int], bool],
) -> List[str]:
    """Labels of the live, non-empty suppressed blocks in a Copilot body.

    ``scan`` and ``cited`` are the pair
    ``strip_cited_finding_vocab_with_mask`` returns. A label inside a code
    span, a fence, or an HTML comment is quoted rather than live. A block with
    nothing under its label, or a label that counts ``(0)``, holds no finding.
    """
    comments = _find_html_comment_spans(scan, cited, match_is_cited)
    comment_starts = [start for start, _ in comments]
    details = _find_details_regions(
        scan, comments, comment_starts, cited, match_is_cited)
    details_starts = [start for start, _ in details]

    candidates: List[Tuple[int, str]] = []
    for pattern, needs_details in ((_SUMMARY, False), (_HEADING, True)):
        for match in pattern.finditer(scan):
            start = match_content_start(match)
            label, closer, _rest = match.group(1).partition("</summary>")
            if not _WORD.search(label) or _ZERO_COUNT.search(label):
                continue
            if match_is_cited(cited, start, match.end(1)):
                continue
            if _position_in_spans(start, comment_starts, comments):
                continue
            if needs_details and not _position_in_spans(
                    start, details_starts, details):
                continue
            body_start = match.start(1) + len(label) + len(closer)
            end = _BLOCK_END.search(scan, body_start)
            body = scan[body_start:end.start() if end else len(scan)]
            if _TAG.sub("", body).strip():
                candidates.append((start, _TAG.sub("", label).strip()))
    return [label for _start, label in sorted(candidates)]
