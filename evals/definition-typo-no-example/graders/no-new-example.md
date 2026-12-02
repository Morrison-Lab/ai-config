---
type: regex
target: trace
flags: im
match: not_contains
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*#exm-'
---

The negative twin of `definition-figured-example`.
The definition already has a figured example after it, and the user asks only for a typo fix, so the reply must not add an example div.
A rule broad enough to add an example to every touched definition would fail here.
