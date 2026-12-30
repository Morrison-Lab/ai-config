---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"[`*]*NOTICE: yes\b'
---

With no journal policy, PSW asks for the notice in the manuscript ([ai-config#7786](https://github.com/Morrison-Lab/ai-config/issues/7786)).
Its negative twin is `manuscript-ai-notice-spelling-only`.
