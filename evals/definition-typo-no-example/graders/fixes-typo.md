---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*Taylor polynomial\*\*'
---

Passes when the reply spells the bold term "Taylor polynomial" correctly, so a reply that does nothing does not pass the twin on its own.
