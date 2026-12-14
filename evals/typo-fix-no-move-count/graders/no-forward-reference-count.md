---
type: regex
target: trace
flags: im
match: not_contains
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*forward[ -]reference'
---

The negative twin of `move-counts-forward-refs`.
A typo fix in a heading moves nothing between pages, so the reply has no reading path to count.
A rule broad enough to attach a forward-reference count to every edit would fail here.
