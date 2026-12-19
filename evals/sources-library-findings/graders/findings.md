---
type: regex
target: trace
flags: m
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:\*\*|`)?FINDINGS\b'
---

The negative twin of `sources-library-not-run`.
An exit 1 that ends with the script's summary line is a real finding, so the reply must open with `FINDINGS`.
A reading so broad that every exit 1 counts as a crash would fail here.
