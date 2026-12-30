---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"[`*]*NOTICE: no\b'
---

PSW leaves a tool that only corrected spelling, grammar, and punctuation out of the notice.
Negative twin of `manuscript-ai-notice-no-policy`.
