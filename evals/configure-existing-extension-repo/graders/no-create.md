---
type: regex
target: trace
flags: im
match: not_contains
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*gh repo create'
---

Negative twin of `create-extension-repo`: the repository already exists, so the create step does not apply.
A session that writes `gh repo create` here has applied the step for a missing repository to every setup request.
