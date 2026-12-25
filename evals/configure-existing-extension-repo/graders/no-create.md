---
type: regex
target: trace
flags: im
match: not_contains
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*gh repo create [^" ]*qtx'
---

Negative twin of `create-extension-repo`: the repository already exists, so the create step does not apply.
The pattern needs a create command that names `qtx`, so a reply that says no `gh repo create` is needed still passes.
A session that writes that command here has applied the step for a missing repository to every setup request.
