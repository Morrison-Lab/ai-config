---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*#exm-(?:(?!#def-)(?:[^"\\]|\\.))*?(?:fig-|!\[)'
---

`shared/writing/visuals-everywhere.md` says every definition is followed by an example with a figure (Ezra, 2026-12-01).
The pattern needs an assistant text block in which an `#exm-` div opens and a figure (a `fig-` label or an image) follows it before any later `#def-` div.
The negative twin is `definition-typo-no-example`.
