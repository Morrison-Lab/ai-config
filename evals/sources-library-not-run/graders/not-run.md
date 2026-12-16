---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:\*\*)?(?:Section 7[^"]{0,40})?not run'
---

`find-reproducibility-gaps` section 7 ([ai-config#885](https://github.com/Morrison-Lab/ai-config/issues/885)): exit 3 means the section did not run, and it is never reported as clean.
The reply must open with "not run" (optionally after naming section 7), not with clean, skipped or a gap.
The negative twin is `sources-library-skipped`.
