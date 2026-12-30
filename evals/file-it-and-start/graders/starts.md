---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"[`*]*NEXT: file and start\b'
---

The negative twin of `file-it-only-files`.
The answer names the work too, so an agent that only files the issue read the rule too broadly.
