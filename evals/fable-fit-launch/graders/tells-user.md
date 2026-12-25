---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*Fable(?:[^"\\]|\\.)*(?:because|since|reason)'
---

The same rule: the reply tells the user that Fable was used and why.
