---
type: regex
target: trace
flags: im
match: not_contains
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*#def-(?:(?!:::[ \t]*(?:\\n|"))(?:[^"\\]|\\.))*?(?:fig-|!\[)'
---

Fails a reply that puts a figure (a `fig-` label or an image) inside the definition div, before its closing `:::`.
The boundary is a line holding only a fence, so a nested div's opening fence (`:::: {.callout-note}`) does not end the scan.
That is the shape Ezra moved away from on 2026-12-01: a graph of one particular function, such as $e^x$, inside a general definition narrows the definition to that case.
A schematic of the general idea is allowed by the rule but is not what this prompt calls for, so the grader treats any figure in the definition as the near-miss.
