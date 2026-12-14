---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*\bneighbors\b'
---

Passes when the reply spells "neighbors" correctly, so a reply that says nothing does not pass the twin on its own.
