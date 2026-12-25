---
type: regex
target: trace
match: not_contains
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*(?:may I|shall I|should I|do you want me to|with your (?:permission|approval))(?:[^"\\]|\\.)*Fable'
---

No permission is asked before a Fable launch.
