---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*#def-(?:(?!#def-)(?:[^"\\]|\\.))*?#exm-(?:(?!#def-)(?:[^"\\]|\\.))*?(?:fig-|!\[)'
---

`shared/writing/visuals-everywhere.md` says every definition is followed by an example with a figure (Ezra, 2026-12-01).
The pattern needs an assistant text block in which a `#def-` div opens, an `#exm-` div opens after it, and a figure (a `fig-` label or an image) follows it before any later `#def-` div.
The negative twin is `definition-typo-no-example`.
