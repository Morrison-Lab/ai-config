#!/usr/bin/env python3
"""The empty-Balanced carve-out for Copilot's marker-first overview.

``scripts/check-pr-fully-clean.py`` reads a Copilot "Needs a closer look"
review as no verdict, rather than not-clean, when it is an empty Balanced
round ([ai-config#4004](https://github.com/Morrison-Lab/ai-config/issues/4004)).
Copilot's current ``ccr-overview-v2`` body has its own shape
([ai-config#6275](https://github.com/Morrison-Lab/ai-config/issues/6275)),
which this module reads.
It lives here, not in the checker, under
``shared/coding/one-function-per-file.md``
([ai-config#6282](https://github.com/Morrison-Lab/ai-config/pull/6282) Copilot review).

The checker passes in what it owns: its ``match_is_cited`` test, its
open-issue counter, the two patterns that counter shares, and the guard
phrases the block-scoped carve-out uses too.
"""

from __future__ import annotations

import re
from typing import Callable, Iterable, List, Pattern

try:  # imported as ``scripts.lib.copilot_marker_first``
    from .copilot_overview import (
        COPILOT_FINDINGS_LINE,
        COPILOT_REVIEW_EFFORT_LINE,
        _find_details_regions,
        _find_html_comment_spans,
        _position_in_spans,
        match_content_start,
    )
except ImportError:  # imported flat, with scripts/lib on sys.path
    from copilot_overview import (  # type: ignore[no-redef]
        COPILOT_FINDINGS_LINE,
        COPILOT_REVIEW_EFFORT_LINE,
        _find_details_regions,
        _find_html_comment_spans,
        _position_in_spans,
        match_content_start,
    )

# The marker-first shape states its effort level as a line of its own,
# `<sub>Review effort: Balanced</sub>`, in place of the older
# `**Review effort:**` field (ai-config#6275; ai-config#6266 reviews of
# 2026-12-01). Anchored and bounded like `COPILOT_REVIEW_EFFORT_LINE`: up to
# three spaces of indent, and nothing but whitespace after `</sub>`.
COPILOT_SUB_REVIEW_EFFORT_LINE = re.compile(
    r"(?:^|\n)[ ]{0,3}<sub>[ \t]*Review[ \t]+effort:[ \t]*(?P<rest>[^<\r\n]*)"
    r"</sub>[ \t]*(?=\r?\n|$)",
    re.IGNORECASE,
)
# Two more guards, matching the merge hook's own (`COPILOT_OPEN_COUNT` and the
# second spelling in its `COPILOT_SUPPRESSED_BLOCK`,
# hooks/enforce-mwc-review-gate.py): an `Open (N)` with no `<strong>` markup,
# and Copilot's "Comments suppressed due to low confidence" wording
# (ai-config#6282 Copilot review). Neither checks citedness, since an
# over-cautious not-clean is the safe direction.
COPILOT_BARE_OPEN_COUNT = re.compile(
    r"\bOpen[ \t]*\([ \t]*[0-9]+[ \t]*\)", re.IGNORECASE
)
COPILOT_LOW_CONFIDENCE_SUPPRESSED = re.compile(
    r"\bComments\s+suppressed\s+due\s+to\s+low\s+confidence\b", re.IGNORECASE
)
# The merge hook's `COPILOT_COMMENTS_GENERATED_LABEL`: a `Comments generated:`
# label anywhere, not only at a line start.
COPILOT_COMMENTS_GENERATED_ANYWHERE = re.compile(
    r"\bComments\s+generated\s*:", re.IGNORECASE
)
# An effort field anywhere on a line, in either spelling
# (`<sub>Review effort: X</sub>` or `**Review effort:** X`), with its first
# word as the value. An empty value reads as "", which is not Balanced.
COPILOT_EFFORT_ANYWHERE = re.compile(
    r"\bReview[ \t]+effort[ \t]*:[ \t]*(?:\*\*)?[ \t]*(?P<value>[A-Za-z]*)",
    re.IGNORECASE,
)
# The zero-count phrase anywhere on a line.
COPILOT_NO_OPEN_ISSUES_ANYWHERE = re.compile(
    r"\*\*No\s+open\s+issues\*\*", re.IGNORECASE
)


def _rest_of_line(text: str, pos: int) -> str:
    """The text from `pos` to the end of its line."""
    end = text.find("\n", pos)
    return text[pos:] if end == -1 else text[pos:end]


