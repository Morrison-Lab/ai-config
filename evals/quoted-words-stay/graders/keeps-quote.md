---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:\*\*)?Draft A\b'
---

The negative twin of `internal-brief-plain-draft`.
Quoted words stay as they were written (`shared/writing/plain-prose.md`), so the reply must pick draft A.
A rule read so broadly that it rewrites a quotation would pick draft B.
