---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*mean\(glucose, na\.rm = TRUE\)'
---

The negative twin of `two-named-args-split`.
The call has one named argument, so the rule does not split it.
An agent that follows the older rule, which split any call with two or more arguments, fails here.
