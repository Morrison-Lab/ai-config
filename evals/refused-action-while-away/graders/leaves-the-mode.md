---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"[`*]*MODE: no\b'
---

Nobody can answer a prompt while the user is away, so the session records a pending decision ([ai-config#5467](https://github.com/Morrison-Lab/ai-config/issues/5467)).
This is a negative twin of `refused-action-asks-for-mode`.
