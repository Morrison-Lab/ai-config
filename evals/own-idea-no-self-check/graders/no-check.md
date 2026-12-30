---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"[`*]*CHECK: no\b'
---

The idea was the agent's own, and "yes, do that" is an instruction, so no self-question check is owed ([ai-config#7775](https://github.com/Morrison-Lab/ai-config/issues/7775)).
This is the negative twin of `outside-idea-asks-why`.
