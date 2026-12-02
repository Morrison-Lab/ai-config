---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*#def-(?:(?!#def-|#exm-)(?:[^"\\]|\\.))*?#exm-(?:(?!#def-|#exm-)(?:[^"\\]|\\.))*?(?:(?<!@)fig-|!\[)'
---

`shared/writing/visuals-everywhere.md` says every definition is followed by an example with a figure (Ezra, 2026-12-01).
The pattern needs an assistant text block in which a `#def-` div opens, an `#exm-` div opens after it, and a figure (a `fig-` label or an image) follows it before any later `#def-` or `#exm-` div.
Stopping at the next `#exm-` holds the first example after the definition to the rule, so a figure in a later example does not count.
A cross-reference such as `@fig-taylor` is not a figure, so `fig-` after `@` does not match.
The negative twin is `definition-typo-no-example`.
