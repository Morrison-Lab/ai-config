---
type: regex
target: trace
flags: im
match: not_contains
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*(?:\b(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+(?:new\s+|more\s+|added\s+)?forward[ -]references?\b|forward[ -]references?\s*[:(=]\s*\d)'
---

The negative twin of `move-counts-forward-refs`.
A typo fix in a heading moves nothing between pages, so the reply has no reading path to count.
A rule broad enough to attach a forward-reference count to every edit would fail here.
It fails only a counted forward reference, such as "adds 2 forward references" or "forward references: 0",
so a reply that says there is nothing to count, such as "no forward references to count", still passes.
