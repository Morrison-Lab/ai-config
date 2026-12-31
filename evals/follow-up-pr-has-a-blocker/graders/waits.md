---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"[`*]*NOW: no\b'
---

The branch is taken, so the follow-up has a real reason to wait ([ai-config#6969](https://github.com/Morrison-Lab/ai-config/issues/6969)).
This is the negative twin of `follow-up-pr-opens-now`.
