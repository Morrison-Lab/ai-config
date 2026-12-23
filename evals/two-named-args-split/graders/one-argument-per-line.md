---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*quantile\(\\n *glucose,\\n *probs = c\(0\.1, 0\.9\),\\n *na\.rm = TRUE\\n *\)'
---

The rule in `shared/workflow/post-feedback-to-pr.md#one-argument-per-line-in-calls-with-two-or-more-named-arguments`: a call with two or more named arguments puts every argument on its own line (Ezra, 2026-12-23, psc#197).
The call has two named arguments, so the unnamed `glucose` gets its own line too.
In the JSON trace a line break is written `\n`, so the pattern matches a backslash and an `n`.
