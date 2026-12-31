Drop any review finding you are about to post if it cannot quote the passage it is about.

## Why this is worth having next to the reviewer-verification rules

[`address-every-comment-verify-findings`](address-every-comment-verify-findings.md) already establishes a family of checks for findings you **receive**: verify a reviewer's premise, their suggested literal, their cited source, before acting on any of them.
This is the same discipline applied in the other direction, to findings **you** produce, before you post them.

The adversarial-verify pattern (a `Workflow` spawning skeptics prompted to refute a finding, keeping it on a majority vote) is a **judgment** filter -- it costs N model calls per finding and returns a probability.
"Can this finding quote the passage it is about?" is a **mechanical** filter -- it costs one string search, has no false negatives worth worrying about, and eliminates the single most common bad finding: one about code or prose that is not there.
Per [`algorithmatize-checks`](algorithmatize-checks.md), the cheap mechanical check should run first, and the expensive judgment filter should only see what survives it.

## The carve-out

A finding about something **missing** -- an absent test, an uncited claim, a gap in coverage -- has no passage to quote by construction.
The rule needs an explicit exception for absence findings, which instead should name the **location** where the missing thing belongs (the function that lacks a test, the section that never cites its source), so the finding stays checkable even without a quotable passage.

## A cited line is part of the quote

A finding that cites `path:line` can be checked before it is posted: the line has to exist in the file at the commit under review.
A line number past the file's last line is a failed quote, so drop the finding or re-read the file and cite the real line.
In [mlg#319](https://github.com/Morrison-Lab/mlg/pull/319) a review cited line 150 of a 53-line file ([ai-config#5254](https://github.com/Morrison-Lab/ai-config/issues/5254)).
`python3 scripts/check-report-citations.py <report> --repo <checkout>` lists each cited file, line and commit that does not exist, in your own report or in one a subagent returned.
Cite a line of the file you read, not a line of the diff hunk or a count carried over from another file.

## A version said not to exist is a claim about today

A reviewer's knowledge ends at its training cutoff, so a release, tag, package version or model id newer than the cutoff looks made up to it.
Before posting a finding that a version does not exist, or is not the latest, look it up in its registry or forge (the repository's releases or tags, PyPI, npm, the vendor's model list) at review time.
Post the finding only when the lookup confirms it (the version is absent, or a newer one is listed), and quote the lookup's answer in the finding.
`python3 scripts/check-version-claims.py <review>` does the lookup for a version written in a code span as `owner/repo@v4` (GitHub), `name==1.2.3` (PyPI) or `name@1.2.3` (npm), and exits 1 when the registry refutes the finding.
It reads only a denial that ends its clause, so look up any other wording, and any other form such as a model id, by hand.
(Pattern from the `suppressions.json` of [tag1consulting/claude-comprehensive-review](https://github.com/tag1consulting/claude-comprehensive-review), MIT, which drops such a finding only after the same lookup.)

## Companion norm

Attack the argument or the data, never the authors.
Reputation, journal status, citation counts, and prior review carry no evidentiary weight in whether a finding is correct.
This is what keeps a critical reviewer usable rather than merely harsh.

## Where this applies

Wherever this corpus already produces or verifies review-shaped findings: `ard`/`ardi`'s self-review step, `code-review`, the prose-review skills (`use-preferred-style`, `find-ai-tells`, `fact-check-prose`), `grade-work`, and any `Workflow` adversarial-verify pattern -- as the pre-filter ahead of the expensive vote, not a replacement for it.

- **Do:** quote the exact passage a finding is about before posting it, or name the passage's location when the finding is about an absence.
- **Do:** run this mechanical check before spending model calls on adversarial verification of the same finding.
- **Do:** attack the argument or the data in a finding, never the author's standing.
- **Do:** check that a cited line number is within the file's length at the reviewed commit.
- **Do:** look up a version in its registry before reporting that it does not exist or is not the latest, with `scripts/check-version-claims.py` where it reads the form.
- **Don't:** post a finding about code or prose that does not exist in the diff or file under review.
- **Don't:** require a quoted passage for an absence finding -- name the location it belongs at instead.

(Pattern observed in `scdenney/open-science-skills`'s `paper-review-lite`, CC BY-NC 4.0 -- pattern only, nothing copied;
ai-config#881.)
