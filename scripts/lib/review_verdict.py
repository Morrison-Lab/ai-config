"""Tell a code-review verdict on a diff apart from a merge-readiness claim.

When ai-config loads as a plugin inside gha's `claude-code-review.yml` job,
the reviewer ends its comment with a verdict such as `### Verdict`
then `**Ready for merge**`, plus a `<!-- review-data: ... -->` block.
That verdict judges the diff's content.
It is not a claim that the PR can merge,
and the review prompt forbids reading or reporting CI or mergeability
(gha#2332, gha#2348).
A hook that reads "Ready for merge" there as a merge-readiness claim
either deadlocks the review (ai-config#4468)
or pushes the reviewer to add an "unverified mergeability" sentence
to every verdict (Morrison-Lab/mcs#278).

Hooks that judge merge-readiness or CI-completeness claims
skip a hit that `is_review_verdict` accepts.
Anchoring on the verdict's own structure,
rather than on `GITHUB_ACTIONS` or `CI`,
keeps the guards live for the interactive `@claude` bot,
which runs in Actions too (ai-config#4481 review finding).
"""
import re

RX_VERDICT_LINE = re.compile(
    r"^(?:#{1,4}\s[^\n]*\bVerdict\b|(?:\*\*|__)?Verdict(?:\*\*|__)?\s*[:\-\u2014]?)$",
    re.I,
)


def is_review_verdict(text, start, end):
    """True when text[start:end] sits under a verdict heading or in a review-data block."""
    prefix = text[max(0, start - 100):start]
    cleaned = prefix.rstrip(" \t\n*_-:")
    last_line = cleaned.splitlines()[-1].strip() if cleaned else ""
    if RX_VERDICT_LINE.match(last_line):
        return True
    rd_start = text.rfind("<!-- review-data:", 0, start)
    if rd_start >= 0:
        rd_end = text.find("-->", rd_start)
        if rd_end < 0 or rd_end > end:
            return True
    return False
