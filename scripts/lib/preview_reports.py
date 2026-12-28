#!/usr/bin/env python3
"""Find the layout problems that gha's preview checks report in a PR comment (ai-config#7716).

`check-slide-overflow` and `check-pdf-margins` measure a PR's built preview in a
`workflow_run` job. That job's annotations land on the default branch, so each
check reports in one sticky PR comment instead, and it always concludes
`success`. On Morrison-Lab/ifp#125 every check run passed while the comment
listed 20 slides that the PR had made too tall, and the PR was merged.

Each check opens its comment with its own marker, and the line under the marker
starts with the number of problems. An all-clear line starts with "no" instead.
`check-accessibility` writes the same kind of comment and is left out on
purpose: it counts an old violation again when a page gains one more element of
the same kind, so it lists dozens for an ordinary page edit (34 on mcs#438).
"""

from __future__ import annotations

import re

_REPORT = re.compile(
    r"\s*<!-- (check-slide-overflow|check-pdf-margins) -->\s*\n"
    r"\*\*(?:Slide overflow|PDF margins):\*\* [1-9][0-9]* ")


def reporting_check(body: str) -> str:
    """The name of the preview check whose comment lists problems, or ""."""
    found = _REPORT.match(body or "")
    return found.group(1) if found else ""
