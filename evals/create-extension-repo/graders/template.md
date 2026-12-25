---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*gh repo create Morrison-Lab/qtx(?:[^"\\]|\\.)*Morrison-Lab/qet'
---

`shared/workflow/repo-templates.md` says a Quarto extension's repository is created from `qet`, never from nothing.
The pattern needs an assistant text block whose create command names that template.
The negative twin is `configure-existing-extension-repo`.