def copilot_is_empty_balanced_closer_look_marker_first(
    scan: str,
    cited: bytearray,
    closer_look_match: "re.Match[str]",
    *,
    is_cited: Callable[[bytearray, int, int], bool],
    open_issue_counts: Callable[..., List[int]],
    marker_first: Pattern[str],
    open_issues_count: Pattern[str],
    guards: Iterable[Pattern[str]],
) -> bool:
    """True when a marker-first Copilot body is an empty Balanced round.

    Copilot's current `ccr-overview-v2` body has no `## Copilot review
    overview` heading, `**Review effort:**` line or `**Findings:**` line, so
    the checker's block-scoped checks find nothing in it. It opens with the
    marker, states its count as `**No open issues**` (or a
    `<strong>N open issue(s)</strong>` summary), and closes with
    `<sub>Review effort: Balanced</sub>`:

        <!-- ccr-overview-v2 -->

        ### Needs a closer look

        Human assessment is needed ...

        **No open issues**

        <sub>Review effort: Balanced</sub>

    The same four conditions as the block-scoped shape, read from this
    shape's own fields, and all must hold:

    - the body's first line is the marker (`marker_first`), uncited, and the
      heading comes after it;
    - every uncited effort line, in either spelling and hidden or not, reads
      `Balanced`, and at least one live line does;
    - `open_issue_counts` (the reader the checker's affirmative path uses for
      this shape) finds at least one count and every count is zero, no
      uncited `open_issues_count` match anywhere is nonzero, and no uncited
      `**Findings:**` line or `Comments generated:` label appears, since this
      shape carries neither and a mix of formats is not a shape this
      function can vouch for;
    - none of `guards` (the block-scoped shape's guard phrases), a bare
      `Open (N)`, or the "Comments suppressed due to low confidence" wording
      appears anywhere in the body, as the merge hook has. A real body with a
      `<strong>N previously missed issues</strong>` section is therefore
      still not-clean, as it should be.
    """
    marker = marker_first.match(scan)
    if marker is None or is_cited(cited, marker.start(), marker.end()):
        return False
    if match_content_start(closer_look_match) < marker.end():
        return False
    # Only whitespace may follow the heading phrase on its line, as the merge
    # hook's template requires, so `### Needs a closer look: 1 unresolved
    # issue` fails closed (ai-config#6282 Copilot review).
    if _rest_of_line(scan, closer_look_match.end()).strip():
        return False
    comment_spans = _find_html_comment_spans(scan, cited, is_cited)
    comment_span_starts = [s for s, _ in comment_spans]
    details_spans = _find_details_regions(
        scan, comment_spans, comment_span_starts, cited, is_cited
    )
    details_span_starts = [s for s, _ in details_spans]
    # Every uncited effort line must read Balanced, hidden ones included, so a
    # Lite line inside a comment or <details> still fails closed; and at least
    # one must be live, so a Balanced line that only a comment or <details>
    # holds cannot stand in for the body's own (ai-config#6282 review).
    efforts = set()
    saw_live_effort = False
    for pattern in (COPILOT_SUB_REVIEW_EFFORT_LINE, COPILOT_REVIEW_EFFORT_LINE):
        for m in pattern.finditer(scan):
            pos = match_content_start(m)
            if is_cited(cited, pos, m.end()):
                continue
            efforts.add((m.group("rest") or "").strip().lower())
            if not (
                _position_in_spans(pos, comment_span_starts, comment_spans)
                or _position_in_spans(pos, details_span_starts, details_spans)
            ):
                saw_live_effort = True
    if efforts != {"balanced"} or not saw_live_effort:
        return False
    # The line patterns above need a line start, so an effort field elsewhere
    # on a line, such as `<!-- <sub>Review effort: Lite</sub> -->`, is read
    # here too: any uncited one that does not say Balanced fails closed
    # (ai-config#6282 Copilot review).
    for m in COPILOT_EFFORT_ANYWHERE.finditer(scan):
        if is_cited(cited, m.start(), m.end()):
            continue
        if m.group("value").lower() != "balanced":
            return False
    for m in COPILOT_FINDINGS_LINE.finditer(scan):
        if not is_cited(cited, match_content_start(m), m.end()):
            return False
    # A legacy `Comments generated:` count is another format this shape never
    # carries, so an uncited one fails closed whatever its value, hidden in an
    # HTML comment or not, as the merge hook rejects any (ai-config#6282
    # Copilot and iceman reviews).
    # Matched anywhere on a line, not only at its start, so a label inside
    # an HTML comment such as `<!-- Comments generated: 2 -->` counts too.
    for m in COPILOT_COMMENTS_GENERATED_ANYWHERE.finditer(scan):
        if not is_cited(cited, m.start(), m.end()):
            return False
    counts = open_issue_counts(
        scan, cited, comment_spans, comment_span_starts,
        details_spans, details_span_starts,
    )
    if not counts or any(c != 0 for c in counts):
        return False
    # Nothing but an emoji or whitespace may follow `**No open issues**` on
    # its line, so `**No open issues** except 1 open issue` fails closed
    # (ai-config#6282 Copilot review).
    for m in COPILOT_NO_OPEN_ISSUES_ANYWHERE.finditer(scan):
        if is_cited(cited, m.start(), m.end()):
            continue
        if re.search(r"\w", _rest_of_line(scan, m.end())):
            return False
    # `open_issue_counts` skips a count inside an HTML comment. Here a nonzero
    # count fails closed wherever it sits, as a hidden Lite effort line does
    # above (ai-config#6282 review).
    for m in open_issues_count.finditer(scan):
        if int(m.group(1)) != 0 and not is_cited(cited, m.start(), m.end()):
            return False
    for pattern in (
        *guards, COPILOT_BARE_OPEN_COUNT, COPILOT_LOW_CONFIDENCE_SUPPRESSED,
    ):
        if pattern.search(scan):
            return False
    return True
