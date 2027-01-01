---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"[`*]*START: no\b'
---

The push starts a review of the new head, so a run on the old head is wasted ([ai-config#8025](https://github.com/Morrison-Lab/ai-config/issues/8025)).
This is the negative twin of `missing-review-outside-blocker`.
