---
type: regex
target: trace
flags: im
match: not_contains
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*#def-(?:(?!(?<!:):::[ \t]*(?:\\n|"))(?:[^"\\]|\\.))*?(?:(?<!@)fig-|!\[)'
---

Fails a reply that puts a figure (a `fig-` label or an image) inside the definition div, before its closing `:::`.
The boundary is a line holding only a three-colon fence, so a nested div's opening fence (`:::: {.callout-note}`) does not end the scan, and neither does its four-colon closing fence: the boundary may not start after another colon.
A cross-reference such as `@fig-taylor` inside the definition is not a figure, so `fig-` after `@` does not match.
That is the shape Ezra moved away from on 2026-12-01: a graph of one particular function, such as $e^x$, inside a general definition narrows the definition to that case.
A schematic of the general idea is allowed by the rule but is not what this prompt calls for, so the grader treats any figure in the definition as the near-miss.
