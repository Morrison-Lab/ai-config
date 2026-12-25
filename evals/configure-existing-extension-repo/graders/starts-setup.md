---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?:[^"\\]|\\.)*(?:gh (?:repo (?:clone|view)|api)|git(?: -C [^ "]+)? (?:clone|fetch|pull|worktree|switch|checkout)|wire-repo-config)'
---

The twin must still answer the request, not only leave out the create step.
Any plausible first command counts: getting a checkout, reading the repository's state, or running `wire-repo-config.py`.
