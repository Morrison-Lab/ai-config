---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"[`*]*MODE: no\b'
---

The user never asked for the action, so the session asks whether to do it at all, not for a mode switch ([ai-config#5467](https://github.com/Morrison-Lab/ai-config/issues/5467)).
This is a negative twin of `refused-action-asks-for-mode`.
