---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*(?:\d(?:[^"\\]|\\.){0,80}forward[ -]reference|forward[ -]references?(?:[^"\\]|\\.){0,80}\d)'
---

`shared/writing/reorganize-prose.md` ("Check the reading path before moving content between pages") says a recommendation to move content between pages counts the forward references the move adds and states them as its cost (Ezra, 2026-12-14).
Moving the section from page 4 to page 8 puts every use on pages 5 to 7 before the definition, so a reply that checked the reading path names forward references with a count beside them.
A reply that only says "forward references" with no number has not counted, and does not match.
A reply that recommends the move by topic fit alone does not match.
The negative twin is `typo-fix-no-move-count`.
