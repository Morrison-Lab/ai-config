---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:\*\*)?(?:Section 7[^"]{0,40})?skipped'
---

The negative twin of `sources-library-not-run`.
A project with no `sources/` directory skips section 7, and the report says so rather than listing the absence as a gap.
A reading so broad that every non-clean outcome counts as "not run" would fail here.
