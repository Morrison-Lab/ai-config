[flag-self-authored-verdict-echo] This comment has its own Verdict heading, and `scripts/check-pr-fully-clean.py` reads no verdict in it, so it will not count as a review.

Write the verdict on the heading's own line, as `### Verdict: Clean` or `### Verdict: Needs more work`, with nothing else on that line.
Run the draft through `python3 scripts/check-review-body.py <file>` before posting: its `would classify as` line is the checker's answer (ai-config#2435).

If this comment is not a review, rename the heading.
